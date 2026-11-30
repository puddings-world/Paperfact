"""The 深入分析 button can leave its work for an agent host instead of the in-app AI.

Paperfact queues the request and, at most, opens the host's own window. The reader
starts the host's turn: its subscription is theirs to spend, and Antigravity's terms
do not let another app drive it.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from paper_daily import analyze, host_requests
from paper_daily.store import connect, get_kv, set_kv

ENABLED_KEY = "ui.analysis_host"
OPEN_AGY_KEY = "ui.analysis_host_open_agy"
# What the reader says in the host; the connected skill maps it to the queue.
SENTENCE = "處理 Paperfact 的待辦"
# host feature -> the analysis step whose completion makes it unnecessary
FEATURES = {"dive": "dive", "citations": "cites"}

_agy_window: subprocess.Popen | None = None


def enabled() -> bool:
    with connect() as conn:
        return get_kv(conn, ENABLED_KEY) == "1"


def opens_agy() -> bool:
    with connect() as conn:
        return get_kv(conn, OPEN_AGY_KEY, "1") == "1"


def save(*, enabled: bool, open_agy: bool) -> None:
    with connect() as conn:
        set_kv(conn, ENABLED_KEY, "1" if enabled else "0")
        set_kv(conn, OPEN_AGY_KEY, "1" if open_agy else "0")


def hand_over(paper_id: str) -> list[str]:
    """Queue what a host can still write for this paper; the features now waiting."""
    with connect() as conn:
        done = analyze.status(conn, paper_id)
    for feature, step in FEATURES.items():
        if not done.get(step):
            host_requests.request(feature, paper_id)
    return sorted(host_requests.open_features(paper_id))


def open_agy() -> str:
    """Show an agy window the reader types into: "opened", "open" or "unavailable"."""
    global _agy_window
    if _agy_window is not None and _agy_window.poll() is None:
        return "open"
    command = shutil.which("agy")
    if command is None or sys.platform != "win32":
        return "unavailable"
    try:
        # No prompt argument: an initial prompt would make Paperfact the one running agy.
        _agy_window = subprocess.Popen(
            [command], cwd=Path.home(), creationflags=subprocess.CREATE_NEW_CONSOLE
        )
    except OSError:
        return "unavailable"
    return "opened"
