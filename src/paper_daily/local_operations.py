"""Bounded, offline research operations shared by desktop, CLI and MCP.

The process selects one workspace at startup. No operation accepts a filesystem
path, executes paper text, downloads a URL, or calls an AI provider.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

from pydantic import ValidationError

from paper_daily import store
from paper_daily.claim_review_operations import OPERATIONS as CLAIM_REVIEW_OPERATIONS
from paper_daily.highlight_review_operations import OPERATIONS as HIGHLIGHT_REVIEW_OPERATIONS
from paper_daily.local_import_schema import PaperInput
from paper_daily.note_review_operations import OPERATIONS as NOTE_REVIEW_OPERATIONS

PREVIEW_TTL = 7 * 86400
MAX_BYTES = 2_000_000


class OperationError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _id(value, field):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", value):
        raise OperationError("invalid_input", f"{field}: use 1–128 letters, numbers, . _ : -")
    return value


def _page(limit, offset):
    if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or offset < 0:
        raise OperationError("invalid_input", "limit must be 1–100; offset must be nonnegative")


@contextmanager
def _read():
    database = Path(store.DB_PATH).resolve(strict=True)
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=0.2)) as conn:
        conn.row_factory = sqlite3.Row
        yield conn


def _recovery_workspace():
    if not Path(store.DB_PATH).is_file():
        return False
    with _read() as conn:
        return (
            conn.execute("SELECT 1 FROM sqlite_master WHERE name='recovery_identity'").fetchone()
            is not None
        )


def bootstrap():
    if not _recovery_workspace():
        store.init_db()


def list_collections(limit=100, offset=0):
    _page(limit, offset)
    with _read() as conn:
        total = conn.execute("SELECT COUNT(*) FROM lists").fetchone()[0]
        rows = conn.execute(
            "SELECT l.id,l.name,COUNT(lp.paper_id) AS count FROM lists l "
            "LEFT JOIN list_papers lp ON lp.list_id=l.id GROUP BY l.id "
            "ORDER BY l.created_at,l.id LIMIT ? OFFSET ?",
            (limit, offset),
        )
        return {
            "lists": [dict(r) for r in rows],
            "total": total,
            "next_offset": offset + limit if offset + limit < total else None,
        }


def read_collection(list_id, limit=100, offset=0):
    _id(list_id, "list_id")
    _page(limit, offset)
    with _read() as conn:
        listing = conn.execute("SELECT id,name FROM lists WHERE id=?", (list_id,)).fetchone()
        if not listing:
            raise OperationError("not_found", "List does not exist in this workspace")
        total = conn.execute(
            "SELECT COUNT(*) FROM list_papers WHERE list_id=?", (list_id,)
        ).fetchone()[0]
        rows = conn.execute(
            "SELECT p.id,p.title,p.year,p.doi,p.arxiv_id,p.page_url,p.pdf_url,lp.position "
            "FROM list_papers lp JOIN papers p ON p.id=lp.paper_id WHERE lp.list_id=? "
            "ORDER BY lp.position,p.id LIMIT ? OFFSET ?",
            (list_id, limit, offset),
        )
        return {
            **dict(listing),
            "papers": [dict(r) for r in rows],
            "total": total,
            "next_offset": offset + limit if offset + limit < total else None,
        }


def _matches(conn, paper):
    exact = set()
    if paper["doi"]:
        exact.update(
            r[0]
            for r in conn.execute(
                "SELECT id FROM papers WHERE doi=? COLLATE NOCASE", (paper["doi"],)
            )
        )
    if paper["arxiv_id"]:
        # Stored IDs from older importers may still carry a version suffix.
        for row in conn.execute(
            "SELECT id,arxiv_id FROM papers WHERE arxiv_id=? OR arxiv_id LIKE ?",
            (paper["arxiv_id"], paper["arxiv_id"] + "v%"),
        ):
            if re.sub(r"v\d+$", "", row["arxiv_id"]) == paper["arxiv_id"]:
                exact.add(row["id"])
    similar = [
        r[0]
        for r in conn.execute(
            "SELECT id FROM papers WHERE title_key=? ORDER BY id LIMIT 20",
            (store.title_key(paper["title"]),),
        )
    ]
    return sorted(exact), similar


def propose(name: str, papers: list[dict], target_list_id: str | None = None) -> dict:
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 200:
        raise OperationError("invalid_input", "name must contain 1–200 characters")
    if not isinstance(papers, list) or not 1 <= len(papers) <= 500:
        raise OperationError("invalid_input", "Provide between 1 and 500 papers")
    if len(_json(papers).encode("utf-8")) > MAX_BYTES:
        raise OperationError("invalid_input", "Paper input exceeds 2 MB")
    try:
        normalized = [PaperInput.model_validate(p).model_dump() for p in papers]
    except ValidationError as exc:
        # Do not echo an arbitrary submitted document into logs or errors.
        issue = exc.errors(include_input=False)[0]
        raise OperationError("invalid_input", f"{issue['loc']}: {issue['msg']}") from None
    if target_list_id is not None:
        _id(target_list_id, "target_list_id")
    preview = {
        "preview_id": uuid.uuid4().hex,
        "name": name.strip(),
        "target_list_id": target_list_id,
        "expires_at": int(time.time()) + PREVIEW_TTL,
        "papers": normalized,
    }
    items = []
    with store.connect(timeout=0.2) as conn:
        if (
            target_list_id
            and not conn.execute("SELECT 1 FROM lists WHERE id=?", (target_list_id,)).fetchone()
        ):
            raise OperationError("not_found", "Target list does not exist")
        for i, paper in enumerate(normalized):
            exact, similar = _matches(conn, paper)
            items.append(
                {
                    "candidate_id": str(i),
                    "title": paper["title"],
                    "identity_matches": exact,
                    "title_matches": similar,
                    "warning": (
                        "Conflicting identities: resolve before saving"
                        if len(exact) > 1
                        else "Title match requires explicit reuse"
                        if similar and not exact
                        else "No identifiers; title is not proof of identity"
                        if not paper["doi"] and not paper["arxiv_id"]
                        else ""
                    ),
                }
            )
        conn.execute("DELETE FROM integration_previews WHERE expires_at < ?", (int(time.time()),))
        conn.execute(
            "INSERT INTO integration_previews VALUES(?,?,?)",
            (preview["preview_id"], _json(preview), preview["expires_at"]),
        )
    return {k: v for k, v in preview.items() if k != "papers"} | {"items": items}


def discard(preview_id: str) -> dict:
    _id(preview_id, "preview_id")
    with store.connect(timeout=0.2) as conn:
        conn.execute("DELETE FROM integration_previews WHERE id=?", (preview_id,))
    return {"discarded": True}


def inspect_operation(operation_id: str) -> dict:
    _id(operation_id, "operation_id")
    with _read() as conn:
        row = conn.execute(
            "SELECT result FROM integration_operations WHERE id=?", (operation_id,)
        ).fetchone()
        if not row:
            return {"operation_id": operation_id, "state": "not_committed"}
        return {"operation_id": operation_id, "state": "committed", "result": json.loads(row[0])}


def commit(
    preview_id: str, operation_id: str, selected: list[str], reuse: dict[str, str] | None = None
) -> dict:
    _id(preview_id, "preview_id")
    _id(operation_id, "operation_id")
    if (
        not isinstance(selected, list)
        or not 1 <= len(selected) <= 500
        or any(not isinstance(i, str) or not re.fullmatch(r"0|[1-9]\d{0,2}", i) for i in selected)
        or len(set(selected)) != len(selected)
    ):
        raise OperationError(
            "invalid_input", "Select 1–500 distinct candidate IDs in reading order"
        )
    reuse = {} if reuse is None else reuse
    if (
        not isinstance(reuse, dict)
        or any(k not in selected for k in reuse)
        or any(not isinstance(v, str) for v in reuse.values())
    ):
        raise OperationError(
            "invalid_input", "reuse maps selected candidate IDs to existing paper IDs"
        )
    digest = hashlib.sha256(_json([preview_id, selected, reuse]).encode()).hexdigest()
    with store.connect(timeout=0.2) as conn:
        conn.execute("BEGIN IMMEDIATE")
        prior = conn.execute(
            "SELECT fingerprint,result FROM integration_operations WHERE id=?", (operation_id,)
        ).fetchone()
        if prior:
            if prior["fingerprint"] != digest:
                raise OperationError(
                    "conflict", "operation_id already used for a different request"
                )
            return json.loads(prior["result"])
        row = conn.execute(
            "SELECT payload,expires_at FROM integration_previews WHERE id=?", (preview_id,)
        ).fetchone()
        if not row or row["expires_at"] < time.time():
            raise OperationError(
                "expired_preview", "Preview was discarded or expired; propose again"
            )
        preview = json.loads(row["payload"])
        if any(int(i) >= len(preview["papers"]) for i in selected):
            raise OperationError("invalid_input", "Selection contains an unknown candidate ID")
        list_id = preview["target_list_id"] or "list-" + uuid.uuid4().hex
        if preview["target_list_id"]:
            if not conn.execute("SELECT 1 FROM lists WHERE id=?", (list_id,)).fetchone():
                raise OperationError("not_found", "Target list was deleted; propose again")
        else:
            conn.execute(
                "INSERT INTO lists(id,name,created_at) VALUES(?,?,?)",
                (list_id, preview["name"], store.now()),
            )
        position = conn.execute(
            "SELECT COALESCE(MAX(position),-1) FROM list_papers WHERE list_id=?", (list_id,)
        ).fetchone()[0]
        added, paper_ids, warnings = 0, [], []
        for candidate in selected:
            paper = preview["papers"][int(candidate)]
            exact, similar = _matches(conn, paper)
            if len(exact) > 1:
                raise OperationError(
                    "identity_conflict", f"Candidate {candidate} has conflicting IDs"
                )
            chosen = reuse.get(candidate)
            if chosen and (chosen not in (exact or similar)):
                raise OperationError(
                    "identity_conflict", f"Candidate {candidate}: invalid reuse match"
                )
            existing = chosen or (exact[0] if exact else None)
            if existing:
                saved = conn.execute(
                    "SELECT doi,arxiv_id FROM papers WHERE id=?", (existing,)
                ).fetchone()
                for field in ("doi", "arxiv_id"):
                    old = saved[field] or ""
                    old = old.lower() if field == "doi" else re.sub(r"v\d+$", "", old)
                    if old and paper[field] and old != paper[field]:
                        raise OperationError(
                            "identity_conflict", f"Candidate {candidate}: conflicting {field}"
                        )
                paper_id = existing
                # Curated metadata is not overwritten. Fill only missing identifiers/URLs.
                conn.execute(
                    "UPDATE papers SET doi=COALESCE(NULLIF(doi,''),?), "
                    "arxiv_id=COALESCE(NULLIF(arxiv_id,''),?), "
                    "page_url=COALESCE(NULLIF(page_url,''),?), "
                    "pdf_url=COALESCE(NULLIF(pdf_url,''),?) WHERE id=?",
                    (
                        paper["doi"] or None,
                        paper["arxiv_id"] or None,
                        paper["url"] or None,
                        paper["pdf_url"] or None,
                        paper_id,
                    ),
                )
            else:
                if similar:
                    warnings.append(f"Candidate {candidate}: similar title kept separate")
                paper_id = "ref:" + uuid.uuid4().hex
                store.upsert_papers(
                    conn,
                    [
                        dict(
                            id=paper_id,
                            title=paper["title"],
                            # An arXiv id with no venue is a preprint until `venues` finds more.
                            venue="arXiv"
                            if paper["arxiv_id"] and paper["venue"] in ("", "unknown")
                            else paper["venue"] or "unknown",
                            year=paper["year"],
                            authors_json=_json(paper["authors"]),
                            doi=paper["doi"] or None,
                            arxiv_id=paper["arxiv_id"] or None,
                            page_url=paper["url"] or None,
                            pdf_url=paper["pdf_url"] or None,
                            source="local-integration",
                        )
                    ],
                )
            if not conn.execute(
                "SELECT 1 FROM list_papers WHERE list_id=? AND paper_id=?", (list_id, paper_id)
            ).fetchone():
                position += 1
                conn.execute(
                    "INSERT INTO list_papers(list_id,paper_id,position,citation,added_at) "
                    "VALUES(?,?,?,?,?)",
                    (list_id, paper_id, position, paper["reason"] or paper["title"], store.now()),
                )
                added += 1
            paper_ids.append(paper_id)
        result = {
            "operation_id": operation_id,
            "list_id": list_id,
            "added": added,
            "selected": len(selected),
            "paper_ids": paper_ids,
            "warnings": warnings,
        }
        conn.execute(
            "INSERT INTO integration_operations VALUES(?,?,?,?)",
            (operation_id, digest, _json(result), store.now()),
        )
        conn.execute("INSERT INTO integration_changes(list_id) VALUES(?)", (list_id,))
        return result


def audit_paper(paper_id: str | None = None, *, corpus_key: str | None = None,
                list_id: str | None = None) -> dict:
    """Read-only owned-source checks of saved paper/corpus or list-report evidence."""
    if list_id is not None:
        if paper_id is not None or corpus_key is not None:
            raise OperationError("invalid_input", "Choose a paper/corpus or a list, not both")
        _id(list_id, "list_id")
        from paper_daily import survey_audit, survey_reader

        try:
            saved = survey_reader.read(store.DB_PATH, list_id)
            return survey_audit.audit(saved)
        except (OSError, ValueError):
            raise OperationError("audit_unavailable", "Saved list source check unavailable; "
                                 "refresh the report and inspect its originals") from None
    if not isinstance(paper_id, str) or not paper_id.strip() or len(paper_id) > 512:
        raise OperationError("invalid_input", "paper_id must identify a saved paper")
    from pathlib import Path

    from paper_daily import audit_inputs
    from paper_daily.config import PDF_DIR
    from paper_daily.document_reader import from_workspace

    try:
        database = Path(store.DB_PATH).resolve(strict=True)
        if corpus_key is not None:
            if (not isinstance(corpus_key, str) or len(corpus_key) != 36
                    or str(uuid.UUID(corpus_key)) != corpus_key):
                raise ValueError("Select an exact saved corpus UUID")
            from concurrent.futures import ThreadPoolExecutor

            from paper_daily import audit_lineage, lineage_sets, research_generation
            from paper_daily.manual_highlight_ops import observe_owner

            rows = lineage_sets.saved(database, paper_id, corpus_id=corpus_key)
            if len(rows) != 1:
                raise ValueError("Select one current saved Lineage corpus")
            owner = observe_owner(
                database, paper_id, expected_native=research_generation._identity(database)
            )
            with ThreadPoolExecutor(max_workers=1) as worker:
                prepared = worker.submit(audit_lineage.prepare, owner, rows[0]).result()
            return prepared.for_delivery(owner, rows[0])
        document = from_workspace(database, legacy_root=PDF_DIR).resolve(paper_id)
        return audit_inputs.AuditCapture.capture(database, paper_id, document=document).run()
    except (OSError, ValueError) as error:
        raise OperationError(
            getattr(error, "code", "audit_unavailable"),
            "Evidence check unavailable; retain research and reopen the owned original or retry",
        ) from None


def _reading(fn):
    """research_read reports its own errors; give them the shared envelope."""
    from functools import wraps

    @wraps(fn)
    def call(*args, **kwargs):
        from paper_daily.research_read import ReadError

        try:
            return fn(*args, **kwargs)
        except ReadError as error:
            raise OperationError(error.code, str(error)) from None

    return call


def read_paper(paper_id, sections=None, max_chars=20_000, offset=0):
    from paper_daily import research_read

    return _reading(research_read.read_paper)(paper_id, sections, max_chars, offset)


def list_context(list_id):
    from paper_daily import research_read

    return _reading(research_read.list_context)(_id(list_id, "list_id"))


def search_papers(query, list_id=None, limit=20):
    from paper_daily import research_read

    if list_id is not None:
        _id(list_id, "list_id")
    return _reading(research_read.search_papers)(query, list_id, limit)


def dive_task(paper_id):
    """The deep dive an agent host writes with its own model account."""
    from paper_daily import dive

    paper_id = _id(paper_id, "paper_id")
    try:
        return dive.task(paper_id)
    except ValueError as error:
        raise OperationError("dive_task_unavailable", str(error)) from None


def dive_save(paper_id, body):
    from paper_daily import dive, host_requests

    paper_id = _id(paper_id, "paper_id")
    if not isinstance(body, str) or len(body) > 200_000:
        raise OperationError("invalid_input", "body must be text of at most 200,000 characters")
    try:
        written, reason = dive.save_answer(paper_id, body)
    except ValueError as error:
        raise OperationError("dive_answer_rejected", str(error)) from None
    if written is None:
        raise OperationError("dive_answer_rejected", reason)
    host_requests.finish("dive", paper_id)
    return {"saved": True, "chars": len(written), "spec": dive.DIVE_SPEC}


def citation_task(paper_id, limit=120):
    """The reference analysis an agent host answers with its own model account."""
    from paper_daily import cites

    _citation_limit(limit)
    paper_id = _id(paper_id, "paper_id")
    try:
        return cites.task(paper_id, limit)
    except ValueError as error:
        raise OperationError("citation_task_unavailable", str(error)) from None


def citation_save(paper_id, entries, limit=120):
    from paper_daily import cites, host_requests

    _citation_limit(limit)
    saved, reason = cites.save(_id(paper_id, "paper_id"), entries, limit)
    if not saved:
        raise OperationError("citation_answer_rejected", reason or "No reference was saved")
    if not reason:
        # A partial answer leaves the request open for the host to finish.
        host_requests.finish("citations", paper_id)
    return {"saved": saved, "complete": not reason, "reason": reason}


def ask_task(paper_id=None, question=None, request_id=None):
    """A question about a paper that an agent host answers with its own model account."""
    from paper_daily import ask_host

    if (request_id is None) == (paper_id is None and question is None):
        raise OperationError("invalid_input", "Give paper_id and question, or request_id alone")
    if request_id is None:
        paper_id = _id(paper_id, "paper_id")
        if not isinstance(question, str) or not question.strip() or len(question) > 4000:
            raise OperationError("invalid_input", "question must be 1–4,000 characters")
    elif not isinstance(request_id, str):
        raise OperationError("invalid_input", "request_id must be text")
    try:
        return ask_host.task(paper_id, question, request_id=request_id)
    except ValueError as error:
        raise OperationError("ask_task_unavailable", str(error)) from None


def ask_save(request_id, answer):
    from paper_daily import ask_host

    if not isinstance(request_id, str):
        raise OperationError("invalid_input", "request_id must be text")
    if not isinstance(answer, str) or len(answer) > 100_000:
        raise OperationError("invalid_input", "answer must be text of at most 100,000 characters")
    try:
        return ask_host.save(request_id, answer)
    except ValueError as error:
        raise OperationError("ask_answer_rejected", str(error)) from None


def pending_tasks(limit=20):
    """What the reader left for an agent host to answer."""
    from paper_daily import host_requests

    if type(limit) is not int or not 1 <= limit <= 100:
        raise OperationError("invalid_input", "limit must be 1–100")
    return {"requests": host_requests.pending(limit)}


def _citation_limit(limit):
    if type(limit) is not int or not 1 <= limit <= 120:
        raise OperationError("invalid_input", "limit must be 1–120")


OPERATIONS = {
    **NOTE_REVIEW_OPERATIONS,
    **CLAIM_REVIEW_OPERATIONS,
    **HIGHLIGHT_REVIEW_OPERATIONS,
    "lists.list": list_collections,
    "lists.read": read_collection,
    "lists.context": list_context,
    "papers.search": search_papers,
    "papers.read": read_paper,
    "analysis.audit": audit_paper,
    "imports.propose": propose,
    "imports.commit": commit,
    "imports.discard": discard,
    "operations.inspect": inspect_operation,
    "research.citations.task": citation_task,
    "research.citations.save": citation_save,
    "research.dive.task": dive_task,
    "research.dive.save": dive_save,
    "research.tasks.pending": pending_tasks,
    "research.ask.task": ask_task,
    "research.ask.save": ask_save,
}


def dispatch(operation: str, arguments: dict) -> dict:
    """The same JSON envelope and error codes on all transports."""
    import inspect
    import sqlite3

    try:
        if operation not in OPERATIONS:
            raise OperationError("unknown_operation", "Unknown operation")
        fn = OPERATIONS[operation]
        if not isinstance(arguments, dict):
            raise OperationError("invalid_input", "Arguments must be a JSON object")
        try:
            inspect.signature(fn).bind(**arguments)
        except TypeError:
            raise OperationError("invalid_input", "Missing or unexpected arguments") from None
        if (
            operation
            in {
                "imports.propose",
                "imports.commit",
                "imports.discard",
                "research.citations.save",
                "research.dive.save",
                "research.ask.task",
                "research.ask.save",
            }
            and _recovery_workspace()
        ):
            raise OperationError(
                "read_only_workspace", "Create an editable copy before changing recovered research"
            )
        return {"ok": True, "result": fn(**arguments)}
    except OperationError as exc:
        return {"ok": False, "error": {"code": exc.code, "message": str(exc)}}
    except sqlite3.OperationalError:
        return {
            "ok": False,
            "error": {
                "code": "storage_unavailable",
                "message": "Workspace unavailable or busy; retry using the same operation_id",
            },
        }
