"""Where an explanation's own words can be checked against the paper.

An explanation quotes the paper word for word, points at its figures, tables and
sections, and its close reading reuses the paper's section names. Those are matched
to the PDF's pages here, so the reader can show the passage beside the paragraph
that leans on it. A paragraph with none of these is placed at the passage that
shares most of its distinctive terms, and is marked as such: `exact` is False.
Nothing is asked of a model and nothing is stored: the same texts always give the
same targets.
"""

from __future__ import annotations

import math
import re

from paper_daily.paper_highlights import normalize
from paper_daily.reading_links import sections

# Short matches are common phrases, not evidence of a particular passage.
MIN_WORDS = 4
MIN_COMPACT = 20
MAX_QUOTES = 80

_QUOTED = re.compile(r"[“\"「『]([^“”\"「」『』\n]{12,400})[”\"」』]")
_BLOCKQUOTE = re.compile(r"(?m)^>\s?(.+)$")
_ELLIPSIS = re.compile(r"\s*(?:\[\s*)?(?:\.{3,}|…+)(?:\s*\])?\s*")
_NUMBER = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+(.+)$")
_MARKUP = re.compile(r"[*_`#]+")
_FENCE = re.compile(r"(?ms)^[ \t]*(```|~~~).*?^[ \t]*\1[^\n]*$|^[ \t]*\$\$.*?\$\$[ \t]*$")
_MATH = re.compile(r"\$[^$\n]+\$")
_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_LINK = re.compile(r"\]\([^)\n]*\)")
_UNPRINTED = re.compile(r"[$`\[\]\\<>|]|https?://\S+")
_POINTER = re.compile(
    r"\b(Figure|Fig|Table|Tab|Algorithm|Alg|Section|Sec)s?\.?\s*(\d+(?:\.\d+)*)"
    r"|(圖|表)\s*(\d+)"
)
_POINTS_AT = {
    "figure": ("Figure", "Fig."), "fig": ("Figure", "Fig."), "圖": ("Figure", "Fig."),
    "table": ("Table", "Tab."), "tab": ("Table", "Tab."), "表": ("Table", "Tab."),
    "algorithm": ("Algorithm",), "alg": ("Algorithm",),
}  # fmt: skip
_TERM = re.compile(r"[A-Za-z]{3,}|\d+\.\d+")
# "(原文 p.8)", "(p8)", "第 8 頁": the page an answer says it read something on.
_CITED = re.compile(r"(?<![A-Za-z0-9_])p\.\s?(\d{1,3})(?!\d)|\(p\s?(\d{1,3})\)|第\s*(\d{1,3})\s*頁")
_BROKEN = re.compile(r"-\n(?=[a-z])")

# A pointer's mark runs on from the label into the caption or the section's opening.
POINTER_WORDS = 24
# A passage is a window of the page's words; these are a paragraph's worth.
WINDOW, STRIDE = 60, 20
# Fewer shared terms than this is coincidence, not the passage being explained.
MIN_TERMS = 4
MIN_SHARE = 0.3
DISTINCTIVE = 1.0
MAX_TERMS = 40


def compact(text: str) -> str:
    """Ligatures, line wrapping and spacing differ between a quote and the page."""
    return "".join(normalize(text).split()).lower()


def _latin(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c.isascii() for c in letters) / len(letters) >= 0.8


def quotes(text: str) -> list[str]:
    """Passages a section presents as the paper's own words, longest pieces only."""
    found: list[str] = []
    spans = _QUOTED.findall(text) + _BLOCKQUOTE.findall(text)
    for span in spans:
        for piece in _ELLIPSIS.split(_MARKUP.sub("", span)):
            piece = piece.strip(' \t.,;:!?()[]“”"')
            if (
                len(piece.split()) >= MIN_WORDS
                and len(compact(piece)) >= MIN_COMPACT
                and _latin(piece)
                and piece not in found
            ):
                found.append(piece)
    return found


def paragraphs(text: str) -> list[str]:
    """The paragraphs and list items a section is typeset into, in order."""
    out: list[str] = []
    for chunk in re.split(r"\n[ \t]*\n", _FENCE.sub("\n\n", text)):
        lines = [x for x in chunk.splitlines() if x.strip() and x.lstrip()[:1] not in "#|"]
        if not lines:
            continue
        if not any(_ITEM.match(x) for x in lines):
            out.append(" ".join(x.strip().lstrip("> ") for x in lines))
            continue
        for line in lines:
            if _ITEM.match(line) or not out:
                out.append(_ITEM.sub("", line, count=1).strip())
            else:
                out[-1] += " " + line.strip()
    return out


def _shown(paragraph: str) -> str:
    """A stretch of the paragraph the typeset page prints as written.

    Maths, code and links are redrawn by the page, so the stretch before the first
    of them is what the page can be searched for.
    """
    for run in _UNPRINTED.split(_LINK.sub("]", paragraph)):
        run = _MARKUP.sub("", run).strip()
        if sum(c.isalnum() for c in run) >= 10:
            return run[:60]
    return ""


def terms(text: str) -> set[str]:
    """The words a passage can be recognised by: Latin words and decimal figures."""
    found = set()
    for token in _TERM.findall(_BROKEN.sub("", text)):
        token = token.lower()
        found.add(token[:-1] if len(token) > 4 and token.endswith("s") else token)
    return found


def _pointer_place(kind: str, number: str, pages) -> tuple[int | None, str]:
    """Where the paper prints the figure, table or section a paragraph points at."""
    if kind in ("section", "sec"):
        patterns = [
            rf"(?m)^[ \t]*{re.escape(number)}\.?[ \t]+[A-Z][^\n]{{2,80}}$",
            rf"(?m)^[ \t]*{re.escape(number)}\.?[ \t]*\n[ \t]*[A-Z][^\n]{{2,80}}$",
        ]
    else:
        # The caption, which opens a line, rather than a mention in running text.
        patterns = [
            rf"(?m)^[ \t]*{re.escape(label)}[ \t]*{re.escape(number)}[ \t]*[:.|]"
            for label in _POINTS_AT[kind]
        ]
    for pattern in patterns:
        for index, page in enumerate(pages, 1):
            found = re.search(pattern, page)
            if found:
                return index, " ".join(found[0].split())
    return None, ""


def _windows(pages) -> list[tuple[int, set[str]]]:
    out = []
    for index, page in enumerate(pages, 1):
        tokens = _TERM.findall(_BROKEN.sub("", page))
        for start in range(0, max(1, len(tokens) - WINDOW + STRIDE), STRIDE):
            out.append((index, terms(" ".join(tokens[start : start + WINDOW]))))
    return out


class _Paper:
    """A paper's pages, prepared once for every text matched against them."""

    def __init__(self, pages) -> None:
        self.pages = pages
        self.compacted = [compact(page) for page in pages]
        self.windows = _windows(pages)
        count: dict[str, int] = {}
        for _page, window in self.windows:
            for term in window:
                count[term] = count.get(term, 0) + 1
        self.weight = {t: math.log(len(self.windows) / n) for t, n in count.items()}


def _nearest(wanted: set[str], windows, weight: dict) -> tuple[int | None, dict]:
    """The page whose passage shares most of a paragraph's distinctive terms."""
    wanted = {t for t in wanted if weight.get(t, 0) > 0}
    total = sum(weight[t] for t in wanted)
    best, shared = None, set()
    score = 0.0
    for page, window in windows:
        both = wanted & window
        value = sum(weight[t] for t in both)
        if value > score:
            best, shared, score = page, both, value
    # A term most of the paper uses says nothing about where in it.
    telling = [t for t in shared if weight[t] >= DISTINCTIVE]
    if best is None or len(telling) < MIN_TERMS or score < MIN_SHARE * total:
        return None, {}
    top = sorted(shared, key=lambda t: (-weight[t], t))[:MAX_TERMS]
    return best, {t: round(weight[t], 2) for t in top}


def _section_forms(title: str) -> list[str]:
    """How the paper may print a section the close reading names.

    A PDF often sets the number and the title on separate lines, or puts a full
    stop after the number, so the title is looked for as running text rather than
    as a line. A title the explanation translated cannot be found and is not tried.
    """
    numbered = _NUMBER.match(title)
    if not numbered:
        return [title] if _latin(title) and len(compact(title)) >= MIN_COMPACT else []
    number, rest = numbered[1], numbered[2].strip()
    if not _latin(rest):
        return []
    forms = [f"{number} {rest}", f"{number}. {rest}"]
    opening = rest.split()
    if len(opening) > 2:
        # "3 Deep Residual Learnings" in the explanation, "... Learning" in the paper.
        forms.append(f"{number} {' '.join(opening[:2])}")
    return forms


def _section_place(title: str, compacted: list[str], start: int) -> tuple[int | None, str]:
    for form in _section_forms(title):
        needle = compact(form)
        for index in range(start, len(compacted)):
            if needle in compacted[index]:
                return index + 1, form
    return None, title


def _in_text(ident: str, text: str, paper: _Paper, room: int) -> list[dict]:
    """The quotes of one text found in the paper, then its other paragraphs' places."""
    out: list[dict] = []
    placed: list[str] = []
    for number, quote in enumerate(quotes(text)):
        needle = compact(quote)
        where = next((i for i, page in enumerate(paper.compacted, 1) if needle in page), None)
        if where is not None and len(placed) < room:
            out.append(
                dict(id=f"{ident}/q{number}", kind="quote", text=quote, page=where, find=quote)
            )
            placed.append(quote)
    if not paper.windows:
        return out
    for number, paragraph in enumerate(paragraphs(text)):
        shown = _shown(paragraph)
        if not shown or any(quote in paragraph for quote in placed):
            continue
        told = _MATH.sub(" ", paragraph)
        found = dict(id=f"{ident}/p{number}", text=shown, exact=True)
        for pointer in _POINTER.finditer(told):
            kind, digits = (pointer[1] or pointer[3]).lower(), pointer[2] or pointer[4]
            where, printed = _pointer_place(kind, digits, paper.pages)
            if where is not None:
                out.append({**found, "kind": "pointer", "page": where, "find": printed})
                break
        else:
            cited = [
                int(n) for hit in _CITED.findall(told) for n in hit
                if n and 1 <= int(n) <= len(paper.pages)
            ]  # fmt: skip
            # A page the text names is where to look; the passage on it is still a
            # likeness, and without one the page itself is the place.
            windows = [w for w in paper.windows if w[0] in cited] if cited else paper.windows
            where, shared = _nearest(terms(told), windows, paper.weight)
            if where is not None:
                out.append(
                    {**found, "kind": "near", "page": where, "terms": shared, "exact": False}
                )
            elif cited:
                out.append({**found, "kind": "page", "page": cited[0]})
    return out


def passages(texts, pages) -> list[dict]:
    """The places in the paper for each of `texts`, given as (id, Markdown text).

    For writing that has no sections of its own, such as an answer: the same quotes,
    pointers and likenesses as `targets`, their ids prefixed with the text's.
    """
    paper = _Paper(pages)
    return [found for ident, text in texts for found in _in_text(ident, text or "", paper, 20)]


def targets(dive: str | None, close: str | None, pages) -> list[dict]:
    """Every section of the explanation, and each quote in it found in the paper.

    `pages` is the PDF's text, one string a page. A section is listed even when the
    paper has no place for it, so the view can tell "nothing to show" from "not yet
    looked at"; its `page` is then None. Pages count from 1. `text` is what the
    explanation shows and `find` what the page prints.

    A paragraph without a quote of its own follows: kind "pointer" when it names a
    figure, table or section the paper prints, else kind "near" with the `terms` it
    shares with the closest passage, or kind "page" when all it has is a page number
    it cites. `exact` is False when the place is a judgement of likeness rather than
    the paper's own words.
    """
    paper = _Paper(pages)
    compacted = paper.compacted
    reached = 0
    out: list[dict] = []
    quoted = 0
    for section in sections(dive or "", close or ""):
        title = _MARKUP.sub("", section["title"]).strip()
        page, printed = None, title
        if section["kind"] == "close":
            # Sections come in the paper's order: a later one is not looked for
            # before the page the previous one was found on.
            page, printed = _section_place(title, compacted, reached)
            reached = page - 1 if page else reached
        out.append(dict(id=section["id"], kind="section", text=title, page=page, find=printed))
        found = _in_text(section["id"], section["text"], paper, MAX_QUOTES - quoted)
        quoted += sum(target["kind"] == "quote" for target in found)
        out.extend(found)
    return out


def passage(words, shared: dict) -> dict | None:
    """The stretch of a page's words that holds most of the terms a paragraph shares.

    It is cut back to its first and last shared term, so the mark covers the
    passage and not the lines around it.
    """
    if not words or not shared:
        return None
    held = [terms(word.text) & shared.keys() for word in words]
    best, score = None, 0.0
    for start in range(0, max(1, len(words) - WINDOW + STRIDE), 5):
        seen = set().union(*held[start : start + WINDOW])
        value = sum(shared[t] for t in seen)
        if value > score:
            best, score = start, value
    if best is None:
        return None
    hits = [i for i in range(best, min(best + WINDOW, len(words))) if held[i]]
    first, last = words[hits[0]], words[hits[-1]]
    return {"p0": first.page, "o0": first.order, "p1": last.page, "o1": last.order}


def anchor(words, text: str, *, more: int = 0) -> dict | None:
    """The run of a page's words that prints `text`, as a word-order anchor.

    `words` are that page's words in reading order (`.page`, `.order`, `.text`,
    `.y0`). A word broken across lines by a hyphen is rejoined, as the quote has it.
    `more` words after the run are taken too, for a label that opens a caption.
    """
    needle = compact(text)
    if not needle or not words:
        return None
    parts, positions = [], []
    for index, word in enumerate(words):
        piece = compact(word.text)
        if piece.endswith("-") and index + 1 < len(words):
            after = words[index + 1]
            if after.y0 != word.y0 and after.text[:1].islower():
                piece = piece[:-1]
        parts.append(piece)
        positions.extend([index] * len(piece))
    start = "".join(parts).find(needle)
    if start < 0:
        return None
    end = min(positions[start + len(needle) - 1] + more, len(words) - 1)
    first, last = words[positions[start]], words[end]
    return {"p0": first.page, "o0": first.order, "p1": last.page, "o1": last.order}
