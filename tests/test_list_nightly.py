"""A list says what the nightly run recommended and what was analysed lately."""

from datetime import datetime, timedelta

import pytest
from test_queue_keys import _paper
from test_queue_keys import page as _page

from paper_daily import store
from paper_daily.desktop import main
from paper_daily.desktop.queue_view import PAPER_ROLE, SORT_IDS, nightly_note, ordered

page = _page

NOW = datetime(2026, 12, 5, 9, 0).astimezone()


def stamp(**ago):
    return (NOW - timedelta(**ago)).isoformat()


def made(i, **kw):
    paper = _paper(i)
    for key, value in kw.items():
        setattr(paper, key, value)
    return paper


def test_the_note_names_the_latest_recommendation_and_counts_fresh_analyses():
    papers = [
        made(1, recommended_at=stamp(days=2)),
        made(2, recommended_at=stamp(hours=9), title="Tonight <b>one</b>"),
        made(3, analysed_at=stamp(hours=3)),
        made(4, analysed_at=stamp(days=3)),
        made(5),
    ]
    text, links = nightly_note(papers, NOW)
    assert links == {"open": "p2"}
    assert "今日推薦" in text and "00:00 送達" in text and "（2 篇）" in text
    # A title is shown as text, never as markup.
    assert "Tonight &lt;b&gt;one&lt;/b&gt;" in text
    assert "最近 24 小時講解完成 1 篇" in text and "sort:analysed" in text

    # Served on an earlier day: it says which, instead of calling it today's.
    text, links = nightly_note(papers[:1], NOW)
    assert "最近一次推薦（12/3）" in text and links == {"open": "p1"}
    assert "講解完成" not in text
    # Nothing served and nothing fresh: nothing to say.
    assert nightly_note([made(5), made(4, analysed_at=stamp(days=3))], NOW) == ("", {})
    assert nightly_note([made(6, recommended_at="not a time")], NOW) == ("", {})


def test_a_recommendation_this_list_does_not_hold_is_named_and_opened_where_it_is():
    papers = [made(1, recommended_at=stamp(days=2)), made(2)]
    other = dict(id="x", title="Elsewhere", at=stamp(hours=9), listed=True)
    text, links = nightly_note(papers, NOW, other)
    assert links == {"open": "p1", "elsewhere": "x"}
    assert text.index("今日推薦（在另一份清單）") < text.index("最近一次推薦（12/3）")

    # Served, but in no list: said plainly, with nothing to click that cannot work.
    text, links = nightly_note(papers, NOW, {**other, "listed": False})
    assert "不在任何清單裡" in text and "Elsewhere" in text and links == {"open": "p1"}
    assert nightly_note([made(2)], NOW, {**other, "listed": False})[1] == {}

    # Held by this list, or older than what the list already shows: nothing extra.
    held = dict(id="p1", title="Paper 1", at=stamp(days=2), listed=True)
    assert "另一份清單" not in nightly_note(papers, NOW, held)[0]
    older = dict(id="x", title="Old", at=stamp(days=9), listed=True)
    assert nightly_note(papers, NOW, older)[1] == {"open": "p1"}


def test_the_two_sorts_put_the_dated_papers_first_newest_first():
    rows = list(enumerate([
        made(1),
        made(2, recommended_at=stamp(days=2), analysed_at=stamp(hours=1)),
        made(3, recommended_at=stamp(hours=9)),
        made(4, analysed_at=stamp(hours=5)),
    ], 1))  # fmt: skip
    assert [p.id for _i, p in ordered(rows, "recommended")] == ["p3", "p2", "p1", "p4"]
    assert [p.id for _i, p in ordered(rows, "analysed")] == ["p2", "p4", "p1", "p3"]
    # Added behind the existing sorts: a saved choice still means what it meant.
    assert SORT_IDS[-3:] == ["recommended", "analysed", "custom"]


def shown(widget):
    return [widget.model.index(r, 0).data(PAPER_ROLE).id for r in range(widget.model.rowCount())]


def test_the_page_shows_the_note_and_its_links_open_the_paper_or_reorder_the_list(page):
    widget, win = page
    assert widget.nightly.isHidden()
    now = datetime.now().astimezone()
    win.papers[1].recommended_at = (now - timedelta(minutes=1)).isoformat()
    win.papers[4].analysed_at = (now - timedelta(hours=2)).isoformat()
    opened = []
    win.open_paper = opened.append
    widget.refresh()
    assert not widget.nightly.isHidden() and "Paper 1" in widget.nightly.text()

    widget._nightly_link("open")
    assert opened == ["p1"]

    # A filter that would hide the promised papers is cleared with the click.
    widget.search.setText("no such paper")
    widget.f_unread.setChecked(True)
    widget._nightly_link("sort:analysed")
    assert SORT_IDS[widget.sort.currentIndex()] == "analysed"
    assert widget.search.text() == "" and not widget.f_unread.isChecked()
    assert shown(widget)[0] == "p4"
    tags = [
        text for _kind, text, _fg, _bg in widget.view.itemDelegate()._kinded_tags(win.papers[4])
    ]
    assert tags[0].endswith("講解完成")

    widget._nightly_link("sort:recommended")
    assert shown(widget)[0] == "p1"
    tags = [
        text for _kind, text, _fg, _bg in widget.view.itemDelegate()._kinded_tags(win.papers[1])
    ]
    assert tags[0] in ("今日推薦", f"{now.month}/{now.day} 推薦")


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "papers.db")
    store.init_db()


def test_the_dates_come_from_the_nightly_log_and_the_explanation_in_any_list(db):
    with store.connect() as conn:
        for pid in ("a", "b"):
            conn.execute(
                "INSERT INTO papers(id,title,title_key,venue,year,source) VALUES (?,?,?,?,?,?)",
                (pid, pid, pid, "ICLR", 2026, "test"),
            )
        conn.execute("INSERT INTO lists(id,name,created_at) VALUES ('L','L','now')")
        conn.execute(
            "INSERT INTO list_papers(list_id,paper_id,position,added_at) VALUES ('L','a',1,'now')"
        )
        conn.execute(
            "INSERT INTO list_papers(list_id,paper_id,position,added_at) VALUES ('L','b',2,'now')"
        )
        for when in ("2026-12-03T16:00:00+00:00", "2026-12-04T16:00:00+00:00"):
            conn.execute(
                "INSERT INTO reading_log(paper_id,delivered_at,brief_path,role) VALUES (?,?,?,?)",
                ("a", when, "x", "main"),
            )
        conn.execute(
            "INSERT INTO dives(paper_id,body,written_at) VALUES ('b','x',?)",
            ("2026-12-04T18:00:00+00:00",),
        )
    assert main.Data().last_recommended() == dict(
        id="a", title="a", at="2026-12-04T16:00:00+00:00", listed=True
    )
    a, b = main.Data().queue(list_id="L")
    assert (a.recommended_at, a.analysed_at) == ("2026-12-04T16:00:00+00:00", None)
    assert (b.recommended_at, b.analysed_at) == (None, "2026-12-04T18:00:00+00:00")
