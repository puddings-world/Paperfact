import json
import sqlite3
from contextlib import closing

from scripts.compare_sync_devices import snapshot, write_snapshot


def test_missing_database_and_shared_snapshot(tmp_path):
    db = tmp_path / "papers.db"
    assert "database_error" in snapshot(db) and not db.exists()
    with closing(sqlite3.connect(db)) as conn:
        conn.executescript("CREATE TABLE lists(id TEXT);"
                           "CREATE TABLE list_papers(list_id,paper_id);"
                           "INSERT INTO lists VALUES('a'),('b');"
                           "INSERT INTO list_papers VALUES('a','paper1');")
    (tmp_path / "sync.log").write_text("today\ta\tprivate name\tok\n", encoding="utf-8")
    output = tmp_path / "mac.json"
    for _ in range(2):
        write_snapshot(output, snapshot(db))
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["lists"]["a"]["papers"] == 1 and result["lists"]["b"]["papers"] == 0
    assert result["last_logged_change"]["a"]["result"] == "ok"
    assert "private name" not in output.read_text() and "paper1" not in output.read_text()
