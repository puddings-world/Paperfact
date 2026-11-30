"""An explanation's quotes and section names are matched to the paper's pages."""

from types import SimpleNamespace

from paper_daily import provenance

PAGES = [
    "Deep Residual Learning\nAbstract\nDeeper neural networks are more difficult to train.",
    "1 Introduction\nWe explicitly reformulate the layers as learning resid-\n"
    "ual functions with reference to the layer inputs, instead of learning unreferenced "
    "functions.",
    "3 Deep Residual Learning\nThe degradation problem suggests that the solvers might have "
    "difficulties in approximating identity mappings by multiple nonlinear layers.",
]
DIVE = (
    "## 一句話結論\n作者說「We explicitly reformulate the layers as learning residual "
    "functions」，也就是改學殘差。這裡的“很重要”只是強調，不是引句。\n\n"
    "## 核心想法\n> the solvers might have difficulties in approximating identity mappings\n\n"
    '他們還說 "this sentence is not in the paper at all"。\n'
)
CLOSE = (
    "## 1 Introduction\n動機。\n\n## 3 Deep Residual Learnings\n方法。\n\n## 9 Missing\n沒有。\n"
)


def test_quotes_are_the_passages_a_section_presents_as_the_papers_words():
    found = provenance.quotes(DIVE)
    assert found == [
        "We explicitly reformulate the layers as learning residual functions",
        "this sentence is not in the paper at all",
        "the solvers might have difficulties in approximating identity mappings",
    ]
    # An elided quote is matched by its pieces; a short or Chinese one is not a quote.
    assert provenance.quotes(
        "「we train very deep networks ... with identity shortcut links」"
    ) == [
        "we train very deep networks",
        "with identity shortcut links",
    ]
    assert provenance.quotes("「很重要的一句話在這裡出現」 “too short”") == []


def test_each_section_is_listed_and_only_quotes_found_in_the_paper_get_a_page():
    found = {t["id"]: t for t in provenance.targets(DIVE, CLOSE, PAGES)}
    assert [t["kind"] for t in found.values()].count("section") == 5
    # A quote broken across lines by a hyphen is still found on its page.
    # Numbered among the section's candidates; the one not in the paper is left out.
    assert (found["dive:0/q0"]["page"], found["dive:1/q1"]["page"]) == (2, 3)
    assert "dive:1/q0" not in found
    assert not any("not in the paper" in t["text"] for t in found.values())
    # The explanation's own section names are not the paper's.
    assert found["dive:0"]["page"] is None and found["dive:0"]["text"] == "一句話結論"
    # The close reading reuses them: exactly, or with the same number and opening.
    assert found["close:2"]["page"] == 2 and found["close:3"]["page"] == 3
    assert found["close:4"]["page"] is None


def test_the_same_texts_always_give_the_same_targets_and_nothing_without_a_paper():
    assert provenance.targets(DIVE, CLOSE, PAGES) == provenance.targets(DIVE, CLOSE, PAGES)
    assert [t["page"] for t in provenance.targets(DIVE, CLOSE, [])] == [None] * 5
    assert provenance.targets("", None, PAGES) == []


def words(text, page=1):
    out, line = [], 0
    for row in text.split("\n"):
        for token in row.split():
            out.append(SimpleNamespace(page=page, order=len(out) + 10, text=token, y0=line))
        line += 12
    return out


def test_an_anchor_is_the_run_of_words_that_prints_the_quote():
    page = words(PAGES[1])
    found = provenance.anchor(
        page, "reformulate the layers as learning residual functions with reference"
    )
    picked = [w.text for w in page if found["o0"] <= w.order <= found["o1"]]
    assert picked[0] == "reformulate" and picked[-1] == "reference"
    assert "resid-" in picked and "ual" in picked
    assert (found["p0"], found["p1"]) == (1, 1)
    assert provenance.anchor(page, "nothing like this is printed here") is None
    assert provenance.anchor([], "anything at all") is None
