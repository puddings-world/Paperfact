"""The queue screen.

A model/view list rather than a widget per row. The first version built a QWidget
with three child labels for every visible paper and rebuilt all of them on each
keystroke -- about 1200 widgets per character typed, which made search unusable and
forced a 400-row cap to stay even close to responsive.

Here the model holds plain data, the delegate paints a row on demand, and only the
rows actually on screen are ever drawn. Filtering is a model reset, so the whole
5000-paper queue can be listed with no cap.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from datetime import UTC, datetime
from difflib import SequenceMatcher
from functools import lru_cache
from html import escape as html_escape
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import (
    QAbstractListModel,
    QEvent,
    QMimeData,
    QModelIndex,
    QProcess,
    QProcessEnvironment,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QUrl,
)
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QFontMetrics,
    QKeySequence,
    QPainter,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListView,
    QMenu,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from paper_daily import runtime, venues
from paper_daily.desktop import ai_style, button_style, fonts, paper_links, ui_state
from paper_daily.desktop.focus_scope import scopes
from paper_daily.store import connect

ROW_HEIGHT = 74
# The pin toggle at the right end of every row.
PIN_W = 52
ROOT = runtime.bundle_root()
PAPER_ROLE = Qt.ItemDataRole.UserRole + 1
DOWNLOAD_ROLE = PAPER_ROLE + 1


def pdf_progress_slot(row, text_left, text_width, state):
    """A small title-line slot; terminal states use the normal PDF tag only."""
    if state is None or state.phase in ("done", "error", "cancelled"):
        return QRect()
    width = min(132, max(0, text_width // 2))
    return QRect(text_left + text_width - width, row.top() + 7, width, 18)

# The strip on the left where a click ticks the row instead of opening it. Opening is
# what a click on this list has always meant, so the two must not overlap.
MARK_W = 30
BOX = 15

# (label, key, reverse). The default key is None because the order it stands for is
# not a property of the rows: ranked reading order in the queue, and in a list the
# order someone chose.
#
# A missing citation count is unknown, not zero, but there is nowhere honest to put
# unknown in a sorted column, so it sorts as zero and the row shows no cites tag.
def _when(paper) -> tuple[int, int]:
    """(year, month). The month comes from the arXiv id ("2508.10215" is August
    2025) when it is the same year, so papers within one year are in order too."""
    return _year_month(paper.arxiv_id, paper.year)


@lru_cache(maxsize=65536)
def _year_month(arxiv_id, year) -> tuple[int, int]:
    m = re.match(r"(\d{2})(\d{2})\.", arxiv_id or "")
    month = int(m[2]) if m and 2000 + int(m[1]) == (year or 0) else 0
    return (year or 0, month)


TYPE_ORDER = ("method", "system", "benchmark", "application", "principle")


def _analysed(paper) -> int:
    return sum((paper.has_dive, paper.has_cites, paper.has_later))


NOTE_TAG = re.compile(r"#([^\s#]+)")
MOVING = ("waiting", "resolving", "downloading", "verifying")


def _plain(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.casefold())


def note_parts(paper) -> tuple[list[str], str]:
    """(#tags, the remaining words) of why a paper is on the list.

    An import from a bibliography keeps the citation line as the note -- the title
    again, give or take punctuation, authors and year -- which says nothing about
    why the paper is there, so it is not shown."""
    tags, words = _note_parts(paper.title or "", (paper.reason or "").strip())
    return list(tags), words


# Every row's paint asks for its note, and the fuzzy title comparison was a tenth of
# the list's repaint time while downloads animated it.
@lru_cache(maxsize=4096)
def _note_parts(title_text: str, note: str) -> tuple[tuple[str, ...], str]:
    title, said = _plain(title_text), _plain(note)
    if not note or (title and (title in said or said in title)):
        return (), ""
    lead = said[: len(title)]
    if len(title) >= 12 and SequenceMatcher(None, lead, title).ratio() >= 0.8:
        return (), ""
    return tuple(NOTE_TAG.findall(note)), " ".join(NOTE_TAG.sub(" ", note).split())


def opened_label(stamp: str | None, now: datetime | None = None) -> str | None:
    """How long ago a paper was opened, as the recent sort's own tag."""
    try:
        when = datetime.fromisoformat(stamp) if stamp else None
    except ValueError:
        return None
    if when is None or when.tzinfo is None:
        return None
    seconds = ((now or datetime.now(UTC)) - when).total_seconds()
    if seconds < 0:
        return None
    if seconds < 60:
        return "剛剛開過"
    if seconds < 3600:
        return f"{int(seconds // 60)} 分鐘前開過"
    if seconds < 86400:
        return f"{int(seconds // 3600)} 小時前開過"
    if seconds < 30 * 86400:
        return f"{int(seconds // 86400)} 天前開過"
    return f"{when.month}/{when.day} 開過"


def local_time(stamp: str | None) -> datetime | None:
    try:
        when = datetime.fromisoformat(stamp) if stamp else None
    except ValueError:
        return None
    return when.astimezone() if when is not None and when.tzinfo is not None else None


def day_label(stamp: str | None) -> str | None:
    when = local_time(stamp)
    return f"{when.month}/{when.day}" if when else None


def nightly_note(
    papers, now: datetime | None = None, latest: dict | None = None
) -> tuple[str, dict[str, str]]:
    """What the list page says about the nightly run and recent analyses.

    Returns the rich text and what each of its links stands for. The run opens the
    app on its paper, but a reader who has gone back to a list of thousands has no
    other way to find that paper, or the ones an analysis has just finished.
    `latest` is the workspace's last served paper (`id`, `title`, `at`, `listed`),
    named when this list does not hold it.
    """
    now = now or datetime.now().astimezone()
    parts, links = [], {}
    served = [p for p in papers if local_time(getattr(p, "recommended_at", None))]
    if served:
        last = max(served, key=lambda p: local_time(p.recommended_at))
        when = local_time(last.recommended_at)
        today = when.date() == now.date()
        day = "今日推薦" if today else f"最近一次推薦（{when.month}/{when.day}）"
        title = last.title if len(last.title) <= 70 else last.title[:69] + "…"
        links["open"] = last.id
        parts.append(
            f"{day}：<a href='open'>{html_escape(title)}</a>"
            f"（{when:%H:%M} 送達）· <a href='sort:recommended'>看每晚推薦的紀錄"
            f"（{len(served)} 篇）</a>"
        )
    elsewhere = latest if latest and local_time(latest["at"]) else None
    newer = elsewhere and (
        not served or local_time(elsewhere["at"]) > local_time(last.recommended_at)
    )
    if newer and all(p.id != elsewhere["id"] for p in papers):
        when = local_time(elsewhere["at"])
        title = elsewhere["title"]
        title = title if len(title) <= 70 else title[:69] + "…"
        day = "今日" if when.date() == now.date() else f"{when.month}/{when.day}"
        if elsewhere["listed"]:
            links["elsewhere"] = elsewhere["id"]
            parts.insert(0, (
                f"{day}推薦（在另一份清單）：<a href='elsewhere'>{html_escape(title)}</a>"
            ))
        else:
            # Said rather than hidden: the run served a paper nothing can open.
            parts.insert(0, (
                f"{day}推薦的是延伸閱讀《{html_escape(title)}》，"
                "它不在任何清單裡，目前無法從 app 開啟"
            ))
    fresh = [
        p for p in papers
        if (when := local_time(getattr(p, "analysed_at", None)))
        and 0 <= (now - when).total_seconds() < RECENT_ANALYSIS
    ]
    if fresh:
        parts.append(
            f"最近 24 小時講解完成 {len(fresh)} 篇 · "
            "<a href='sort:analysed'>依完成時間排列</a>"
        )
    return "　｜　".join(parts), links


RECENT_ANALYSIS = 24 * 3600


# Stored by id, not position, so adding a sort never changes what a saved choice means.
# In the menu's order, which is also how much each one matters: the chosen sort
# decides first, and papers it ties are ordered by the sorts in TIEBREAK, top
# down, and finally by the list's own order. 自訂順序 is that own order alone,
# and the only one a drag can change.
SORTS = [
    ("recent", "最近開啟", lambda p: p.opened_at or "", True),
    ("venue", "依發表處分組", lambda p: venues.group_key(p.venue, p.year), False),
    ("newest", "時間 新 → 舊", _when, True),
    ("oldest", "時間 舊 → 新", _when, False),
    ("citations", "引用數 多 → 少", lambda p: p.citations or 0, True),
    ("dependents", "被依賴數 多 → 少", lambda p: p.dependents, True),
    ("read", "最近標記已讀", lambda p: p.read_at or "", True),
    ("type", "依論文類型分組", lambda p: (
        TYPE_ORDER.index(p.paper_type) if p.paper_type in TYPE_ORDER else len(TYPE_ORDER)
    ), False),
    ("todo", "待分析的在前", lambda p: (_analysed(p), not p.has_pdf), False),
    ("title", "標題 A → Z", lambda p: p.title.lower(), False),
    ("recommended", "每晚推薦 新 → 舊", lambda p: getattr(p, "recommended_at", None) or "", True),
    ("analysed", "講解完成 新 → 舊", lambda p: getattr(p, "analysed_at", None) or "", True),
    ("custom", "自訂順序", None, False),
]
SORT_IDS = [sort[0] for sort in SORTS]
TIEBREAK = ("recent", "venue", "newest", "citations", "dependents", "read", "type", "todo")
DRAGGABLE = ("custom",)
# The list keys for the tick bar's buttons, shown in their tooltips.
TICK_KEYS = {"全選": "Ctrl+A", "清除勾選": "Ctrl+Shift+A", "置頂": "Shift+T",
             "取消置頂": "Shift+T", "標記已讀": "Shift+M", "標記未讀": "Shift+M",
             "從清單移除": "Delete"}


def ordered(rows: list, sort_id: str) -> list:
    """`rows` ((position, paper), in list order) by the chosen sort, its ties by
    TIEBREAK, the rest by the list's order. One time direction is used at once."""
    if sort_id == "custom":
        return list(rows)
    times = {"newest", "oldest"}
    chain = [sort_id] + [
        s for s in TIEBREAK if s != sort_id and not (s in times and sort_id in times)
    ]
    by_id = {sort[0]: sort for sort in SORTS}
    out = list(rows)
    # Stable sorts applied least important first leave the most important deciding.
    for sid in reversed(chain):
        _id, _label, key, reverse = by_id[sid]
        out.sort(key=lambda pair, key=key: key(pair[1]), reverse=reverse)
    return out
# The tag a sort orders by comes first on every row, so the column being sorted
# reads straight down the list; the others keep one fixed order behind it.
SORT_TAG = {
    "recommended": "recommended",
    "analysed": "analysed",
    "recent": "opened",
    "citations": "cites",
    "newest": "venue",
    "oldest": "venue",
    "venue": "venue",
    "type": "type",
    "todo": "analysis",
    "dependents": "depends",
    "read": "read",
}


class PaperListModel(QAbstractListModel):
    def __init__(self) -> None:
        super().__init__()
        self._rows: list[tuple[int, object]] = []
        self.reorder = None
        self.can_reorder = False
        # Pinned papers keep their own order, set by dragging within the pinned block.
        self.pin_reorder = None
        self.can_reorder_pins = False
        self._epoch = uuid4().hex
        self.downloads = {}

    def set_rows(self, rows: list[tuple[int, object]]) -> None:
        """Show `rows`, telling the view only what actually moved.

        A reset makes the view forget its selection and scroll position and lay
        every row out again, so it is kept for a genuinely different list. The
        same papers in the same order, one paper gone, one added or one moved are
        the changes a single key makes, and each is announced as exactly that.
        """
        # By id, not by object: a list read again from the database is new objects
        # for the same papers, and that is the commonest "nothing moved" there is.
        new, old, parent = [p.id for _i, p in rows], [p.id for _i, p in self._rows], QModelIndex()
        first = next(
            (i for i, (a, b) in enumerate(zip(new, old, strict=False)) if a != b),
            min(len(new), len(old)),
        )
        if len(new) == len(old):
            if first == len(new):
                self._rows = rows
            else:
                last = next(i for i in range(len(new) - 1, -1, -1) if new[i] != old[i])
                up = new[first] == old[last] and new[first + 1:last + 1] == old[first:last]
                down = new[last] == old[first] and new[first:last] == old[first + 1:last + 1]
                if not (up or down):
                    return self._reset(rows)
                source, target = (last, first) if up else (first, last + 1)
                self.beginMoveRows(parent, source, source, parent, target)
                self._rows = rows
                self.endMoveRows()
        elif len(new) == len(old) - 1 and new[first:] == old[first + 1:]:
            self.beginRemoveRows(parent, first, first)
            self._rows = rows
            self.endRemoveRows()
        elif len(new) == len(old) + 1 and new[first + 1:] == old[first:]:
            self.beginInsertRows(parent, first, first)
            self._rows = rows
            self.endInsertRows()
        else:
            return self._reset(rows)
        # Row order is part of a drag's identity (see mimeData).
        self._epoch = uuid4().hex
        if rows:
            self.dataChanged.emit(self.index(0), self.index(len(rows) - 1))
        return None

    def _reset(self, rows) -> None:
        self.beginResetModel()
        self._rows = rows
        self._epoch = uuid4().hex
        self.endResetModel()

    def _pinned_count(self):
        return sum(1 for _position, paper in self._rows if paper.pinned)

    def _draggable(self, row):
        return self.can_reorder or (self.can_reorder_pins and row < self._pinned_count())

    def flags(self, index):
        flags = super().flags(index)
        if not index.isValid():
            if self.can_reorder or self.can_reorder_pins:
                flags |= Qt.ItemFlag.ItemIsDropEnabled
        elif self._draggable(index.row()):
            flags |= Qt.ItemFlag.ItemIsDragEnabled
        return flags

    def supportedDropActions(self):
        return Qt.DropAction.MoveAction

    def mimeTypes(self):
        return ["application/x-paperfact-paper-order"]

    def mimeData(self, indexes):
        data = QMimeData()
        rows = sorted({index.row() for index in indexes if index.isValid()})
        if len(rows) == 1 and self._draggable(rows[0]):
            data.setData(self.mimeTypes()[0], json.dumps([self._epoch, rows[0]]).encode())
        return data

    def dropMimeData(self, data, action, row, column, parent):
        if (not (self.can_reorder or self.can_reorder_pins)
                or action != Qt.DropAction.MoveAction or parent.isValid()):
            return False
        try:
            epoch, source = json.loads(bytes(data.data(self.mimeTypes()[0])))
        except (ValueError, TypeError):
            return False
        if epoch != self._epoch or type(source) is not int:
            return False
        return self.moveRows(QModelIndex(), source, 1, QModelIndex(),
                             len(self._rows) if row < 0 else row)

    def moveRows(self, source_parent, source, count, destination_parent, destination):
        if (source_parent.isValid() or destination_parent.isValid() or count != 1
                or not 0 <= source < len(self._rows)
                or not 0 <= destination <= len(self._rows)
                or destination in (source, source + 1)):
            return False
        pinned = self._pinned_count()
        # A pinned paper moves among the pinned; it is never dropped into the rest.
        pins_only = not self.can_reorder and source < pinned
        if pins_only:
            if not self.can_reorder_pins or self.pin_reorder is None or destination > pinned:
                return False
        elif not self.can_reorder or self.reorder is None:
            return False
        rows = list(self._rows)
        moved = rows.pop(source)
        rows.insert(destination - (destination > source), moved)
        saved = (self.pin_reorder([paper.id for _p, paper in rows[:pinned]]) if pins_only
                 else self.reorder([paper.id for _position, paper in rows]))
        if not saved:
            return False
        self.beginMoveRows(source_parent, source, source, destination_parent, destination)
        self._rows = [(i, paper) for i, (_old, paper) in enumerate(rows, 1)]
        self._epoch = uuid4().hex
        self.endMoveRows()
        self.dataChanged.emit(self.index(0), self.index(len(rows) - 1))
        return True

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: B008 - Qt's signature
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        position, paper = self._rows[index.row()]
        if role == PAPER_ROLE:
            return paper
        if role == DOWNLOAD_ROLE:
            return self.downloads.get(paper.id)
        if role == Qt.ItemDataRole.ToolTipRole:
            lines = [self.downloads[paper.id].label] if paper.id in self.downloads else []
            if any(note_parts(paper)):
                lines.append("閱讀理由：" + (paper.reason or "").strip())
            return "\n".join(lines) or None
        if role == Qt.ItemDataRole.UserRole:
            return position
        if role == Qt.ItemDataRole.DisplayRole:
            return paper.title
        return None


class PaperDelegate(QStyledItemDelegate):
    """Paints one paper: its position, title, and a strip of tags and authors."""

    def __init__(self, palette: dict[str, str], parent=None) -> None:
        super().__init__(parent)
        self.page = parent
        self.pal = palette
        self.title_font = fonts.font(fonts.SERIF, 11)
        self.tag_font = fonts.font(fonts.SANS, 8)
        self.pos_font = fonts.font(fonts.MONO, 8)

    def sizeHint(self, option, index) -> QSize:
        return QSize(0, ROW_HEIGHT)

    def link_rect(self, rect, paper) -> QRect:
        """Where the row's venue tag sits; with a page to open, a click there opens it."""
        if paper is None or not paper_links.main_link(paper):
            return QRect()
        text_left = (rect.left() + MARK_W + 2
                     + QFontMetrics(self.pos_font).horizontalAdvance("9999.") + 6 + 8)
        text = self._kinded_tags(paper)[0][1]
        width = QFontMetrics(self.tag_font).horizontalAdvance(text) + 10
        return QRect(text_left, rect.top() + 29, width, 17)

    def _tags(self, paper) -> list[tuple[str, str, str]]:
        """(text, foreground, background) for each tag on this row."""
        return [tag[1:] for tag in self._kinded_tags(paper)]

    def _kinded_tags(self, paper) -> list[tuple[str, str, str, str]]:
        """(kind, text, foreground, background), in display order: 置頂, then the
        tag the list is sorted by, then the fixed order, then the reader's notes."""
        p = self.pal
        # A preprint is greyed: whether something passed review is part of what it is.
        ink = p["faint"] if venues.is_preprint(paper.venue) else p["ink"]
        sort = SORT_IDS[self.page.sort.currentIndex()] if self.page else None
        venue = venues.label(paper.venue, paper.year)
        if paper_links.main_link(paper):
            venue += " ↗"
        out = [("venue", venue, ink, p["sunk"])]
        if paper.award:
            out.append(("award", paper.award, p["award"], p["awardSoft"]))
        if paper.is_canon:
            out.append(("canon", "canon", p["accent"], p["accentSoft"]))
        if paper.paper_type:
            out.append(("type", paper.paper_type, p["muted"], p["sunk"]))
        if paper.citations:
            out.append(("cites", f"{paper.citations:,} cites", p["muted"], p["sunk"]))
        if paper.dependents:
            out.append(("depends", f"{paper.dependents} 篇依賴", p["accent"], p["accentSoft"]))
        served = local_time(getattr(paper, "recommended_at", None))
        if served:
            today = served.date() == datetime.now().astimezone().date()
            text = "今日推薦" if today else f"{served.month}/{served.day} 推薦"
            out.append(("recommended", text, p["accent"], p["accentSoft"]))
        written = day_label(getattr(paper, "analysed_at", None)) if sort == "analysed" else None
        if written:
            out.append(("analysed", f"{written} 講解完成", p["done"], p["doneSoft"]))
        parts = (("講解", paper.has_dive), ("承先", paper.has_cites), ("啟後", paper.has_later))
        if all(ok for _n, ok in parts):
            out.append(("analysis", "已分析", p["done"], p["doneSoft"]))
        elif not any(ok for _n, ok in parts):
            out.append(("analysis", "未分析", p["muted"], p["sunk"]))
        else:
            missing = "·".join(n for n, ok in parts if not ok)
            out.append(("analysis", f"缺 {missing}", p["accent"], p["accentSoft"]))
        if not paper.has_pdf:
            # "找不到" once every source was tried: right-click to supply it by hand.
            text = "缺 PDF(找不到,右鍵補)" if paper.pdf_failed else "缺 PDF"
            out.append(("pdf", text, p["warn"], p["warnSoft"]))
        else:
            out.append(("pdf", "有 PDF", p["done"], p["doneSoft"]))
        opened = opened_label(getattr(paper, "opened_at", None)) if sort == "recent" else None
        if opened:
            out.append(("opened", opened, p["accent"], p["accentSoft"]))
        if paper.read:
            out.append(("read", "已讀", p["done"], p["doneSoft"]))
        elif paper.state == "delivered" and not opened:
            # In a list nothing is delivered: it only means the paper was opened,
            # which is not having read it.
            in_list = bool(self.page) and bool(self.page.win.active_list)
            out.append(("read", "開過" if in_list else "已送出", p["faint"], p["sunk"]))
        lead = SORT_TAG.get(sort)
        out.sort(key=lambda tag: tag[0] != lead)
        if paper.pinned:
            out.insert(0, ("pin", "置頂", "#ffffff", p["accent"]))
        # The reader's own words go last and are marked as such; the full note is
        # the row's tooltip.
        tags, words = note_parts(paper)
        out += [("tag", f"#{tag}", p["ai"], p["aiSoft"]) for tag in tags]
        if words:
            shown = words if len(words) <= 30 else words[:29] + "…"
            out.append(("note", f"理由：{shown}", p["muted"], p["surface"]))
        return out

    def paint(self, painter: QPainter, option, index) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paper = index.data(PAPER_ROLE)
        position = index.data(Qt.ItemDataRole.UserRole)
        pal = self.pal
        r = option.rect

        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(r, QColor(pal["accentSoft"]))
        elif option.state & QStyle.StateFlag.State_MouseOver:
            painter.fillRect(r, QColor(pal["surface"]))
        painter.setPen(QColor(pal["border"]))
        painter.drawLine(r.left() + 8, r.bottom(), r.right() - 8, r.bottom())

        marked = bool(self.page) and paper.id in self.page.win.marked_ids()
        box = QRect(r.left() + 10, r.top() + (ROW_HEIGHT - BOX) // 2, BOX, BOX)
        if marked:
            painter.fillRect(box, QColor(pal["accent"]))
            painter.setPen(QColor("#ffffff"))
            painter.drawLine(box.left() + 3, box.center().y(),
                             box.center().x() - 1, box.bottom() - 4)
            painter.drawLine(box.center().x() - 1, box.bottom() - 4,
                             box.right() - 3, box.top() + 4)
        else:
            painter.setPen(QColor(pal["firm"]))
            painter.drawRect(box)

        left = r.left() + MARK_W + 2
        painter.setFont(self.pos_font)
        painter.setPen(QColor(pal["faint"]))
        pos_text = f"{position}."
        pos_w = QFontMetrics(self.pos_font).horizontalAdvance("9999.") + 6
        painter.drawText(
            QRect(left, r.top() + 8, pos_w, 18),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            pos_text,
        )

        text_left = left + pos_w + 8
        text_width = r.right() - text_left - 12 - PIN_W
        state = index.data(DOWNLOAD_ROLE)
        slot = pdf_progress_slot(r, text_left, text_width, state)
        title_width = max(0, text_width - slot.width() - 10) if not slot.isEmpty() else text_width

        painter.setFont(self.title_font)
        painter.setPen(QColor(pal["muted"] if paper.read else pal["ink"]))
        title = QFontMetrics(self.title_font).elidedText(
            paper.title, Qt.TextElideMode.ElideRight, title_width
        )
        painter.drawText(
            QRect(text_left, r.top() + 6, title_width, 20),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            title,
        )

        painter.setFont(self.tag_font)
        metrics = QFontMetrics(self.tag_font)
        x = text_left
        y = r.top() + 29
        for _kind, text, fg, bg in self._kinded_tags(paper):
            w = metrics.horizontalAdvance(text) + 10
            if x + w > r.right() - 12 - PIN_W:
                break
            painter.fillRect(QRect(x, y, w, 17), QColor(bg))
            painter.setPen(QColor(fg))
            painter.drawText(
                QRect(x, y, w, 17), Qt.AlignmentFlag.AlignCenter, text
            )
            x += w + 4

        if paper.authors:
            who = " · ".join(paper.authors[:8])
            if len(paper.authors) > 8:
                who += f" · 等 {len(paper.authors)} 人"
            painter.setPen(QColor(pal["muted"]))
            painter.drawText(
                QRect(text_left, y + 22, text_width, 17),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                metrics.elidedText(who, Qt.TextElideMode.ElideRight, text_width),
            )

        pin = QRect(r.right() - PIN_W + 6, r.top() + (ROW_HEIGHT - 22) // 2, PIN_W - 14, 22)
        # Drawn as a button, not a tag: an accent outline that fills under the pointer.
        # The faint grey box it replaced read as a disabled label.
        hovered = getattr(self.page, "_pin_hover_row", None) == index.row()
        accent = QColor(pal["accent"])
        painter.setPen(accent)
        if paper.pinned:
            painter.setBrush(accent.darker(115) if hovered else accent)
        else:
            painter.setBrush(QColor(pal["accentSoft"]) if hovered else Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(pin).adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QColor("#ffffff") if paper.pinned else accent)
        painter.drawText(pin, Qt.AlignmentFlag.AlignCenter, "置頂")
        if not slot.isEmpty():
            painter.setFont(self.tag_font)
            painter.setPen(QColor(pal["muted"]))
            label = (f"{state.percent}%" if state.percent is not None else
                     {"queued": "排隊", "waiting": "等待", "resolving": "尋找",
                      "verifying": "檢查"}.get(state.phase, "下載中"))
            painter.drawText(
                QRect(slot.right() - 38, slot.top(), 39, slot.height()),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, label,
            )
            track = QRect(slot.left(), slot.top() + 6, max(8, slot.width() - 44), 6)
            painter.fillRect(track, QColor(pal["border"]))
            if state.percent is not None:
                width = int(track.width() * state.percent / 100)
                painter.fillRect(QRect(track.left(), track.top(), width, track.height()),
                                 QColor(pal["accent"]))
            elif state.phase not in ("error", "cancelled", "queued"):
                width = max(8, track.width() // 5)
                offset = int((time.monotonic() % 1.5) / 1.5 * (track.width() - width))
                painter.fillRect(QRect(track.left() + offset, track.top(), width, track.height()),
                                 QColor(pal["accent"]))
        painter.restore()


class QueuePage(QWidget):
    def __init__(self, window) -> None:
        super().__init__()
        self.win = window
        pal = window.pal

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 16, 20, 12)
        outer.setSpacing(10)

        self.heading = QLabel("Reading queue")
        self.heading.setFont(fonts.font(fonts.SERIF, 17, QFont.Weight.DemiBold))
        self.heading.setStyleSheet(f"color:{pal['ink']};")
        header = QHBoxLayout()
        header.addWidget(self.heading, 1)
        self.import_bundle_button = QPushButton("匯入研究資料包…")
        self.import_bundle_button.setToolTip("開啟資料包並預覽；沿用包內清單名稱與內容。")
        self.import_bundle_button.clicked.connect(lambda: self.win._import_bundle())
        header.addWidget(self.import_bundle_button)
        self.import_link_button = QPushButton("網址匯入…")
        self.import_link_button.clicked.connect(lambda: self.win._import_bundle_link())
        header.addWidget(self.import_link_button)
        self.export_bundle_button = QPushButton("匯出此清單…")
        self.export_bundle_button.setEnabled(False)
        self.export_bundle_button.clicked.connect(lambda: self.win._export_bundle())
        header.addWidget(self.export_bundle_button)
        outer.addLayout(header)

        self.blurb = QLabel()
        self.blurb.setWordWrap(True)
        self.blurb.setStyleSheet(f"color:{pal['muted']};font-size:12px;")
        outer.addWidget(self.blurb)

        self.nightly = QLabel()
        self.nightly.setTextFormat(Qt.TextFormat.RichText)
        self.nightly.setStyleSheet(
            f"color:{pal['ink']};font-size:12px;background:{pal['accentSoft']};"
            "border-radius:6px;padding:5px 9px;"
        )
        self.nightly.linkActivated.connect(self._nightly_link)
        self.nightly.hide()
        self._nightly_links: dict[str, str] = {}
        outer.addWidget(self.nightly)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜尋標題、作者或發表處(如 MICCAI、預印本)…")
        self.search.setClearButtonEnabled(True)
        controls.addWidget(self.search, 1)

        self.f_unread = QCheckBox("只看未讀")
        self.f_history = QCheckBox("讀過的")
        self.f_award = QCheckBox("oral / spotlight")
        self.f_principle = QCheckBox("原理型")
        self.f_pdf = QCheckBox("已有原文")
        self.f_roots = QCheckBox("地基")
        self.f_roots.setToolTip("語料庫裡最多論文依賴的那些,依被依賴數排序")
        self.f_todo = QCheckBox("未分析完")
        self.f_nopdf = QCheckBox("缺 PDF")
        for box in (self.f_unread, self.f_history, self.f_todo, self.f_nopdf, self.f_award,
                    self.f_principle, self.f_pdf, self.f_roots):
            box.stateChanged.connect(self.refresh)
            box.setStyleSheet(f"color:{pal['muted']};font-size:12px;")
            controls.addWidget(box)

        self.sort = QComboBox()
        self.sort.setToolTip("重新排序目前顯示的論文。左邊的編號仍然是它原本的位置。")
        for _id, label, _key, _reverse in SORTS:
            self.sort.addItem(label)
        self.sort.currentIndexChanged.connect(self._sort_changed)
        controls.addWidget(self.sort)

        outer.addLayout(controls)

        # Ticking the box at the left of a row selects it; this bar acts on all the
        # ticked rows at once. One kind of selection for every batch action -- the
        # tick used to mean only "take to the phone page", which nothing said.
        ticks = QHBoxLayout()
        ticks.setSpacing(6)
        self.sel_label = QLabel("")
        self.sel_label.setStyleSheet(f"color:{pal['muted']};font-size:12px;")
        ticks.addWidget(self.sel_label)
        button_css = (
            f"{button_style.pressable(pal, pad=(3, 10))}QPushButton{{font-size:12px;}}"
        )
        self._batch_buttons: list[QPushButton] = []
        for text, action, needs_ticks in (
            ("全選", self._tick_all, False),
            ("清除勾選", self._untick_all, True),
            ("置頂", lambda: self._batch("pin"), True),
            ("取消置頂", lambda: self._batch("unpin"), True),
            ("標記已讀", lambda: self._batch("read"), True),
            ("標記未讀", lambda: self._batch("unread"), True),
            ("分析", lambda: self._batch("analyze"), True),
            ("從清單移除", lambda: self._batch("remove"), True),
        ):
            button = QPushButton(text)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(button_css)
            button.clicked.connect(action)
            button.setProperty("needs_ticks", needs_ticks)
            if key := TICK_KEYS.get(text):
                button.setToolTip(f"快捷鍵：{key}（在論文列表上）")
            if text == "分析":
                ai_style.mark(button, pal)
            ticks.addWidget(button)
            self._batch_buttons.append(button)
        self.remove_btn = self._batch_buttons[-1]
        ticks.addStretch(1)
        self.pocket_btn = QPushButton("帶出門")
        self.pocket_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pocket_btn.setToolTip(
            "把勾選的論文(所有清單合計)整理成一個手機看得到的頁面。"
        )
        self.pocket_btn.setStyleSheet(button_css)
        self.pocket_btn.clicked.connect(self.win.show_pocket)
        ticks.addWidget(self.pocket_btn)
        outer.addLayout(ticks)

        bar = QHBoxLayout()
        bar.setSpacing(10)
        self.analysis = QLabel("")
        self.analysis.setStyleSheet(f"color:{pal['muted']};font-size:12px;")
        bar.addWidget(self.analysis, 1)
        self.analyze_btn = QPushButton("")
        self.analyze_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.analyze_btn.setToolTip(
            "替清單裡還沒分析完的論文補齊:下載原文、整篇講解、承先(引用分析)、"
            "啟後(後續研究)與研究脈絡。三篇同時進行,可以隨時停止,已完成的部分會保留。"
        )
        ai_style.mark(self.analyze_btn, pal, primary=True)
        self.analyze_btn.clicked.connect(self._toggle_analyze)
        self.survey_btn = QPushButton("清單綜覽")
        self.survey_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.survey_btn.setToolTip(
            "把整份清單當成一個研究領域來讀:研究脈絡、研究路線與代表作、資料集、"
            "目前的進展、面對的挑戰、可以做的題目。"
        )
        ai_style.mark(self.survey_btn, pal)
        self.survey_btn.clicked.connect(self._show_survey)
        bar.addWidget(self.survey_btn)
        bar.addWidget(self.analyze_btn)
        outer.addLayout(bar)
        self.downloads = None
        self.download_bar = QWidget()
        pdf_row = QHBoxLayout(self.download_bar)
        pdf_row.setContentsMargins(0, 0, 0, 0)
        self.auto_pdf = QCheckBox("開啟清單時自動下載 PDF")
        self.auto_pdf.setToolTip("最多 3 篇並行，只下載可取得的公開原文，不啟動 AI 分析。")
        self.auto_pdf.toggled.connect(self._auto_pdf_changed)
        pdf_row.addWidget(self.auto_pdf)
        self.pdf_status = QLabel()
        pdf_row.addWidget(self.pdf_status, 1)
        self.retry_pdf = QPushButton("重試／繼續下載")
        self.retry_pdf.clicked.connect(lambda: self.enqueue_pdfs(retry=True))
        pdf_row.addWidget(self.retry_pdf)
        self.pause_pdf = QPushButton("暫停本清單下載")
        self.pause_pdf.clicked.connect(self._pause_pdfs)
        pdf_row.addWidget(self.pause_pdf)
        outer.addWidget(self.download_bar)
        self.download_bar.hide()
        self._pdf_poll = QTimer(self)
        self._pdf_poll.setInterval(250)
        self._pdf_poll.timeout.connect(self._tick_pdfs)
        self._job: QProcess | None = None
        self._then = None
        self._job_line = ""
        self._reload_soon = QTimer(self)
        self._reload_soon.setSingleShot(True)
        self._reload_soon.setInterval(4000)
        self._reload_soon.timeout.connect(self.win.reload)

        self.model = PaperListModel()
        self.model.reorder = self._save_paper_order
        self.model.pin_reorder = self._save_pin_order
        self.view = QListView()
        self.view.setDragDropMode(QListView.DragDropMode.InternalMove)
        self.view.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.view.setDragDropOverwriteMode(False)
        self.view.setDropIndicatorShown(True)
        self.view.setModel(self.model)
        self.view.setItemDelegate(PaperDelegate(pal, self))
        self.view.setUniformItemSizes(True)
        self.view.setMouseTracking(True)
        self.view.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.view.verticalScrollBar().setSingleStep(ROW_HEIGHT // 3)
        self.view.setStyleSheet(
            f"QListView{{background:{pal['ground']};border:1px solid {pal['border']};}}"
        )
        self.view.clicked.connect(self._open)
        self.view.activated.connect(self._open)
        self.view.viewport().installEventFilter(self)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._menu)
        outer.addWidget(self.view, 1)
        # The row keys act on the highlighted row, and only while the list has the
        # keys: in the search box the same letters are typing.
        # Enter opens on every platform: a macOS list view takes Return as "edit" and
        # never emits activated for it.
        # A plain key acts on the highlighted row; with Shift, on every ticked row.
        for key, act in (
            ("A", self._tick_current),
            ("Ctrl+A", self._tick_all),
            ("Ctrl+Shift+A", self._untick_all),
            ("T", self._pin_current),
            ("Shift+T", lambda: self._toggle_ticked("pin")),
            ("M", self._read_current),
            ("Shift+M", lambda: self._toggle_ticked("read")),
            ("Delete", lambda: self._batch("remove")),
            ("Return", self._open_current),
            ("Enter", self._open_current),
        ):
            shortcut = QShortcut(QKeySequence(key), self.view)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(act)
        self.search.installEventFilter(self)
        scopes(pal["accent"]).add(
            self.view,
            "論文列表",
            "↑↓ 選擇 · Enter／→ 開啟 · ← 回到清單總覽 · A 勾選 · Ctrl+A 全選 · T 置頂 · M 已讀 · "
            "Shift+T／M 套用到勾選的",
        )

        self.count = QLabel("")
        self.count.setStyleSheet(f"color:{pal['faint']};font-size:11px;")
        outer.addWidget(self.count)

        # Typing is still cheaper than a model reset per character, so coalesce the
        # keystrokes rather than filtering 5000 rows on each one.
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(120)
        self._debounce.timeout.connect(self.refresh)
        self.search.textChanged.connect(lambda _: self._debounce.start())

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self.focus_list)

    def focus_list(self) -> None:
        """Arriving on the list puts the keys on it, at the paper just read, so
        ↑↓ and Enter work without a click first."""
        focus = QApplication.focusWidget()
        if not self.isVisible() or (focus is not None and self.isAncestorOf(focus)):
            return
        if not self.view.currentIndex().isValid():
            self._select(self.win._last_paper)
        self.view.setFocus(Qt.FocusReason.OtherFocusReason)

    def _select(self, paper_id: str | None) -> None:
        rows = [p.id for _i, p in self.model._rows]
        if not rows:
            return
        row = rows.index(paper_id) if paper_id in rows else 0
        index = self.model.index(row)
        self.view.setCurrentIndex(index)
        self.view.scrollTo(index)

    def _current_paper(self):
        index = self.view.currentIndex()
        return index.data(PAPER_ROLE) if index.isValid() else None

    def _tick_current(self) -> None:
        paper = self._current_paper()
        if paper is not None:
            self.win.toggle_marked(paper.id)

    def _pin_current(self) -> None:
        paper = self._current_paper()
        if paper is not None:
            self.win.set_pinned([paper.id], not paper.pinned)

    def _read_current(self) -> None:
        paper = self._current_paper()
        if paper is not None:
            self.win.set_read_many([paper.id], not paper.read)

    def _toggle_ticked(self, what: str) -> None:
        """Shift with T or M: all ticked rows on, or off when every one already is."""
        ids = set(self.ticked())
        papers = [p for _i, p in self.model._rows if p.id in ids]
        if not papers:
            return
        done = all(p.pinned if what == "pin" else p.read for p in papers)
        self._batch({"pin": ("unpin", "pin"), "read": ("unread", "read")}[what][not done])

    def eventFilter(self, obj, event) -> bool:
        """A press in the tick strip marks the row; everywhere else opens it.

        The view never sees a press, release or double click in the tick strip or
        the pin: it still remembers the last row it opened, so a release there would
        emit `clicked` for that row, and a fast second tick also arrives as a double
        click that it turns into a press of its own. That second tick comes as an
        ordinary press too, so only presses toggle.
        """
        mouse = (
            obj is self.view.viewport()
            and event.type()
            in (
                QEvent.Type.MouseButtonPress,
                QEvent.Type.MouseButtonRelease,
                QEvent.Type.MouseButtonDblClick,
            )
            and event.button() == Qt.MouseButton.LeftButton
        )
        if obj is self.view.viewport() and event.type() in (
                QEvent.Type.MouseMove, QEvent.Type.Leave):
            self._hover_pin(event)
        in_strip = mouse and event.position().x() < MARK_W
        in_pin = mouse and event.position().x() > self.view.viewport().width() - PIN_W
        link = self._link_at(event.position().toPoint()) if mouse else None
        if link is not None:
            if event.type() == QEvent.Type.MouseButtonPress:
                QDesktopServices.openUrl(QUrl(link[1]))
            return True
        if (in_strip or in_pin) and event.type() != QEvent.Type.MouseButtonPress:
            return True
        if (
            obj is self.search
            and event.type() == QEvent.Type.KeyPress
            and event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Return, Qt.Key.Key_Enter)
            and self.model.rowCount()
        ):
            # From the search box straight into the results.
            if not self.view.currentIndex().isValid():
                self._select(None)
            self.view.setFocus(Qt.FocusReason.TabFocusReason)
            return True
        if in_strip or in_pin:
            index = self.view.indexAt(event.position().toPoint())
            paper = index.data(PAPER_ROLE) if index.isValid() else None
            if paper is not None:
                if in_pin:
                    self.win.set_pinned([paper.id], not paper.pinned)
                else:
                    self.win.toggle_marked(paper.id)
                return True
        return super().eventFilter(obj, event)

    def _link_at(self, point):
        index = self.view.indexAt(point)
        paper = index.data(PAPER_ROLE) if index.isValid() else None
        delegate = self.view.itemDelegate()
        if paper is None or not delegate.link_rect(self.view.visualRect(index),
                                                   paper).contains(point):
            return None
        return paper_links.main_link(paper)

    def _hover_pin(self, event) -> None:
        """The pin button and the venue link answer the pointer like buttons do."""
        hover, tip = None, ""
        if event.type() == QEvent.Type.MouseMove:
            point = event.position().toPoint()
            index = self.view.indexAt(point)
            link = self._link_at(point)
            if link is not None:
                hover, tip = ("link", index.row()), f"開啟{link[0]}：{link[1]}"
            elif index.isValid() and point.x() > self.view.viewport().width() - PIN_W:
                paper = index.data(PAPER_ROLE)
                hover = ("pin", index.row())
                tip = ("取消置頂（T）" if paper is not None and paper.pinned
                       else "置頂到最上面（T）")
        if hover == getattr(self, "_hover", None):
            return
        self._hover = hover
        self._pin_hover_row = hover[1] if hover and hover[0] == "pin" else None
        viewport = self.view.viewport()
        if hover is None:
            viewport.unsetCursor()
        else:
            viewport.setCursor(Qt.CursorShape.PointingHandCursor)
        viewport.setToolTip(tip)
        viewport.update()

    def ticked(self) -> list[str]:
        """The ticked papers among those on screen, in the order shown."""
        marked = set(self.win.marked_ids())
        return [p.id for _i, p in self.model._rows if p.id in marked]

    def update_pocket_btn(self) -> None:
        n = len(self.ticked())
        self.sel_label.setText(
            f"已勾選 {n} 篇:"
            if n
            else "勾選左邊方框(或按 A)可一次處理多篇,或「帶出門」"
        )
        # Hidden rather than greyed out: eight dead buttons on every visit read as
        # clutter, and they appear the moment a box is ticked.
        for button in self._batch_buttons:
            needed = bool(n) or not button.property("needs_ticks")
            button.setEnabled(needed)
            button.setVisible(needed)
        self.remove_btn.setText("從清單移除" if self.win.active_list else "從佇列移除")
        total = len(self.win.marked_ids())
        self.pocket_btn.setText(f"帶出門 ({total})" if total else "帶出門")

    def _tick_all(self) -> None:
        shown = [p.id for _i, p in self.model._rows]
        self.win.set_marked([*self.win.marked_ids(), *(i for i in shown
                                                       if i not in self.win.marked_ids())])

    def _untick_all(self) -> None:
        shown = set(p.id for _i, p in self.model._rows)
        self.win.set_marked([i for i in self.win.marked_ids() if i not in shown])

    def _batch(self, action: str) -> None:
        ids = self.ticked()
        if not ids:
            return
        if action in ("pin", "unpin"):
            self.win.set_pinned(ids, action == "pin")
        elif action in ("read", "unread"):
            self.win.set_read_many(ids, action == "read")
        elif action == "analyze":
            self._start(["analyze", *ids, "--retry", "--jobs", self._parallel()])
        elif action == "remove" and self.win.remove_papers(ids):
            self._untick_all()

    def _matches(self, paper) -> bool:
        return QueuePage._matcher(self)(paper)

    def _matcher(self):
        """The filters as they stand now, read from the controls once for a whole list."""
        history, unread = self.f_history.isChecked(), self.f_unread.isChecked()
        award, principle = self.f_award.isChecked(), self.f_principle.isChecked()
        pdf, roots = self.f_pdf.isChecked(), self.f_roots.isChecked()
        todo, nopdf = self.f_todo.isChecked(), self.f_nopdf.isChecked()
        q = self.search.text().strip().lower()

        def matches(paper) -> bool:
            if history and not paper.read:
                return False
            if unread and paper.read:
                return False
            if award and not paper.award:
                return False
            if principle and paper.paper_type != "principle":
                return False
            if pdf and not paper.has_pdf:
                return False
            if roots and paper.dependents < 3:
                return False
            if todo and _analysed(paper) == 3:
                return False
            if nopdf and paper.has_pdf:
                return False
            if not q:
                return True
            # The venue as shown, so "miccai" or "預印本" filters the way the row reads.
            where = venues.label(paper.venue, paper.year).lower()
            # The note too, so typing a #tag lists the papers given it.
            return (
                q in paper.title.lower()
                or q in " ".join(paper.authors).lower()
                or q in where
                or q in (paper.reason or "").lower()
            )

        return matches

    def refresh(self, *, same_papers: bool = False) -> None:
        """Show the window's papers. `same_papers`: only their read or pinned state
        changed, so what was counted and read from disk for them still holds."""
        self.export_bundle_button.setEnabled(bool(self.win.active_list))
        name = self.win.list_picker.currentText().rsplit(" (", 1)[0]
        self.export_bundle_button.setToolTip(
            f"匯出「{name}」整份清單的研究資料包：已下載 PDF、分析、筆記及簡報等已儲存內容。"
            "不受搜尋、篩選或勾選論文影響。"
            if self.win.active_list else "請先開啟清單。"
        )
        # A list is in the order someone chose; the queue is in ranked order. Saying
        # the wrong one is worse than saying nothing.
        if self.win.active_list:
            # rsplit: only the trailing "(read/total)" is ours to drop -- the name
            # itself may contain brackets.
            self.heading.setText(self.win.list_picker.currentText().rsplit(" (", 1)[0])
            self.blurb.setText(
                "拖曳論文可調整自訂順序並自動儲存；點擊或 Enter 開讀。"
                "「下一篇」依自訂順序取下一篇未讀論文。"
            )
        else:
            self.heading.setText("Reading queue")
            self.blurb.setText(
                "最新年份優先,同一年之內按影響力排序。點任一篇直接開讀,"
                "或按「下一篇」取下一篇未讀的。"
            )

        self._show_nightly()

        # oral/spotlight, principle type and 地基 come from the conference crawl;
        # in an imported list they filter almost everything away.
        for box in (self.f_award, self.f_principle, self.f_roots):
            box.setVisible(not self.win.active_list)
            if self.win.active_list and box.isChecked():
                box.blockSignals(True)
                box.setChecked(False)
                box.blockSignals(False)
        if not same_papers:
            self._say_analysis()
        scroll = self.view.verticalScrollBar().value()
        QTimer.singleShot(0, self.view, lambda: self.view.verticalScrollBar().setValue(scroll))
        matches = self._matcher()
        rows = [(i, p) for i, p in enumerate(self.win.papers, 1) if matches(p)]
        sort_id, label, key, _reverse = SORTS[self.sort.currentIndex()]
        # Every sort but 自訂順序 breaks ties on when papers were opened.
        if not same_papers:
            self._load_opened()
        if key is not None:
            # The blurb above just claimed the default order. Say what is actually on
            # screen instead.
            self.blurb.setText(
                f"目前依「{label}」排序,左邊的編號仍是它在"
                f"{'清單' if self.win.active_list else '佇列'}裡的原本位置。"
                "「下一篇」按鈕走的還是原本的順序。"
            )
            # The position shown on each row stays the paper's place in the queue or
            # the list: sorting by citations is a way to look at the same reading
            # order, not a way to renumber it.
            rows = ordered(rows, sort_id)
            rows = self._pinned_first(rows, self._pin_order(rows))
            self._show_rows(rows)
            return

        # Ranking is recomputed every night as citation data arrives, so a paper read
        # yesterday can be anywhere by morning. In history mode order by when it was
        # read instead, which is the only order that makes it findable again.
        if self.f_history.isChecked():
            rows.sort(key=lambda pair: pair[1].read_at or "", reverse=True)
        elif self.f_roots.isChecked():
            # Reading order here is what the field depends on, not what is newest.
            rows.sort(key=lambda pair: -pair[1].dependents)

        rows = self._pinned_first(rows, self._pin_order(rows))
        self._show_rows(rows)

    def _pin_order(self, rows):
        # Only a list with something pinned has an order worth a database read.
        if not any(paper.pinned for _i, paper in rows):
            return []
        try:
            with connect() as conn:
                order = ui_state.read(conn, self._pin_order_key()) or []
        except sqlite3.Error:
            # View state, like the opened marks: unreadable means the chosen order.
            return []
        return [pid for pid in order if isinstance(pid, str)]

    def _show_rows(self, rows: list) -> None:
        # A reset drops the highlighted row; pinning moves it to the top, and the
        # highlight should follow it there rather than fall back to row one.
        current = self._current_paper()
        self.model.can_reorder = bool(self.win.active_list) and (
            SORT_IDS[self.sort.currentIndex()] in DRAGGABLE and not self.search.text().strip()
            and not any(box.isChecked() for box in (
                self.f_unread, self.f_history, self.f_todo, self.f_nopdf,
                self.f_award, self.f_principle, self.f_pdf, self.f_roots,
            )) and not any(p.pinned for _i, p in rows)
        )
        self.model.can_reorder_pins = (
            not self.model.can_reorder and not self.search.text().strip()
            and sum(1 for _i, p in rows if p.pinned) >= 2
        )
        if self.win.active_list and not self.model.can_reorder:
            self.blurb.setText(self.blurb.text() + (
                " 置頂的論文可以拖曳排列；其餘要拖曳排序，請選「自訂順序」、清除搜尋與篩選，"
                "並取消置頂。" if self.model.can_reorder_pins else
                " 要拖曳排序，請選「自訂順序」、清除搜尋與篩選，並取消置頂。"))
        before = self.view.currentIndex().row()
        self.model.set_rows(rows)
        # Rows that only changed in place keep their highlight; choosing it again
        # would scroll a long list for nothing.
        now = self._current_paper()
        if current is None or now is None or now.id != current.id:
            self._select(
                current.id if current is not None else getattr(self.win, "_last_paper", None))
        elif self.view.currentIndex().row() != before:
            self.view.scrollTo(self.view.currentIndex())
        self._say_count(rows)

    def _pin_order_key(self):
        return f"ui.pin_order.{self.win.active_list or 'queue'}"

    def _save_pin_order(self, paper_ids):
        """Kept as this device's view state: the order of a few pinned papers is how
        one person reads them, and it never rewrites the list or its pins."""
        try:
            with connect() as conn:
                before = ui_state.read(conn, self._pin_order_key()) or []
        except sqlite3.Error:
            before = []
        rest = [pid for pid in before if isinstance(pid, str) and pid not in paper_ids]
        ui_state.save(self._pin_order_key(), list(paper_ids) + rest)
        self.blurb.setText("置頂順序已儲存。")
        return True

    def _save_paper_order(self, paper_ids):
        from paper_daily import lists

        try:
            lists.reorder_papers(self.win.active_list, paper_ids)
        except (ValueError, OSError, sqlite3.Error) as exc:
            self.blurb.setText(f"順序未儲存：{exc}")
            return False
        papers = {paper.id: paper for paper in self.win.papers}
        self.win.papers = [papers[pid] for pid in paper_ids]
        self.blurb.setText("自訂順序已儲存；「下一篇」會依這個順序閱讀。")
        return True

    def _load_opened(self) -> None:
        try:
            with connect() as conn:
                opened = ui_state.prefixed(conn, "ui.paper.opened:")
        except sqlite3.Error:
            return
        for paper in self.win.papers:
            stamp = opened.get(paper.id)
            paper.opened_at = stamp if isinstance(stamp, str) else paper.opened_at

    def _open_current(self):
        index = self.view.currentIndex()
        if index.isValid():
            self._open(index)

    # ---- analysis -----------------------------------------------------------
    def _say_analysis(self) -> None:
        papers = self.win.papers
        full = sum(1 for p in papers if _analysed(p) == 3)
        none = sum(1 for p in papers if _analysed(p) == 0)
        no_pdf = sum(1 for p in papers if not p.has_pdf)
        text = (
            f"分析:完整 {full} · 部分 {len(papers) - full - none} · 未分析 {none}"
            f" · 缺 PDF {no_pdf}"
        )
        if self._job is not None:
            text += f"  —  {self._job_line}"
        self.analysis.setText(text)
        self.analyze_btn.setVisible(bool(self.win.active_list))
        self.survey_btn.setVisible(bool(self.win.active_list))
        left = len(papers) - full
        if self._job is not None or self._waiting():
            self.analyze_btn.setText("取消排隊" if self._job is None else "停止分析")
            self.analyze_btn.setEnabled(True)
        else:
            self.analyze_btn.setText(f"分析未完成的 {left} 篇" if left else "全部分析完成")
            self.analyze_btn.setEnabled(bool(left))

    def enable_downloads(self, manager):
        self.downloads = manager
        with connect() as conn:
            enabled = bool(ui_state.read(conn, "ui.auto_pdf", True))
        self.auto_pdf.blockSignals(True)
        self.auto_pdf.setChecked(enabled)
        self.auto_pdf.blockSignals(False)
        self._pdf_poll.start()
        self.enqueue_pdfs()

    def enqueue_pdfs(self, *, retry=False):
        if self.downloads is None:
            return
        self.download_bar.setVisible(bool(self.win.active_list))
        if self.win.active_list and (retry or self.auto_pdf.isChecked()):
            self.downloads.submit([p.id for p in self.win.papers if not p.has_pdf], retry=retry)
        self._poll_pdfs()

    def _auto_pdf_changed(self, enabled):
        ui_state.save("ui.auto_pdf", bool(enabled))
        if self.downloads is not None:
            if enabled:
                self.enqueue_pdfs(retry=True)
            else:
                self.downloads.cancel()

    def _pause_pdfs(self):
        if self.downloads is not None:
            self.downloads.cancel([p.id for p in self.win.papers])
            self._poll_pdfs()

    def _tick_pdfs(self):
        # Four ticks a second for as long as the window is open: with nothing
        # downloading and nothing new to show, a tick must not walk a long list.
        if (self.downloads is not None and not self.downloads.busy
                and self.downloads.snapshot() == self.model.downloads):
            return
        self._poll_pdfs()

    def _poll_pdfs(self):
        if self.downloads is None:
            return
        states = self.downloads.snapshot()
        old = self.model.downloads
        self.model.downloads = states
        finished = False
        for paper in self.win.papers:
            state = states.get(paper.id)
            if state and state.phase == "done" and not paper.has_pdf:
                paper._has_pdf, paper.pdf_failed = True, False
                finished = True
        if finished:
            self.refresh()  # Reapply PDF filters only on completion, not every chunk.
        else:
            for i, (_position, paper) in enumerate(self.model._rows):
                if old.get(paper.id) != states.get(paper.id):
                    index = self.model.index(i)
                    self.model.dataChanged.emit(index, index)
        current = [states[p.id] for p in self.win.papers if p.id in states]
        active = sum(s.phase in MOVING for s in current)
        queued = sum(s.phase == "queued" for s in current)
        errors = sum(s.phase == "error" for s in current)
        self.pdf_status.setText(f"進行中 {active} · 等待 {queued} · 未完成 {errors}")
        self.pause_pdf.setEnabled(bool(active or queued))
        self.retry_pdf.setEnabled(any(not p.has_pdf for p in self.win.papers))
        if active:
            # Animate unknown-length progress without a fake percent, on the rows that
            # move: repainting the whole list four times a second kept the window at
            # half a core while a list's PDFs downloaded.
            for i, (_position, paper) in enumerate(self.model._rows):
                state = states.get(paper.id)
                if state is not None and state.phase in MOVING:
                    self.view.update(self.model.index(i))

    def _show_survey(self) -> None:
        from paper_daily.desktop.survey_dialog import SurveyDialog

        list_id = self.win.active_list
        if not list_id:
            return
        with connect() as conn:
            row = conn.execute("SELECT name FROM lists WHERE id=?", (list_id,)).fetchone()
        SurveyDialog(list_id, row["name"] if row else list_id, self.win.pal, self.win).exec()

    def _toggle_analyze(self) -> None:
        if self._job is not None:
            self._stop_job()
            return
        self._analyze_list()

    def _analyze_list(self):
        self._start(["analyze", "--list", self.win.active_list, "--jobs", self._parallel()])

    def _parallel(self) -> str:
        from paper_daily.desktop.analysis_settings import parallel

        with connect() as conn:
            return str(parallel(conn))

    def _start(self, args: list[str], then=None) -> None:
        args = list(args)
        from paper_daily.desktop.ai_access import ANALYSIS_TASKS, requires_ai

        if args and args[0] == "analyze":
            requires_ai(*ANALYSIS_TASKS)(type(self)._start_ready)(self, args, then)
        else:
            self._start_ready(args, then)

    def _start_ready(self, args: list[str], then=None) -> None:
        """Run a workspace-owned command beside the window, its last line on the bar."""
        from paper_daily import store
        from paper_daily.desktop.window_workspace import current_for

        if not args or not current_for(self.win):
            return
        original_database = Path(store.DB_PATH).resolve()
        if self._job is not None or self._waiting():
            self.analysis.setText("上一個工作還在跑或排隊,等它結束或先停止。")
            return
        from paper_daily.desktop.activity import begin, when_ready

        list_id = self.win.active_list

        def show_result():
            if list_id:
                self.win._open_list(list_id)
            else:
                self.win.show_queue()
            self.view.setFocus()

        # A step that failed is skipped on later runs unless asked again; papers already
        # complete have nothing left, so this redoes only what failed.
        again = args + ["--retry"] if args[0] == "analyze" and "--retry" not in args else args
        self._activity = begin(self, "清單分析" if args[0] == "analyze" else "整理論文",
                               key=f"queue:{list_id}", result=show_result,
                               cancel=self._stop_job,
                               retry=lambda: self._start_ready(again, then),
                               retry_failed=(lambda: self._start_ready(again, then))
                               if args[0] == "analyze" else None,
                               queued=args[0] == "analyze")
        if not self._activity.accepted:
            return
        handle = self._activity
        when_ready(handle, lambda: self._launch(handle, args, then, original_database))
        if getattr(handle, "waiting", False):
            if not getattr(self, "_watching_queue", False):
                self._watching_queue = True
                self.win.activity_hub.changed.connect(self._queue_changed)
            self._say_analysis()

    def _queue_changed(self) -> None:
        # Leaving the line (here or from the job panel) must not leave 取消排隊 behind.
        if self._job is None and not self._waiting() and self.analyze_btn.text() == "取消排隊":
            self._say_analysis()

    def _waiting(self) -> bool:
        activity = getattr(self, "_activity", None)
        return bool(getattr(activity, "waiting", False))

    def _launch(self, handle, args: list[str], then, original_database) -> None:
        from paper_daily import store
        from paper_daily.desktop.window_workspace import current_for

        if not current_for(self.win) or Path(store.DB_PATH).resolve() != original_database:
            handle.finish(cancelled=True)
            return
        if self._job is not None:
            handle.finish(False, "上一個工作還在跑，請稍後重試。")
            return
        self._activity = handle
        self._stopping = False
        self._activity_pending = ""
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PAPERFACT_DATA", str(original_database.parent))
        env.insert("PAPERFACT_PROGRESS", "1")
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("PYTHONIOENCODING", "utf-8")
        self._job = job = QProcess(self)
        self._job.setProcessEnvironment(env)
        self._job.setWorkingDirectory(str(ROOT))
        self._job.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        job.readyReadStandardOutput.connect(lambda: self._job_output(expected=job))
        job.finished.connect(lambda code, status: self._job_done(code, status, expected=job))
        job.errorOccurred.connect(lambda error: self._job_error(error, expected=job))
        self._then = then
        self._job_line = "開始…"
        self._say_analysis()
        try:
            if args[0] == "analyze":
                from paper_daily.desktop.ai_access import ANALYSIS_TASKS
                from paper_daily.desktop.cli_job import prepare

                program, *rest = prepare(job, args, ANALYSIS_TASKS)
            else:
                program, *rest = runtime.cli_command(*args)
        except (OSError, ValueError):
            self._job_error(QProcess.ProcessError.FailedToStart, expected=job)
            return
        job.start(program, rest)

    def _job_output(self, *, expected=None) -> None:
        if self._job is None or expected is not None and self._job is not expected:
            return
        raw = bytes(self._job.readAllStandardOutput())
        handoff = getattr(self._job, "_ai_job_handoff", None)
        if handoff is not None:
            raw = handoff.filter_output(raw)
        chunk = raw.decode("utf-8", "replace")
        from paper_daily.desktop.activity import consume

        self._activity_pending = consume(self._activity, chunk, self._activity_pending)
        lines = [ln.strip() for ln in chunk.splitlines()
                 if ln.strip() and not ln.startswith("@paperfact-progress ")]
        if lines:
            self._job_line = lines[-1][:120]
            self._say_analysis()
        # A finished paper changes its row; redraw now and then, not on every line.
        if not self._reload_soon.isActive():
            self._reload_soon.start()

    def _stop_job(self) -> None:
        if self._waiting():
            self.win.activity_hub.cancel(self._activity.token)
            return
        if self._job is not None:
            self._then = None
            self._stopping = True
            self._job.kill()

    def _job_done(self, code: int, _status, *, expected=None) -> None:
        if self._job is None or expected is not None and self._job is not expected:
            return
        from paper_daily.desktop.window_workspace import current_for

        job = self._job
        self._job_output(expected=job)
        handoff = getattr(job, "_ai_job_handoff", None)
        if handoff is not None:
            code = handoff.complete(code)
        self._activity.finish(code == 0, cancelled=getattr(self, "_stopping", False))
        self._stopping = False
        self._job = None
        job.deleteLater()
        then, self._then = self._then, None
        if not current_for(self.win):
            return
        self.win.reload()
        if then is not None and code == 0:
            then()

    def _job_error(self, error, *, expected=None) -> None:
        if expected is not None and self._job is not expected:
            return
        if error == QProcess.ProcessError.FailedToStart and self._job is not None:
            job, self._job = self._job, None
            self._then = None
            self._activity.finish(False)
            job.deleteLater()
            from paper_daily.desktop.window_workspace import current_for

            if not current_for(self.win):
                return
            self.win.reload()
            self.analysis.setText("無法啟動背景工作；請確認安裝後重試。")

    def _supply_pdf(self, paper, source: str) -> None:
        """Supply or replace original bytes; analysis remains a separate user action."""
        if source == "url":
            url, ok = QInputDialog.getText(
                self, "補 PDF", f"PDF 網址:\n{paper.title[:80]}"
            )
            if not ok or not url.strip():
                return
            args = ["repdf", paper.id, "--url", url.strip()]
        else:
            path, _ = QFileDialog.getOpenFileName(self, "選擇 PDF", "", "PDF (*.pdf)")
            if not path:
                return
            args = ["repdf", paper.id, "--file", path]
        self._start(args)

    @staticmethod
    def _pinned_first(rows: list, pin_order=()) -> list:
        """Pinned papers above the rest: in the order they were dragged into, then any
        not yet placed in the order chosen; the rest in the order chosen."""
        place = {pid: i for i, pid in enumerate(pin_order)}
        pinned = [r for r in rows if r[1].pinned]
        if place:
            pinned.sort(key=lambda r: place.get(r[1].id, len(place)))
        return pinned + [r for r in rows if not r[1].pinned]

    def _say_count(self, rows: list) -> None:
        total = len(self.win.papers)
        read = sum(1 for p in self.win.papers if p.read)
        where = "清單" if self.win.active_list else "佇列"
        self.count.setText(f"顯示 {len(rows)} 篇 · {where}共 {total} 篇 · 已讀 {read} 篇")
        self.update_pocket_btn()

    def _show_nightly(self) -> None:
        # A window that is not the main one has no workspace to ask.
        data = getattr(self.win, "data", None)
        latest = data.last_recommended() if data is not None else None
        text, self._nightly_links = nightly_note(self.win.papers, latest=latest)
        self.nightly.setText(text)
        self.nightly.setVisible(bool(text))

    def _nightly_link(self, link: str) -> None:
        if link == "open":
            self.win.open_paper(self._nightly_links["open"])
        elif link == "elsewhere":
            self.win.open_anywhere(self._nightly_links["elsewhere"])
        elif link.startswith("sort:"):
            # The filters would hide the very papers the link promises.
            self.search.clear()
            for box in (self.f_unread, self.f_history, self.f_todo, self.f_nopdf,
                        self.f_award, self.f_principle, self.f_pdf, self.f_roots):
                box.setChecked(False)
            self.sort.setCurrentIndex(SORT_IDS.index(link.partition(":")[2]))
            self.view.scrollToTop()

    def _sort_changed(self, index: int) -> None:
        # Worth remembering: someone who reads a list by citation count reads the
        # next one that way too, and re-picking it on every launch is a chore.
        ui_state.save("ui.sort.mode", SORT_IDS[index])
        self.refresh()

    def restore_sort(self) -> None:
        # The older position-based "ui.sort" is left behind: the new default is the
        # recent order, which is what a returning reader looks for first.
        with connect() as conn:
            stored = ui_state.read(conn, "ui.sort.mode", "recent")
        self.sort.setCurrentIndex(SORT_IDS.index(stored) if stored in SORT_IDS else 0)

    def _open(self, index: QModelIndex) -> None:
        paper = index.data(PAPER_ROLE)
        if paper is not None:
            self.win.open_paper(paper.id)

    def _edit_note(self, paper) -> None:
        from paper_daily import lists

        tags, words = note_parts(paper)
        text, accepted = QInputDialog.getMultiLineText(
            self,
            "閱讀理由與標籤",
            "為什麼讀這篇？可加 #標籤；在搜尋框輸入 #標籤 就能只看這些論文。",
            paper.reason if tags or words else "",
        )
        if not accepted:
            return
        try:
            paper.reason = lists.set_note(self.win.active_list, paper.id, text)
        except (ValueError, OSError, sqlite3.Error) as exc:
            self.blurb.setText(f"閱讀理由未儲存：{exc}")
            return
        self.refresh()

    def _menu(self, point) -> None:
        """Right-click: act on one row without opening it.

        An imported list is a first draft -- entries get missed, and a citation
        sometimes resolves to the wrong paper -- so removing one has to be as cheap
        as reading one.
        """
        index = self.view.indexAt(point)
        paper = index.data(PAPER_ROLE) if index.isValid() else None
        if paper is None:
            return

        menu = QMenu(self)
        menu.setStyleSheet(
            f"QMenu{{background:{self.win.pal['surface']};color:{self.win.pal['ink']};"
            f"border:1px solid {self.win.pal['firm']};}}"
            f"QMenu::item:selected{{background:{self.win.pal['accentSoft']};}}"
        )
        menu.addAction("開啟").triggered.connect(lambda: self.win.open_paper(paper.id))
        web = menu.addMenu("開啟網頁")
        for label, url in paper_links.links(paper):
            web.addAction(label).triggered.connect(
                lambda _checked=False, url=url: QDesktopServices.openUrl(QUrl(url)))
        menu.addAction("取消置頂" if paper.pinned else "置頂").triggered.connect(
            lambda: self.win.set_pinned([paper.id], not paper.pinned)
        )
        if self.win.active_list:
            menu.addAction("編輯閱讀理由與 #標籤…").triggered.connect(
                lambda: self._edit_note(paper)
            )
            menu.addAction("從這個清單移除").triggered.connect(
                lambda: self.win.remove_paper(paper.id, paper.title)
            )
        else:
            menu.addAction("插到佇列最前面").triggered.connect(
                lambda: self.win.promote(paper.id)
            )
            menu.addAction("從佇列移除").triggered.connect(
                lambda: self.win.remove_paper(paper.id, paper.title)
            )
        menu.addSeparator()
        menu.addAction("分析這篇(補齊缺的部分)").triggered.connect(
            lambda: self._start(["analyze", paper.id, "--retry"])
        )
        label = "補 PDF" if not paper.has_pdf else "換一份 PDF"
        menu.addAction(f"{label}:貼網址…").triggered.connect(
            lambda: self._supply_pdf(paper, "url")
        )
        menu.addAction(f"{label}:選本機檔案…").triggered.connect(
            lambda: self._supply_pdf(paper, "file")
        )
        menu.addSeparator()
        menu.addAction("標記為已讀").triggered.connect(
            lambda: self.win.set_read(paper.id, True)
        )
        menu.addAction("標記為未讀").triggered.connect(
            lambda: self.win.set_read(paper.id, False)
        )
        menu.exec(self.view.viewport().mapToGlobal(point))
