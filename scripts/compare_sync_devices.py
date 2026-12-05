"""Compare Paperfact device snapshots using a user-selected private shared directory."""

import argparse
import json
import os
import sqlite3
import sys
import tempfile
import time
from contextlib import closing, suppress
from pathlib import Path


def snapshot(database):
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    result = {"schema": 1, "observed_utc": stamp}
    try:
        with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro",
                                     uri=True, timeout=1)) as conn:
            rows = conn.execute(
                "SELECT l.id, COUNT(m.paper_id) FROM lists l "
                "LEFT JOIN list_papers m ON m.list_id=l.id GROUP BY l.id ORDER BY l.id"
            )
            result["lists"] = {key: {"papers": count} for key, count in rows}
    except sqlite3.Error as exc:
        result["database_error"] = getattr(exc, "sqlite_errorname", type(exc).__name__)
    try:
        with database.with_name("sync.log").open("rb") as log:
            size = log.seek(0, 2)
            log.seek(max(0, size - 32768))
            if size > 32768:
                log.readline()
            latest = {}
            for line in log.read().decode("utf-8", errors="replace").splitlines():
                parts = line.split("\t", 3)
                if len(parts) == 4:
                    when, key, _, reason = parts
                    latest[key] = {"device_time": when, "result": reason[:200]}
            result["last_logged_change"] = latest
    except OSError as exc:
        result["log_error"] = type(exc).__name__
    return result


def write_snapshot(path, result):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     prefix=".snapshot-", delete=False) as stream:
        temp = Path(stream.name)
        try:
            json.dump(result, stream, ensure_ascii=False, indent=2)
        except BaseException:
            stream.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--device", choices=("mac", "windows"),
                        default="mac" if sys.platform == "darwin" else "windows")
    parser.add_argument("--watch", action="store_true", help="Refresh every minute until Ctrl+C")
    args = parser.parse_args()
    db = args.database
    if db is None:
        if "PAPERFACT_DATA" in os.environ:
            db = Path(os.environ["PAPERFACT_DATA"]) / "papers.db"
        elif sys.platform == "darwin":
            db = Path.home() / "Library/Application Support/Paperfact/papers.db"
        else:
            parser.error("Supply --database with the active Paperfact database path.")
    if not args.output_dir.is_dir():
        parser.error("Choose an existing private shared directory.")
    path = args.output_dir / (args.device + ".json")
    while True:
        try:
            result = snapshot(db)
            write_snapshot(path, result)
            print(result["observed_utc"], path, result.get("database_error", "saved"), flush=True)
        except OSError as exc:
            if not args.watch:
                raise
            print(type(exc).__name__, file=sys.stderr, flush=True)
        if not args.watch:
            return
        time.sleep(60)


if __name__ == "__main__":
    with suppress(KeyboardInterrupt):
        main()

