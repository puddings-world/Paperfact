"""The passage the explanation is at is shown in the original beside it."""

import importlib.util
import json
import os
import subprocess
import sys

import pytest
from PySide6.QtWidgets import QApplication
from test_manual_highlight_ops import QUOTE
from test_manual_highlight_ui import loaded as _loaded
from test_research_generation import workspace as _workspace

from paper_daily import provenance
from paper_daily.desktop import rich_view
from paper_daily.desktop.main import palette
from paper_daily.web_assets import WEB_DIR

workspace, loaded = _workspace, _loaded


def linked(selection):
    return " ".join(word.text for word in selection._linked)


def test_the_original_shows_the_passage_being_read_without_selecting_it(loaded):
    reader = loaded.widget
    selection = reader.pdf.selection
    reader._sources = {
        "dive:0/q0": dict(id="dive:0/q0", kind="quote", text=QUOTE, page=1),
        "dive:0": dict(id="dive:0", kind="section", text="一句話結論", page=None),
    }
    reader.tabs.setCurrentWidget(reader.dive_view)
    assert reader.follow_source.isChecked()

    reader._show_source("dive:0/q0")
    assert linked(selection) == QUOTE and not selection.selected_text()
    # A section the paper has no place for clears the mark instead of keeping a stale one.
    reader._show_source("dive:0")
    assert selection._linked == []
    reader._show_source("dive:0/q0")
    reader._show_source("")
    assert selection._linked == []


def test_a_likeness_is_marked_from_its_terms_and_not_as_the_papers_words(loaded):
    reader = loaded.widget
    selection = reader.pdf.selection
    reader._sources = {
        "p": dict(id="p", kind="near", text="x", page=1, exact=False,
                  terms={"original": 1.5, "experiment": 1.5}),
        "f": dict(id="f", kind="pointer", text="x", page=1, exact=True, find="Original"),
        "q": dict(id="q", kind="quote", text=QUOTE, page=1),
    }  # fmt: skip
    reader.tabs.setCurrentWidget(reader.dive_view)
    reader._show_source("p")
    assert linked(selection) == QUOTE and selection._linked_exact is False
    reader._show_source("q")
    assert linked(selection) == QUOTE and selection._linked_exact is True
    # A pointer's mark runs on into what follows the label.
    reader._show_source("f")
    assert linked(selection).startswith(QUOTE) and selection._linked_exact is True
    assert len(selection._linked) > 1


def test_answers_and_the_passage_a_question_was_asked_about_lead_to_the_original(
    loaded, monkeypatch
):
    reader = loaded.widget
    selection = reader.pdf.selection
    chosen = selection.find(0, QUOTE)
    sent, seen = [], []

    def passages(texts, pages):
        seen.append(texts)
        return [dict(id="chat:2/q0", kind="quote", text=QUOTE, page=1, find=QUOTE)]

    monkeypatch.setattr(provenance, "passages", passages)
    monkeypatch.setattr(reader.chat_view, "rich", True)
    monkeypatch.setattr(reader.chat_view, "set_targets", sent.append)
    reader._sources = {"dive:0": dict(id="dive:0", kind="section", text="x", page=None,
                                      owner="dive")}  # fmt: skip
    reader._chat_snapshot = {"rows": [
        {"row": dict(id=1, role="user", body="為什麼?關於這段原文:Original experiment",
                     page=1, anchor=json.dumps(chosen))},
        {"row": dict(id=2, role="assistant", body="因為 ...", page=None, anchor=None)},
        {"row": dict(id=3, role="user", body="沒選段落的問題", page=None, anchor=None)},
        {"row": dict(id=4, role="user", body="壞掉的", page=1, anchor="{not json")},
    ]}  # fmt: skip
    reader._prepare_chat_sources()
    assert reader._source_work.wait()
    loaded.app.processEvents()
    assert seen == [[("chat:2", "因為 ...")]]
    assert [t["id"] for t in sent[-1]] == ["chat:1", "chat:2/q0"]
    assert sent[-1][0]["text"] == "為什麼?"
    # The explanation's passages are not displaced by the chat's.
    assert set(reader._sources) == {"dive:0", "chat:1", "chat:2/q0"}

    # Scrolling the chat moves the original only while the chat is the tab shown.
    reader.tabs.setCurrentWidget(reader.dive_view)
    reader._show_source("chat:1", tab=reader.ask_tab)
    assert selection._linked == []
    reader.tabs.setCurrentWidget(reader.ask_tab)
    reader._show_source("chat:1", tab=reader.ask_tab)
    assert linked(selection) == QUOTE
    reader._show_source("chat:2/q0", tab=reader.ask_tab)
    assert linked(selection) == QUOTE

    reader._clear_sources()
    assert reader._sources == {} and sent[-1] == []


def test_following_can_be_switched_off_and_a_click_still_leads_there(loaded):
    reader = loaded.widget
    selection = reader.pdf.selection
    reader._sources = {"q": dict(id="q", kind="quote", text=QUOTE, page=1)}
    reader.tabs.setCurrentWidget(reader.dive_view)
    reader._show_source("q")
    reader.follow_source.setChecked(False)
    assert selection._linked == []
    reader._show_source("q")
    assert selection._linked == []
    reader._show_source("q", asked=True)
    assert linked(selection) == QUOTE

    # Another tab's scrolling never moves the original.
    reader.follow_source.setChecked(True)
    selection.show_linked(None)
    reader.tabs.setCurrentIndex(1)
    reader._show_source("q")
    assert selection._linked == []


def test_a_passage_is_scrolled_to_only_when_it_is_out_of_view(loaded):
    selection = loaded.widget.pdf.selection
    anchor = selection.find(0, QUOTE)
    bar = selection.view.verticalScrollBar()
    bar.setValue(0)
    assert selection.show_linked(anchor) and bar.value() == 0
    assert not selection.show_linked({"p0": 0, "o0": 900, "p1": 0, "o1": 950})
    assert not selection.show_linked(None) and selection._linked == []


def test_targets_are_matched_off_the_window_thread_for_the_paper_on_screen(loaded, monkeypatch):
    reader = loaded.widget
    seen, sent = [], []

    def targets(dive, close, pages):
        seen.append(pages)
        return [dict(id="dive:0/q0", kind="quote", text=QUOTE, page=1)]

    monkeypatch.setattr(provenance, "targets", targets)
    monkeypatch.setattr(reader.dive_view, "rich", True)
    monkeypatch.setattr(reader.dive_view, "set_targets", sent.append)
    reader._dive_highlights = {"items": [{"text": QUOTE, "page": 1}]}
    reader._prepare_sources()
    assert reader._source_work.wait()
    loaded.app.processEvents()
    assert QUOTE in seen[-1][0]
    assert [t["id"] for t in sent[-1]] == ["dive:0/q0", "highlight:0"]
    assert sent[-1][1]["index"] == 0
    assert reader._source_anchor("highlight:0") == reader.pdf.selection.find(0, QUOTE)

    # Leaving the paper forgets its passages and the mark they left.
    reader._show_source("dive:0/q0", asked=True)
    reader._clear_sources()
    assert reader._sources == {} and sent[-1] == []
    assert reader.pdf.selection._linked == []


def test_the_plain_view_reports_nothing_and_the_page_messages_are_told_apart(monkeypatch):
    QApplication.instance() or QApplication([])
    view = rich_view.RichView(palette())
    assert not view.rich
    view.set_targets([dict(id="dive:0", kind="section", text="x", page=None)])
    seen = []
    view.sourceVisible.connect(lambda ident: seen.append(("visible", ident)))
    view.sourceClicked.connect(lambda ident: seen.append(("jump", ident)))
    view.page_said("paperfact-visible:dive:0/q1")
    view.page_said("paperfact-visible:")
    view.page_said("paperfact-jump:close:3")
    view.page_said("Uncaught TypeError: something else the page logged")
    assert seen == [("visible", "dive:0/q1"), ("visible", ""), ("jump", "close:3")]


SCRIPT = r"""
import json, sys
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMainWindow
from paper_daily.desktop import rich_view
from paper_daily.desktop.main import palette

sys.excepthook = lambda *exc: (sys.__excepthook__(*exc), sys.exit(1))

rich_view.prepare()
app = QApplication(sys.argv)
win = QMainWindow()
view = rich_view.RichView(palette())
assert view.rich
win.setCentralWidget(view)
win.resize(700, 500)
win.show()
said = []
view.sourceVisible.connect(lambda ident: said.append(["visible", ident]))
view.sourceClicked.connect(lambda ident: said.append(["jump", ident]))
filler = "".join(f"<p>filler paragraph {n}</p>" for n in range(40))
card = ("<table><tr><td>問<br>why does it work</td></tr>"
        "<tr><td><p>card answer text here</p><p>another paragraph</p></td></tr></table>")
body = ("<h2>1 Overview</h2><p>They write “we normalise each layer's inputs” here.</p>"
        + filler + "<h2>3 <em>Method</em></h2><p>plain</p>" + filler + card)
targets = [
    {"id": "dive:0", "kind": "section", "text": "1 Overview", "page": None},
    {"id": "dive:0/q0", "kind": "quote", "text": "we normalise each layer's inputs", "page": 2},
    {"id": "close:1", "kind": "section", "text": "3 Method", "page": 4},
    {"id": "close:1/p0", "kind": "near", "text": "filler paragraph 39", "page": 5,
     "exact": False, "terms": {"filler": 1.2}},
    {"id": "chat:1", "kind": "asked", "text": "why does it work", "page": 2, "exact": True},
    {"id": "chat:1/p0", "kind": "near", "text": "card answer text here", "page": 2,
     "exact": False, "terms": {"card": 1.2}},
]
NOTE = "(document.getElementById('src-note') || {}).textContent || ''"
notes = []
LOOK = '''JSON.stringify(Array.prototype.map.call(
  document.querySelectorAll('[data-src]'), function (e) {
    return [e.tagName, e.getAttribute('data-src'), e.className]; }))'''
seen = []

def run(script, then):
    view.view.page().runJavaScript(script, 0, then)

def look(then):
    run(LOOK, lambda found: (seen.append(json.loads(found)), then()))

def step2():
    run("document.querySelector('[data-src=\"close:1\"]').scrollIntoView(); 1", lambda _r: None)
    QTimer.singleShot(700, lambda: look(step3))

def step3():
    run("document.querySelector('[data-src=\"dive:0/q0\"]').click(); 1", lambda _r: None)
    QTimer.singleShot(300, step4)

def step4():
    run(NOTE, notes.append)
    view.set_targets([{"id": "dive:0", "kind": "section", "text": "1 Overview", "page": None}])
    QTimer.singleShot(300, step5)

def step5():
    run(NOTE, notes.append)
    view.set_targets([])
    QTimer.singleShot(300, lambda: (run(NOTE, notes.append), look(finish)))

def finish():
    print("RESULT " + json.dumps({"seen": seen, "said": said, "notes": notes}))
    app.quit()

view.setHtml(body)
view.set_targets(targets)
def ready():
    # The page loads slower on a busy machine; a fixed wait read it too early.
    run("document.querySelectorAll('[data-src]').length",
        lambda n: look(step2) if n else QTimer.singleShot(300, ready))

QTimer.singleShot(1500, ready)
QTimer.singleShot(20000, lambda: (print("RESULT timeout"), app.quit()))
app.exec()
"""


@pytest.mark.skipif(sys.platform != "win32", reason="checked against the Windows window system")
@pytest.mark.skipif(
    importlib.util.find_spec("PySide6.QtWebEngineWidgets") is None
    or not (WEB_DIR / "katex" / "katex.min.js").exists(),
    reason="needs Qt WebEngine and the vendored web assets",
)
def test_the_real_page_marks_its_passages_and_reports_the_one_at_the_reading_line():
    env = {
        k: v for k, v in os.environ.items() if k not in ("PAPERFACT_PLAIN_VIEWS", "QT_QPA_PLATFORM")
    }
    done = subprocess.run(
        [sys.executable, "-c", SCRIPT],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        encoding="utf-8",
    )
    line = next((x for x in done.stdout.splitlines() if x.startswith("RESULT ")), None)
    assert line and "timeout" not in line, done.stdout[-2000:] + done.stderr[-2000:]
    result = json.loads(line[len("RESULT ") :])
    first, scrolled, cleared = result["seen"]
    assert first == [
        ["H2", "dive:0", "src-linked"],
        ["P", "dive:0/q0", "src-linked src-located src-active"],
        ["P", "close:1/p0", "src-linked src-located src-near"],
        ["H2", "close:1", "src-linked src-located"],
        # In a card the rule goes beside the paragraph, not round the whole answer.
        ["TD", "chat:1", "src-linked src-located"],
        ["P", "chat:1/p0", "src-linked src-located src-near"],
    ]
    assert scrolled[3] == ["H2", "close:1", "src-linked src-located src-active"]
    # The page says how much of it the original can show, and when none of it can.
    assert result["notes"] == [
        "可對照原文 5 段（2 段為相近段落）",
        "這裡沒有可對照原文的段落",
        "",
    ]
    assert "src-active" not in scrolled[1][2] and cleared == []
    assert result["said"] == [
        ["visible", "dive:0/q0"],
        ["visible", "close:1"],
        ["jump", "dive:0/q0"],
        # Sent a section the paper has no place for: the mark beside it is cleared.
        ["visible", "dive:0"],
    ]
