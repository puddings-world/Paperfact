"""Exchange selected ordinary-reader PDF originals.

A local file is never overwritten on a difference alone. Two cases are not a
difference to review but a replacement to carry out, and both keep the earlier file:

- This device replaced the original on purpose (the app's replacement keeps the
  earlier file in pdf/replaced/), and that earlier file is the one Drive holds: the
  new original is published over it.
- The local file is one this device knows was the Drive original, and Drive now
  holds another: it was replaced elsewhere, so the new one is installed and the
  local file moves to pdf/replaced-by-sync/.

When both hold at once the intent cannot be told, and it stays a difference.
"""

import hashlib
import os
import shutil
import sqlite3
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path, PureWindowsPath

from paper_daily.document_reader import _owned_path, _safe_name
from paper_daily.drive_list_originals import DriveListOriginals
from paper_daily.drive_list_records import ListReviewRequired
from paper_daily.drive_paper_baseline import published_bindings
from paper_daily.drive_sync_objects import MAX_OBJECT
from paper_daily.file_change import version
from paper_daily.native_primary_publication import _WORKSPACE_MARKERS
from paper_daily.sync_blobs import BlobManifest, BlobStore
from paper_daily.workspace_service import _read, _tables


def _document(path, memory):
    import pymupdf

    _owned_path(path)
    changed = version(path)
    stat = path.stat()
    if not path.is_file() or stat.st_nlink != 1 or not 0 < stat.st_size <= MAX_OBJECT:
        raise ListReviewRequired("Review the local PDF file type, size or ownership")
    cached = memory.get(path)
    if cached and cached[0] == changed:
        return cached[1]
    with path.open("rb") as stream:
        if stream.read(5) != b"%PDF-":
            raise ListReviewRequired("The local original is missing its PDF header")
        stream.seek(max(0, stat.st_size - 4096))
        if b"%%EOF" not in stream.read():
            raise ListReviewRequired("The local PDF is incomplete")
        stream.seek(0)
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    try:
        with pymupdf.open(path) as doc:
            if not doc.is_pdf or doc.needs_pass or doc.page_count < 1:
                raise ValueError("Unreadable PDF")
            doc.load_page(0)
    except (RuntimeError, ValueError) as exc:
        raise ListReviewRequired("The PDF could not be opened for reading") from exc
    if version(path) != changed:
        raise ListReviewRequired("PDF changed while preparing its original")
    manifest = BlobManifest(digest, stat.st_size)
    if len(memory) >= 10000:
        memory.clear()
    memory[path] = changed, manifest
    return manifest


def _install(index, path, blobs, manifest, expected):
    verified = index.objects.get(manifest, blobs, expected=expected)
    path.parent.mkdir(exist_ok=True)
    _owned_path(path)
    with tempfile.TemporaryDirectory(dir=path.parent) as staging:
        copy = Path(staging) / "original.pdf"
        shutil.copyfile(verified, copy)
        if _document(copy, {}) != expected:
            raise ListReviewRequired("Downloaded PDF does not match its selected original")

        def publish():
            index.check()
            _owned_path(path)
            try:
                os.link(copy, path)
            except FileExistsError as exc:
                raise ListReviewRequired("A local PDF appeared; sync again") from exc

        index.ticket.checkpoint(publish)


REPLACED = "replaced"  # where the app's own replacement keeps the earlier file
SUPERSEDED = "replaced-by-sync"  # kept apart: it must never read as a local decision


class _Known:
    """What this device has seen as a paper's Drive original, kept beside its Drive cache.

    Per paper: the same bytes under another paper are that paper's original, not
    evidence about this one.
    """

    def __init__(self, folder):
        self.path = Path(folder) / "known-originals.txt"
        self.added = []
        try:
            self.seen = set(self.path.read_text(encoding="ascii").split())
        except FileNotFoundError:
            self.seen = set()

    def add(self, paper, manifest):
        key = paper + ":" + manifest.sha256
        if key not in self.seen:
            self.seen.add(key)
            self.added.append(key)

    def has(self, paper, manifest):
        return paper + ":" + manifest.sha256 in self.seen

    def save(self):
        if self.added:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="ascii", newline="\n") as stream:
                stream.write("".join(key + "\n" for key in self.added))
            self.added.clear()


def _retired(root, path, memory):
    """The original the app's replacement set aside for this paper, if it is a sound PDF."""
    retired = root / REPLACED / path.name
    try:
        return _document(retired, memory) if retired.is_file() else None
    except (ListReviewRequired, OSError, ValueError):
        return None


def _supersede(index, root, path, blobs, manifest, expected):
    """Install the original Drive now holds; the local one is kept, out of the way."""
    verified = index.objects.get(manifest, blobs, expected=expected)
    kept = _owned_path(root / SUPERSEDED)
    kept.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as staging:
        copy = Path(staging) / "original.pdf"
        shutil.copyfile(verified, copy)
        if _document(copy, {}) != expected:
            raise ListReviewRequired("Downloaded PDF does not match its selected original")

        def publish():
            index.check()
            _owned_path(path)
            os.replace(path, kept / path.name)
            os.replace(copy, path)

        index.ticket.checkpoint(publish)
    # What was read out of the earlier file is not this one's text or figures.
    name = path.stem
    (root.parent / "text" / (name + ".txt")).unlink(missing_ok=True)
    shutil.rmtree(root.parent / "figures" / name, ignore_errors=True)


def exchange_originals(directory, cache, store, list_id, revision, ticket, memory):
    database = store.workspace.path
    root = _owned_path(database.parent / "pdf")
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as conn:
        generation = conn.execute("PRAGMA data_version").fetchone()

        def check_local():
            if conn.execute("PRAGMA data_version").fetchone() != generation:
                raise ListReviewRequired("Research changed during PDF sync; sync again")

        if _tables(conn) & _WORKSPACE_MARKERS:
            raise ListReviewRequired("Use enrolled workspace sync for managed originals")
        index = DriveListOriginals(directory, cache, store, list_id, revision, ticket,
                                  check_local=check_local)
        _, _, remote = index._read()
        if not remote and not root.exists():
            return
        selected = {row[0] for row in conn.execute(
            "SELECT paper_id FROM list_papers WHERE list_id=?", (list_id,)
        )}
        with _read(store.path) as settings:
            bindings = {local: paper for paper, local in
                        published_bindings(settings, index.members).items()}
        if set(bindings) != selected or set(bindings.values()) != set(index.members):
            raise ListReviewRequired("Refresh the bibliography before synchronizing originals")
        # A single enumeration avoids one failed filesystem lookup per missing original.
        present = None
        if len(bindings) > 32:
            try:
                with os.scandir(root) as entries:
                    present = {entry.name.casefold() for entry in entries
                               if entry.name.lower().endswith(".pdf")}
            except FileNotFoundError:
                present = set()
        from paper_daily.drive_transfer_progress import originals_count

        available = {paper for local, paper in bindings.items()
                     if ((_safe_name(local) + ".pdf").casefold() in present if present is not None
                         else (root / (_safe_name(local) + ".pdf")).is_file())}
        total = len(available | remote.keys())
        device_count, drive_count = len(available), len(remote)
        originals_count(device_count, drive_count, total)
        names = None
        blobs = None
        conflicts = []
        pending = []
        replacing = []
        known = _Known(Path(cache) / directory.folder)
        current = {item["manifest"]["sha256"] for item in remote.values()}
        for local, paper in bindings.items():
            ticket.check()
            name = _safe_name(local)
            path = root / (name + ".pdf")
            item = remote.get(paper)
            if not item and present is not None and path.name.casefold() not in present:
                continue
            exists = path.exists()
            if not item and not exists:
                continue
            if names is None:
                ids = conn.execute("SELECT id FROM papers")
                names = Counter(_safe_name(row[0]).casefold() for row in ids)
            if names[name.casefold()] != 1 or PureWindowsPath(path.name).is_reserved():
                raise ListReviewRequired("Review papers with an ambiguous PDF filename")
            _owned_path(path)
            expected = (BlobManifest(item["manifest"]["sha256"], item["manifest"]["size"])
                        if item else None)
            if exists:
                found = _document(path, memory)
                if expected and found != expected:
                    if blobs is None:
                        blobs = BlobStore(cache / directory.folder / "verified")
                    replaced_here = _retired(root, path, memory) == expected
                    # A device that never ran this code in agreement has no record;
                    # bytes it once downloaded from Drive, and that are no paper's
                    # original there now, can only be this paper's earlier one.
                    replaced_there = known.has(paper, found) or (
                        found.sha256 not in current and blobs.available(found))
                    if replaced_here and not replaced_there:
                        replacing.append((paper, index.members[paper], path, found, expected))
                        if len(replacing) == 16:
                            index.replace_many(replacing)
                            for item_ in replacing:
                                known.add(item_[0], item_[3])
                            known.save()
                            replacing.clear()
                    elif replaced_there and not replaced_here:
                        from paper_daily.drive_transfer_progress import report

                        report("download", paper=paper)
                        _supersede(index, root, path, blobs, item["manifest"], expected)
                        known.add(paper, expected)
                    else:
                        title = conn.execute(
                            "SELECT title FROM papers WHERE id=?", (local,)).fetchone()
                        conflicts.append(title[0] if title and title[0] else local)
                    continue
                if expected:
                    known.add(paper, expected)
                lan = getattr(directory.files, "lan_pdf", None)
                if lan is not None:
                    from paper_daily.lan_pdf import offer_pdf

                    offer_pdf(lan, store, list_id, revision, index.grant, local, path, found.sha256)
                if not expected:
                    pending.append((paper, index.members[paper], path, found))
                    if len(pending) == 16:
                        index.publish_many(pending)
                        for item_ in pending:
                            known.add(item_[0], item_[3])
                        drive_count += len(pending)
                        originals_count(device_count, drive_count, total)
                        pending.clear()
            else:
                if blobs is None:
                    blobs = BlobStore(cache / directory.folder / "verified")
                from paper_daily.drive_transfer_progress import report

                report("download", paper=paper)
                _install(index, path, blobs, item["manifest"], expected)
                known.add(paper, expected)
                device_count += 1
                originals_count(device_count, drive_count, total)
        index.check()
        if pending:
            index.publish_many(pending)
            for item_ in pending:
                known.add(item_[0], item_[3])
            originals_count(device_count, drive_count + len(pending), total)
        if replacing:
            index.replace_many(replacing)
            for item_ in replacing:
                known.add(item_[0], item_[3])
        known.save()
        return conflicts
