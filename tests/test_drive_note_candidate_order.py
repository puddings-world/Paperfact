from sqlite3 import connect
from types import SimpleNamespace

import pytest

from paper_daily.drive_list_records import ListReviewRequired
from paper_daily.drive_reader_notes import _identity, _receive_one


def test_equivalent_note_before_the_exact_origin_does_not_block_receiving():
    conn = connect(":memory:")
    try:
        conn.executescript("""
            CREATE TABLE published_paper_ids(remote_id,local_id);
            CREATE TABLE list_papers(list_id,paper_id);
            CREATE TABLE notes(id INTEGER PRIMARY KEY,paper_id,created_at,body,kind,page,anchor);
            CREATE TABLE drive_library_note_ids(context,remote_id,incarnation,paper,local_id);
            INSERT INTO published_paper_ids VALUES('49628c8b-4c56-483b-b40d-13113be28f7b','local');
            INSERT INTO list_papers VALUES('list','local');
            INSERT INTO notes VALUES(1,'local','2026-01-01T00:00:00Z','same','note',NULL,NULL);
            INSERT INTO notes SELECT 2,paper_id,created_at,body,kind,page,anchor FROM notes;
        """)
        store = SimpleNamespace(context="mac", library_id="library")
        history = SimpleNamespace(store=store, list_id="list")
        stamp = "2026-01-01T00:00:00Z"
        op = dict(action="put", device_id="windows", incarnation="original",
                  payload=dict(paper_id="49628c8b-4c56-483b-b40d-13113be28f7b", created_at=stamp,
                               body="same", kind="note",
                               page=None, anchor=None))
        op["entity_id"] = _identity(store, 9, "local", stamp, origin="windows")
        with pytest.raises(ListReviewRequired, match="Possible existing local note"):
            _receive_one(history, conn, conn, op, None, False)
        op["entity_id"] = _identity(store, 2, "local", stamp, origin="windows")
        for _ in range(2):
            _receive_one(history, conn, conn, op, None, False)
        assert conn.execute("SELECT local_id FROM drive_library_note_ids").fetchall() == [(2,)]
        assert conn.execute("SELECT id,body FROM notes ORDER BY id").fetchall() == [
            (1, "same"), (2, "same")]
    finally:
        conn.close()
