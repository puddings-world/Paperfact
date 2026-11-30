"""Where an explanation's own words can be checked against the paper.

An explanation already quotes the paper word for word and its close reading reuses
the paper's section names. Those are matched to the PDF's pages here, so the reader
can show the passage beside the paragraph that leans on it. Nothing is asked of a
model and nothing is stored: the same texts always give the same targets.
"""

from __future__ import annotations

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


def targets(dive: str | None, close: str | None, pages) -> list[dict]:
    """Every section of the explanation, and each quote in it found in the paper.

    `pages` is the PDF's text, one string a page. A section is listed even when the
    paper has no place for it, so the view can tell "nothing to show" from "not yet
    looked at"; its `page` is then None. Pages count from 1. `text` is what the
    explanation shows and `find` what the page prints.
    """
    compacted = [compact(page) for page in pages]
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
        for number, quote in enumerate(quotes(section["text"])):
            needle = compact(quote)
            where = next((i for i, text in enumerate(compacted, 1) if needle in text), None)
            if where is not None and quoted < MAX_QUOTES:
                quoted += 1
                out.append(
                    dict(
                        id=f"{section['id']}/q{number}",
                        kind="quote",
                        text=quote,
                        page=where,
                        find=quote,
                    )
                )
    return out


def anchor(words, text: str) -> dict | None:
    """The run of a page's words that prints `text`, as a word-order anchor.

    `words` are that page's words in reading order (`.page`, `.order`, `.text`,
    `.y0`). A word broken across lines by a hyphen is rejoined, as the quote has it.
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
    first, last = words[positions[start]], words[positions[start + len(needle) - 1]]
    return {"p0": first.page, "o0": first.order, "p1": last.page, "o1": last.order}
