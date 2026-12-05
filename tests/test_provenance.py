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


PAPER = [
    "Kinematic trees give articulated robots their structure.\nEvery joint rotates a link.",
    "3 Method\nThe Rodrigues operator multiplies learnable kernels by cosine and sine "
    "features, so messages compose along the chain.",
    "4.2 Imitation Learning\nDiffusion policies with the new backbone improve success "
    "on the PickCube and PlugCharger tasks of ManiSkill.",
    "Figure 3: Fitting error on the fingertip grows with depth of the chain for every "
    "baseline we tried in this toy study.\nTable 2: Success rates.",
    "Limitations. Prismatic joints and reinforcement learning are left to future work.",
    "References\nSomebody et al. A paper about something unrelated, 2020.",
]
TOLD = (
    "## 方法\n把 Rodrigues operator 的係數換成 learnable kernels,再乘上 cosine 與 sine 特徵。\n\n"
    "誤差沿著手指累積(Figure 3),這是主要證據。\n\n"
    "- 第一點:作者在 Section 4.2 換掉 backbone。\n"
    "- 第二點:這裡完全是我的看法,沒有對應的地方。\n\n"
    "```mermaid\ngraph TD; Rodrigues-->kernels-->cosine-->sine\n```\n\n"
    "| Rodrigues | kernels | cosine | sine |\n"
)


def test_a_section_is_read_as_the_paragraphs_and_items_the_page_typesets():
    assert provenance.paragraphs(TOLD) == [
        "把 Rodrigues operator 的係數換成 learnable kernels,再乘上 cosine 與 sine 特徵。",
        "誤差沿著手指累積(Figure 3),這是主要證據。",
        "第一點:作者在 Section 4.2 換掉 backbone。",
        "第二點:這裡完全是我的看法,沒有對應的地方。",
    ]


def test_a_paragraph_without_a_quote_is_placed_by_what_it_points_at_or_by_its_wording():
    found = {t["id"]: t for t in provenance.targets(TOLD, None, PAPER)}
    # The caption, not the page that merely has the same words.
    pointed = found["dive:0/p1"]
    assert (pointed["kind"], pointed["page"], pointed["find"]) == ("pointer", 4, "Figure 3:")
    section = found["dive:0/p2"]
    assert (section["page"], section["find"]) == (3, "4.2 Imitation Learning")
    assert pointed["exact"] and section["exact"]
    # Shared wording is a likeness, and says so.
    near = found["dive:0/p0"]
    assert (near["kind"], near["page"], near["exact"]) == ("near", 2, False)
    assert {"rodrigue", "kernel", "cosine", "sine"} <= set(near["terms"])
    # The page is searched for the paragraph by words it prints as written.
    assert near["text"].startswith("把 Rodrigues operator")
    # An opinion the paper has no words for gets no place, rather than a guess.
    assert "dive:0/p3" not in found
    assert len(found) == 4


def test_too_few_shared_terms_or_terms_the_whole_paper_uses_place_nothing():
    everywhere = [page + " robot learning network" for page in PAPER]
    told = "## 想法\n這個 robot learning network 用了 Rodrigues 的想法。\n"
    assert [t["kind"] for t in provenance.targets(told, None, everywhere)] == ["section"]


def test_the_mark_for_a_likeness_covers_the_shared_terms_and_a_pointer_runs_into_its_caption():
    page = words(PAPER[1], page=1)
    found = provenance.passage(page, {"rodrigue": 1.8, "kernel": 1.8, "cosine": 1.8, "sine": 1.8})
    picked = [w.text for w in page if found["o0"] <= w.order <= found["o1"]]
    assert picked[0] == "Rodrigues" and picked[-1] == "sine"
    assert provenance.passage(page, {}) is None and provenance.passage([], {"x": 1.0}) is None

    caption = words(PAPER[3], page=3)
    short = provenance.anchor(caption, "Figure 3:")
    longer = provenance.anchor(caption, "Figure 3:", more=5)
    assert longer["o1"] - short["o1"] == 5
    # It stops at the page's last word.
    assert provenance.anchor(caption, "Table 2:", more=50)["o1"] == caption[-1].order


def test_an_answer_is_placed_like_the_explanation_and_by_the_page_it_cites():
    answer = (
        "作者說 “messages compose along the chain”,這是重點。\n\n"
        "Diffusion policies 換 backbone 後 PickCube、PlugCharger 的 success 提高(原文 p.3)。\n\n"
        "這個結論我沒有把握(原文 p.5)。\n\n"
        "Rodrigues operator 的 learnable kernels 乘上 cosine 與 sine(原文 p.6)。\n\n"
        "頁碼寫錯的不算(p.99)。\n"
    )
    found = {t["id"]: t for t in provenance.passages([("chat:7", answer), ("chat:9", "")], PAPER)}
    assert (found["chat:7/q0"]["kind"], found["chat:7/q0"]["page"]) == ("quote", 2)
    # The cited page is where the likeness is looked for ...
    assert (found["chat:7/p1"]["kind"], found["chat:7/p1"]["page"]) == ("near", 3)
    # ... and is itself the place when the paragraph shares too little with it,
    assert found["chat:7/p2"] == dict(
        id="chat:7/p2", kind="page", page=5, exact=True, text=found["chat:7/p2"]["text"]
    )
    # even when another page has the paragraph's words: the answer said where it read.
    assert (found["chat:7/p3"]["kind"], found["chat:7/p3"]["page"]) == ("page", 6)
    assert set(found) == {"chat:7/q0", "chat:7/p1", "chat:7/p2", "chat:7/p3"}
    assert provenance.passages([("chat:7", answer)], []) == []
