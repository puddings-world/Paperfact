"""A replaced original reaches Drive and the other device; a mere difference does not."""

import hashlib
import sqlite3
from contextlib import closing

import pymupdf
from test_drive_sync_authority import Cloud, authority
from test_workspace_enrollment import source as source_fixture

from paper_daily.document_reader import _safe_name
from paper_daily.workspace_service import Ticket

source = source_fixture


def written(path, words):
    path.parent.mkdir(exist_ok=True)
    with pymupdf.open() as document:
        document.new_page().insert_text((50, 50), words)
        document.save(path)
    return path.read_bytes()


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def replaced_by_the_app(path, words):
    """What repdf.replace leaves on a legacy workspace: the earlier file kept aside."""
    (path.parent / "replaced").mkdir(exist_ok=True)
    path.replace(path.parent / "replaced" / path.name)
    return written(path, words)


def test_a_replacement_travels_and_a_difference_is_still_only_reported(
    source, tmp_path, monkeypatch
):
    from paper_daily import drive_sync_setup, store

    mac_db = tmp_path / "mac-library" / "papers.db"
    mac_db.parent.mkdir()
    with closing(sqlite3.connect(mac_db)) as conn, conn:
        conn.executescript(store.SCHEMA)
    cloud = Cloud()

    def enroll(path, label):
        files = authority(cloud, tmp_path / label / "authority").files
        monkeypatch.setattr(drive_sync_setup, "DriveFiles", lambda *a, **k: files)
        service = drive_sync_setup.DriveSetup(
            path, profiles=tmp_path / label / "profiles", cache=tmp_path / label / "cache",
            authorize=lambda **kwargs: files.session)
        service.sign_in(Ticket(), lambda _: None)
        assert not service.apply_library(["list"], Ticket(), lambda _: None,
                                         include_new_content=True)["reviews"]
        service.choose_pdf_sync("list", True, Ticket(), lambda _: None)
        return service

    def sync(service):
        report = service.sync_saved_library(Ticket(), lambda _: None)
        return report["reviews"], report["pdf_conflicts"]

    settled = ({}, [])
    desk_pdf = source.parent / "pdf" / "paper.pdf"
    supplement = written(desk_pdf, "Supplementary material")
    desktop = enroll(source, "desktop")
    mac = enroll(mac_db, "mac")
    assert sync(desktop) == settled and sync(mac) == settled
    with closing(sqlite3.connect(mac_db)) as conn:
        (local,) = conn.execute("SELECT paper_id FROM list_papers").fetchone()
    mac_pdf = mac_db.parent / "pdf" / (_safe_name(local) + ".pdf")
    assert mac_pdf.read_bytes() == supplement
    stale_text = mac_db.parent / "text" / (mac_pdf.stem + ".txt")
    stale_text.parent.mkdir()
    stale_text.write_text("read out of the supplement", encoding="utf-8")

    # Replaced on purpose where Drive still holds the earlier file: published over it,
    paper = replaced_by_the_app(desk_pdf, "The paper itself")
    assert sync(desktop) == settled
    assert desk_pdf.read_bytes() == paper
    # and the device still reading the earlier Drive original takes the new one. One
    # that last synchronized before it kept a record still has what it downloaded.
    (record,) = (tmp_path / "mac" / "cache").rglob("known-originals.txt")
    assert record.read_text(encoding="ascii").strip().endswith(":" + sha256(supplement))
    record.unlink()
    assert sync(mac) == settled
    assert mac_pdf.read_bytes() == paper
    # keeping its own, apart from where a local decision would be kept.
    assert (mac_pdf.parent / "replaced-by-sync" / mac_pdf.name).read_bytes() == supplement
    assert not (mac_pdf.parent / "replaced").exists() and not stale_text.exists()
    count = len(cloud.objects)
    assert sync(desktop) == settled and sync(mac) == settled and len(cloud.objects) == count

    # A file Drive never held, with nothing saying it replaced Drive's: reported, kept.
    other = written(mac_pdf, "Something else entirely")
    reviews, conflicts = sync(mac)
    assert conflicts == ["list"] and "local PDF differs" in reviews["list"]
    assert mac_pdf.read_bytes() == other and len(cloud.objects) == count
    assert sync(desktop) == settled and desk_pdf.read_bytes() == paper
    mac_pdf.write_bytes(paper)
    assert sync(mac) == settled

    # Going back to a file that was once Drive's reads both ways (replaced here, or
    # replaced elsewhere and not yet received), so neither device acts on it.
    desk_pdf.replace(desk_pdf.parent / "replaced" / "paper.pdf")
    desk_pdf.write_bytes(supplement)
    assert sync(desktop)[1] == ["list"]
    assert desk_pdf.read_bytes() == supplement and len(cloud.objects) == count
    assert sync(mac) == settled and mac_pdf.read_bytes() == paper
