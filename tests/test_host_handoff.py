"""The 深入分析 button can leave its work for an agent host the reader starts."""

from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication
from test_dive import conn as conn
from test_reader_chat import reader as reader_fixture
from test_research_chat import legacy as legacy_fixture

from paper_daily import host_requests
from paper_daily.desktop import ai_access, host_handoff
from paper_daily.desktop.analysis_bar import describe

reader = reader_fixture
legacy = legacy_fixture


def test_the_choice_is_off_until_the_reader_turns_it_on(conn):
    assert not host_handoff.enabled() and host_handoff.opens_agy()
    host_handoff.save(enabled=True, open_agy=False)
    assert host_handoff.enabled() and not host_handoff.opens_agy()
    host_handoff.save(enabled=False, open_agy=True)
    assert not host_handoff.enabled() and host_handoff.opens_agy()


def test_handing_over_queues_the_explanation_and_the_citations_once(conn):
    assert host_handoff.hand_over("p2") == ["citations", "dive"]
    assert host_handoff.hand_over("p2") == ["citations", "dive"]
    assert host_requests.open_features("p2") == {"dive", "citations"}
    assert host_requests.open_features("p1") == set()
    assert len(host_requests.pending()) == 2
    host_requests.finish("dive", "p2")
    assert host_requests.open_features("p2") == {"citations"}
    assert host_requests.cancel_paper("p2") == 1
    assert host_requests.open_features("p2") == set() and host_requests.pending() == []


def test_parts_already_written_are_not_handed_over_again(conn, monkeypatch):
    done = {"dive": True, "cites": False}
    monkeypatch.setattr(host_handoff.analyze, "status", lambda conn, paper_id: done)
    assert host_handoff.hand_over("p2") == ["citations"]
    host_requests.finish("citations", "p2")
    done["cites"] = True
    assert host_handoff.hand_over("p2") == [] and host_requests.pending() == []


def test_agy_is_opened_as_a_window_without_a_prompt_and_only_once(monkeypatch, tmp_path):
    started = []

    def popen(command, **options):
        started.append((command, options))
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(host_handoff, "_agy_window", None)
    monkeypatch.setattr(host_handoff.subprocess, "Popen", popen)
    monkeypatch.setattr(host_handoff.sys, "platform", "win32")
    monkeypatch.setattr(host_handoff.subprocess, "CREATE_NEW_CONSOLE", 16, raising=False)
    monkeypatch.setattr(host_handoff.shutil, "which", lambda name: None)
    assert host_handoff.open_agy() == "unavailable" and not started

    monkeypatch.setattr(host_handoff.shutil, "which", lambda name: str(tmp_path / "agy.exe"))
    assert host_handoff.open_agy() == "opened"
    [(command, options)] = started
    # Only the program: a prompt argument would make Paperfact the one running agy.
    assert command == [str(tmp_path / "agy.exe")]
    assert options["creationflags"] == 16
    assert host_handoff.open_agy() == "open" and len(started) == 1

    monkeypatch.setattr(host_handoff, "_agy_window", None)
    monkeypatch.setattr(host_handoff.sys, "platform", "linux")
    assert host_handoff.open_agy() == "unavailable" and len(started) == 1


def test_the_bar_says_it_is_waiting_and_offers_to_stop_waiting():
    view = describe({"dive": False, "cites": False, "later": False}, False, {}, waiting=True)
    assert (view["lead"], view["button"]) == ("等待外部 agent", "取消等待")
    assert host_handoff.SENTENCE in view["tip"]
    assert [kind for kind, _text in view["chips"]] == ["busy", "busy", "busy"]
    plain = describe({"dive": False, "cites": False, "later": False}, False, {})
    assert plain["button"] == "深入分析"


def test_the_button_leaves_the_work_for_the_host_instead_of_running_the_app_ai(reader, monkeypatch):
    _app, window, _view = reader
    monkeypatch.setattr(ai_access, "_bridge", None)
    spawned, opened, redrawn = [], [], []
    monkeypatch.setattr(window, "_spawn_job", lambda *args: spawned.append(args))
    monkeypatch.setattr(window.reader_page, "_load_dive", lambda: redrawn.append(1))
    monkeypatch.setattr(host_handoff, "open_agy", lambda: opened.append(1) or "opened")

    host_handoff.save(enabled=True, open_agy=False)
    window.analyse_now("local-paper")
    assert spawned == [] and opened == []
    # The paper on screen says at once that it is waiting.
    assert redrawn == [1]
    assert window.host_waiting("local-paper")
    assert host_requests.open_features("local-paper") == {"dive", "citations"}
    assert QApplication.clipboard().text() == host_handoff.SENTENCE

    host_handoff.save(enabled=True, open_agy=True)
    window.analyse_now("local-paper")
    assert opened == [1] and len(host_requests.pending()) == 2

    window.cancel_host_wait("local-paper")
    assert not window.host_waiting("local-paper")

    # Nothing left that a host can write: the button is the in-app analysis again.
    monkeypatch.setattr(
        host_handoff.analyze, "status", lambda conn, paper_id: {"dive": True, "cites": True}
    )
    window.analyse_now("local-paper")
    assert spawned == [(["analyze", "local-paper", "--retry"], "local-paper")]
    assert not window.host_waiting("local-paper")
    spawned.clear()

    host_handoff.save(enabled=False, open_agy=True)
    window.analyse_now("local-paper")
    assert spawned == [(["analyze", "local-paper", "--retry"], "local-paper")]
    assert not window.host_waiting("local-paper") and opened == [1]


def test_a_paper_that_is_gone_is_refused_without_starting_anything(reader, monkeypatch):
    _app, window, _view = reader
    monkeypatch.setattr(ai_access, "_bridge", None)
    warned = []
    monkeypatch.setattr(
        "paper_daily.desktop.main.QMessageBox.warning", lambda *args: warned.append(args[2])
    )
    monkeypatch.setattr(host_handoff, "open_agy", lambda: pytest.fail("opened agy"))
    host_handoff.save(enabled=True, open_agy=True)
    window.analyse_now("absent")
    assert len(warned) == 1 and host_requests.pending() == []
