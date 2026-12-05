# Reader, notes and sharing

These instructions describe the current desktop and shared readers. Run terminal
examples from the repository root. Some sections retain implementation details
for troubleshooting. See the [README](../README.md) for the short introduction.

## The reader

### Opening it

Double-click **Paperfact** on the Desktop, or type "Paperfact" into the Start
menu. No terminal appears, and launching it a second time raises the window that is
already open rather than adding another.

`scripts/make-shortcut.ps1` creates both entries; on macOS, `scripts/make-app-mac.sh`
creates **Paperfact.app** in `~/Applications`. `paper-daily app` still works from
a terminal when you want to see its output.

The shortcut goes through `scripts/launch-app.vbs` rather than straight at an
interpreter, because neither obvious route works: uv's venv ships `pythonw.exe` as a
trampoline that re-execs the *console* `python.exe`, so a terminal appears anyway,
and dropping the real `pythonw.exe` into the venv fails silently because uv does not
put `python311.dll` beside it. The script starts the process with its window hidden;
the app then asks Win32 to show its own window, because that same hidden flag is
inherited through `STARTUPINFO` and would otherwise swallow the reader too.

### Using it

In the v0.5 candidate, fullscreen reading uses the desktop's native shortcut, or
F11 when none is provided. The displayed hint and actual shortcut use the same
resolved binding. Esc restores the previous layout; missing optional bindings
never prevent startup.

Two screens.

**The queue.** Every paper in reading order — all 5000, searchable, no cap — with
filters for unread, already read, oral/spotlight, principle-type, "PDF downloaded",
and **地基**. Each row says where the paper was published the way the field says it
(MICCAI 2025, IJCARS 2025, Sci Data 2024), and a paper known only as a preprint is
greyed and marked 預印本; the search box matches that too, so `miccai` or `預印本`
narrows a list to it. Click any row to read it now; the **下一篇** button (Ctrl+N) takes the
next unread one. The list has the keys as soon as it shows: ↑↓ choose a row, Enter
opens it, **A** ticks it and **T** pins it, and ↓ or Enter in the search box moves
into the results (letters typed there stay search text). Alt+← (or Esc, or the
mouse's back button) returns to the list as a browser would, with the paper you were
reading highlighted, and Alt+→ goes back into it. Ctrl+F searches what is
on screen: the queue from the queue, the paper's own text from the reader, where the
box above the PDF steps through every match (Enter / Shift+Enter, or F3) — a phrase
across a line break included — and Esc clears it before it leaves the paper.

**Which panel has the keys.** The reader is made of nested panels: 原文 (the PDF),
分析 (the tabs on the right), and inside it 簡報, which holds the 頁面目錄, 投影片視角
and 素材 panels.
A click anywhere in a panel, its background included, gives that panel the keys; the
innermost panel wins. A key goes to that panel first and then outward, so every
panel on the way is live: the innermost is framed in bright blue, the panels around
it faintly, and the path with the inner panel's keys (分析 › 簡報 › 投影片視角 · ←/→)
shows in its corner when you arrive, then stays there faintly so the keys can be
looked up again. Esc steps out of a nested panel to the one around it (from
投影片視角 to 簡報); from the outermost panel it goes back to the list as before.
Window keys work everywhere (Ctrl+Tab and Ctrl+Shift+Tab step through the analysis
tabs, wrapping round; Ctrl+1 to Ctrl+6 jump to one, counting only the tabs shown;
Ctrl+N, Ctrl+F); panel keys only in their panel
(←/→ switch slide views only in 投影片視角, ↑↓ change slides in 頁面目錄, and A / D / R
toggle the slide list, toggle the materials and restore the layout anywhere in 簡報). Hold
Ctrl for a moment to see each tab's key; in 投影片視角 holding Alt shows where Alt+←
and Alt+→ lead.

**On macOS** every Ctrl shortcut is the same key with ⌘ (⌘N, ⌘F, ⌘1–⌘9, ⌘-wheel
zoom). Stepping through tabs uses the Control key itself (⌃Tab / ⌃⇧Tab), since ⌘Tab
switches applications. Back and forward are ⌘[ and ⌘], and the next / previous match is ⌘G / ⇧⌘G
instead of F3. Tooltips and menus show the keys the way the running platform writes
them.

Each row reads like a catalogue card: the title; then where and when it was published
(MICCAI 2026), its citation count, its type, how far its analysis got and whether the
PDF is missing; then its authors.

| Tag | Meaning |
|---|---|
| 已分析 | deep dive, 承先 (what its references do) and 啟後 (later work) all exist |
| 缺 承先·啟後 | what is still missing, by name |
| 未分析 | none of it yet |
| 缺 PDF | not downloaded yet; **缺 PDF(找不到,右鍵補)** once every source was tried |

Above the list, **分析:完整 · 部分 · 未分析 · 缺 PDF** counts them, and **分析未完成的 N
篇** runs `analyze --list` for the list on screen, one paper at a time unless
分析排程 says otherwise (清單分析一次處理, 1–3), with its
progress on the same line; press it again to stop. Long AI work runs one job at a
time: pressed while a 深入分析 or survey is running, it waits as 排隊中 (the button
reads 取消排隊) and starts by itself when that ends. The window does not close
while such work runs; if a crash or power cut ends it anyway, the next start says
which work was left unfinished (上次未完成). Nothing restarts by itself: press it
again and it carries on from the steps already finished. Each job in the tray names
its paper or list; **前往** goes there while it runs or waits, so you can read
another paper meanwhile, and after a failure it returns to where the work was asked
for. A window left in the background for five minutes stops its routine checks
(workspace changes, the nightly result, updates, reading position, figures) and
catches up once when it is brought forward; running work is never paused. If some papers could not be
finished, **重試未完成的** in the activity notice tries only their failed steps again. Rows update as papers finish, and
whatever was finished stays. Right-click a row for **分析這篇**, or for **補 PDF** by
pasting a URL or choosing a file you downloaded through the library; the paper is
analysed as soon as the PDF is in.

**清單綜覽**, next to it, reads the whole list as one field rather than as forty
separate papers: how the field got here (its phases, and the papers that turned
it), the lines of work running through the list with their representatives and how
far each has got, a table of the datasets and who uses them, current progress, the
challenges (data, method, evaluation, clinical use) with the papers that name them,
five to eight open problems written as concrete research topics (the problem, why it
is feasible now, the expected contribution, the risk), and a reading order for
someone new to the field. It is one model call over a digest of every paper's deep
dive — its conclusion, its 前導導讀 account of the field and its gap, its core idea,
evidence and limits, and what later work did with it — so it is only as good as the
dives under it, and it says how many papers it had to read from the abstract alone.
It is stored per list, can be edited like a note, and a hand-edited survey is not
replaced without asking. `survey <list>` writes it from the command line.

The dropdown at the end of that row re-sorts what is on screen. It starts on
**最近開啟**: the papers you last opened come first, newest first, so returning to a
list puts you back among what you were reading. The menu lists the sorts in order
of importance, and that order also settles ties: papers the chosen sort cannot tell
apart are ordered by 最近開啟, then venue, newest first, citations, dependents, read,
type and analysis state, and finally by the list's own order. **自訂順序**, last in
the menu, is that own order alone (the import order until you change it) and the
only sort where dragging a paper moves it; the order you drag is what 自訂順序
shows next time and what **下一篇** follows.
The other sorts: by citations, by date
either way (year, and the month from the arXiv id within a year), grouped by venue
(MICCAI, IPCAI, IJCARS, MedIA, TMI … then other venues, preprints last), grouped by
paper type, unanalysed first, by how many queued papers depend on it, by when you last
marked it read, by title, by when the nightly run recommended it (**每晚推薦 新 → 舊**),
or by when its explanation was written (**講解完成 新 → 舊**). A bar under the list's
blurb names the nightly run's latest paper with a link that opens it, a link to the
recommendation history (that sort, with search and filters cleared), and how many
explanations were finished in the last 24 hours with a link to the second sort. A
recommended paper carries a `今日推薦` or `12/4 推薦` tag in every sort. When the
run's latest paper is in another list the bar opens it there; when it is in no
list (a companion reference pulled forward from the ranked queue) the bar says so,
because no page of the app can open it. It applies to a reading list as much as to the queue — a colleague's
bibliography is usually in citation order by accident, and "oldest first" is how you
read a lineage. Two things deliberately do not move: the number on each row stays the
paper's place in the queue or the list, so sorting is a way to look at that order
rather than to renumber it, and **下一篇** still follows the underlying order. The
choice is remembered between launches.

**Code and data.** The line under a paper's title links what it released: 程式碼
MECLabTUDA/SASVi ★17, 模型, 資料集, 專案頁. A repository GitHub does not have is
marked (repo 尚未公開) — usually code a camera-ready paper promised and nobody has
pushed yet, which is worth knowing before planning to compare against it. A
repository found only by searching GitHub for the paper's name says
(搜尋到,未經論文確認). **文中提到的連結** lists the rest: tools and datasets the paper
used, and models other people tied to it on Hugging Face. The first time a paper is
opened the lookup runs in the background, and again once its PDF has arrived.

Right-click any row to act on it without opening it: **從佇列移除** / **從這個清單移除**,
**插到佇列最前面**, **置頂**, and marking it read or unread.

In a list, **編輯閱讀理由與 #標籤…** rewrites why the paper is on it; the import's
first draft is only a start. The note shows at the end of the row's tags as
**理由：…**, with the whole note in the row's tooltip, and each `#tag` shows as its
own tag: type `#tag` into the search box to see only those papers, which keeps
several reading lines apart inside one list. A bibliography import keeps each
citation line as the note; one that only repeats the title is not shown. Clearing
the note removes it.

The tag a list is sorted by comes first on every row (after 置頂), so the sorted
column reads straight down: venue for the venue and date sorts, cites, type,
analysis state, 依賴, 已讀, and for 最近開啟 how long ago the paper was opened
(**3 小時前開過**). The other tags keep one fixed order behind it.

A paper counts as read only when you say so: **標記已讀** in the reader, or the
right-click menu. Opening one is not reading it, so 只看未讀, 讀過的 and the
最近標記已讀 sort all ignore it; in a list an opened paper is tagged 開過, and in the
queue one the nightly job handed you is tagged 已送出.

**Its pages on the web.** A venue tag ending in ↗ opens the paper's own page in the
browser (the publisher via DOI, OpenReview, the conference site, arXiv, or where the
PDF came from); right-click → 開啟網頁 lists every known page plus a Google Scholar
search by title. The reader shows the same links under the title. An ICML 2015–2021
paper whose proceedings page has supplementary material also gets a 補充材料 link to
it; the supplement is opened on the web, not downloaded or synchronized.

**Ticking rows.** The box at the left of every row ticks it, and the bar above the
list acts on everything ticked on screen: 全選, 清除勾選, 置頂 / 取消置頂, 標記已讀 /
未讀, 分析 (analyse just those), 從清單移除 (one confirmation for all of them), and
帶出門, which builds the phone page from the ticked papers across every list. Ticks
are remembered between launches. Clicks on the tick box or the 置頂 box never open the
paper, however fast they come; click anywhere else on the row to open it.

With the list holding the keys, a plain key acts on the highlighted row and Shift
acts on every ticked row: **A** ticks, **Ctrl+A** ticks everything shown,
**Ctrl+Shift+A** clears the ticks, **T** / **Shift+T** pin or unpin, **M** / **Shift+M**
mark read or unread (all on, or all off when every ticked row already is), and
**Delete** removes the ticked papers from the list after one confirmation. The bar's
buttons show their key on hover. Coming back to the window gives the keys back to
the list when they were left on a button or a notice.

**置頂** holds papers above the rest whatever the sort, each queue and list keeping its
own. The 置頂 box at the right end of every row turns it on and off, or tick several
and press 置頂. Pins live in their own table, so the nightly re-rank leaves them be.
Pinned papers can be dragged into any order among themselves, in any sort and
without 自訂順序; that order is kept per list on this computer and never rewrites the
list or its pins.

In a reading list the filters are 只看未讀, 讀過的, 未分析完, 缺 PDF and 已有原文;
oral / spotlight, 原理型 and 地基 come from the conference crawl and only appear in the
main queue.

**＋ 新增 → 加入論文到這份清單…**, beside the list switcher,
adds one — in a list it takes a pasted citation or a bare title and resolves it the way
an import does; in the main queue it searches all 63,000 crawled papers, since the main
queue is the three conferences and nothing else, and puts the one you pick at the front.

**Dragging a PDF onto the window** adds it to the open list. The same dialog opens
with the title read from the file's first page (its arXiv id when it prints one, and
its DOI for the lookup); correct it if it is wrong, then **加入**. The paper is then
read from that file rather than downloaded again. Several files open one dialog each.
A paper already in the list keeps the PDF it has, so its notes do not move. With the
main queue showing, the window asks you to switch to a list first. `paperfact app
paper.pdf` does the same from a terminal, or from an "open with" association. If a
reader is already open, the file goes to that window. On macOS the app also accepts
PDFs that Finder hands to the running app. The installers don't register Paperfact
as a PDF handler yet.

Removing never deletes: a queue paper is marked skipped so the row keeps whether and
when you read it, and a list paper leaves the corpus row, its notes and its deep dive
alone. Adding it again brings it back.

A paper you put there by hand is marked `manual`, and a reference pulled forward from
the lineage block is marked `companion`. The nightly rebuild deletes and regenerates the
pending queue, so those two roles are exempt from both the delete and the re-rank —
without that a hand-picked paper vanished overnight, and "move to the front" silently
undid itself by morning.

地基 is the one view the corpus builds for itself: papers that other queued papers
are known to cite, ordered by how many. It is a curriculum derived from the
reference graph rather than from anyone's opinion, and it agrees with the hand-written
canon list far more often than not — the top eight are all on it. It also found one
the list had missed, InstructGPT, which 44 queued papers build on.

**The reading desk.** The paper on the left, rendered as the PDF it actually is.
Drag across it to select a passage and four things are offered where you selected:
**複製**, **翻譯**, **寫筆記**, **問這段**. Double-click takes a word; Ctrl+wheel zooms about the pointer, continuously, starting
from whatever fit-to-width had chosen.
**問這段** does not ask a fixed question: it switches to 問 AI with the passage
waiting above the box, so the question is yours (the seed buttons apply to it too),
and an empty box asks what the passage is saying. **寫筆記** is the same without a
model in the loop.

Selection is built rather than inherited. `QPdfView` renders and scrolls well and
exposes no way to select text — no `selectedText`, no hit test, not even a
widget-to-page mapping — so a transparent overlay converts the drag into page
coordinates, asks PyMuPDF which words lie between the two points, and draws the
highlight itself. The overlay lays the pages out as `QPdfView` does, page by page:
in FitToWidth each page is scaled to the viewport on its own, so a paper that mixes
portrait pages with landscape table pages has a different scale per page (one
document-wide scale, which this used to take from the scrollbars, was right only when
every page was the same size). Text set at an angle is not selectable: a preprint's
diagonal "ARTICLE IN PRESS" stamp covered the middle of every page and came first in
reading order, so any drag starting over it began at the top of the page. Each end of
a drag takes the word whose box is nearest the pointer, not whose centre is, and the
passage runs between them in reading order, so dragging backwards or across into the
next column selects what it looks like it selects.

**翻譯** answers in about a second from Google Translate (the keyless endpoint browser
extensions use), which is what a glance at a sentence wants. Google renders terms
literally — *phase recognition* comes back as 相位識別 — so the panel offers **用 AI
精譯**, which goes through the model backend and keeps technical terms in English, in
five to fifteen seconds. If Google does not answer, the model takes over without being
asked. The shared web reader uses its host-provided AI capability: an artifact may not
call outside hosts. **寫筆記** opens the notes
tab with the passage quoted in the composer, so a note is about something rather than
about the paper in general. One note holds one passage: choosing another passage saves
a draft you had written under the last one and starts fresh, or replaces a quote you
had not written anything under yet — and it is the same overlay that puts the selection back
when a card is clicked later.

On the right, six tabs:

**How the reading views look.** 深度講解, 筆記 and 問 AI are typeset like a paper:
formulas are written in LaTeX and drawn by KaTeX, an algorithm is a numbered box
with its title (Algorithm 1 · …) and keywords in bold, a mechanism is a drawn
Mermaid flowchart, code is highlighted by language and tables are ruled. Dives
written before this used Unicode maths and box-drawing diagrams; those still
show, with Chinese inside a diagram held to two columns so its borders meet.
`dive-ahead --paper ID --rewrite` rewrites one in the new form. A diagram the
model got wrong shows its source instead of an error. The pocket page and share
pages typeset the same way.

**深入分析** sits at the right end of the tab bar: a violet button, and beside it
which parts exist (講解 · 承先 · 啟後, ✓ when done, … while running, ✗ when a step
failed, with the reason in the tooltip). One press makes everything the paper is
missing: the PDF, the deep dive and close reading, the marked passages and the 核心論點
cards made from them (see 筆記), the reading of every reference (承先) and the field's
later work with the 研究脈絡 (啟後). The explanation and the citations run side by
side, so it takes three to six minutes, and each tab redraws itself as its part
lands; the 研究脈絡 is written last, from the deep dive and the verdicts together.

A part counts as done only when it covers the paper. 承先 needs answers for at least
80% of the references it asked about: a reply that stops early is followed by one
short request for the rest, and a fragment is kept but leaves 承先 unfinished, so the
button stays and a second press completes it. 啟後 needs its 研究脈絡 — or the finding
that nothing was judged to write one from, which the 脈絡 tab then says instead of
offering a button that would do nothing. A step that failed shows the reason there
and in the chip's tooltip. The nightly job does the same for the
next papers in reading order, so most papers arrive complete; the button is for the
one you jumped to. 簡報 is separate and made only on request.

**分析排程** (top bar) sets that nightly job: every night, every two days, weekly,
or only when you press the button; how many papers from the main queue and from the
reading lists (0–20 each, 4 and 3 by default); whether the window tells you when
they are done; and whether the open app also analyses the next three in the
background (off by default, since it spends model calls while you read); and how
many papers a list or selection analysis works on at once (1 by default, up to 3:
each runs its own AI program, so more is faster but heavier). The dialog
says in one line what will happen next ("今晚 00:00 會分析主佇列接下來 4 篇、清單裡
3 篇"). When a run finishes, a violet strip above the page names the papers
("已深入分析 3 篇，可以讀了：《…》"), once per run, with **開始讀** to open the
first and **知道了** to dismiss it; the taskbar button flashes if the window is in
the background.

Every button that starts AI work has the same look: violet, with a four-pointed
spark, filled for the one action a view is waiting on and outlined otherwise
(問這一頁, the 問 AI questions, 分析／補上標註, AI 挑選原文重點, 用 AI 精譯, 產生此版本,
AI 改寫這頁, 清單綜覽, 分析). Its tooltip says it uses AI. Everything else in the
window — navigation, ticking, pinning — stays blue or grey.

- **深度講解** — the deep dive. These are made ahead rather than only for the
  paper delivered tonight: reading is not one-a-day in practice, since the queue gets
  jumped around and lineage gets followed backwards, so the reader keeps the next few
  unread papers analysed and tops the buffer up in the background whenever a paper is
  opened or marked read. The paper on screen is not started on its own — a paper
  opened for a glance should not spend a model call — so an unexplained one says so
  and offers 深入分析. Ten fixed sections, in order: 一句話結論 ·
  **前導導讀** · 核心洞見 · 方法 · **機制圖解** · 證據 · **該看哪三張圖** · 限制與反駁 ·
  血緣位置 · 三個討論問題. 前導導讀 is the longest: the introduction, background and
  related work are where a paper tells its story — the state of the field, how the
  authors frame the gap, whom they build on and whom they argue against — and a
  summary loses exactly that. It walks those sections in the paper's own order, in
  five parts: 研究當下的狀態, 作者的論證怎麼推進 (paragraph by paragraph, with short
  quotes), 相關研究的地圖, 缺口、主張與貢獻 (each claimed contribution against the
  experiment that tests it), and 讀前導章節時該帶著的問題. The rest stay brief.

  Under the dive, **逐節精讀** takes every section after the front matter at the same
  depth, in the paper's own order and numbering (`3 Method`, `4.2 Ablation`): each
  design and why it was chosen over the alternative, the equations with every symbol
  explained, the datasets, metrics and baselines as tables, and for each experiment
  the question it answers, the rows that matter copied from the paper as a Markdown
  table, and what the gap does and does not show. Where it discusses a figure or
  table, the paper's own rendering of it (the one in 圖表) appears right there, with
  its caption, and the text says what to check in it. The model reads the text and
  the captions, not the images, so it is told to describe a figure only as the paper
  does and never to guess its form or colours. It is a second model
  call (`close-read`), because a dive twice as long is where a model starts to
  compress the end; a paper counts as 講解 on the list only once both exist, so
  **分析未完成的** fills it in for papers explained before it existed.
  機制圖解 is a drawn flowchart of the mechanism with the block this
  paper actually changes marked ★, and 該看哪三張圖 points at exhibits by number, which
  the 圖表 tab then shows. The briefing pack lists the paper's figure and table
  captions separately from the full text for exactly that reason: an explanation that
  says "the ablation shows" without naming Table 3 cannot be checked.
  `dive-ahead --rewrite` moves an existing shelf of dives onto this specification.
  It goes in queue order, not by how old the dive is, because the papers about to be
  read are the ones that benefit; a `spec` column on each dive records which version
  wrote it, so repeated runs walk forward instead of redoing the front every time.
  `--jobs N` writes N at once, since each dive is spent waiting on a model. The
  reader also does this on its own: when the papers near the front are all explained,
  its idle background pass upgrades older dives instead, and the nightly job does six
  more, so a spec change reaches the reading without anyone running a marathon. To do
  the whole shelf at once instead, `scripts\catch-up-dives.ps1` drives it in
  batches — reading lists first, then the queue, then rewrites, which is the order of
  how much is missing. Start it detached, since a hundred dives is hours:

  ```powershell
  Start-Process powershell -WindowStyle Hidden -ArgumentList `
    '-ExecutionPolicy','Bypass','-File','scripts\catch-up-dives.ps1'
  Get-Content data\catch-up.log -Tail 5      # progress
  ```
- **筆記** — one card per note, newest first. A note started from a selection stores
  where it was written as well as what it says, so the quote on the card is a link
  back: clicking it scrolls the PDF to that passage and highlights it again. The
  anchor is the word order within a page, which is the cheapest thing that survives a
  restart — the file on disk does not change, so word 412 on page 3 is the same word
  tomorrow. A card is shut by default and shows only its headline — the question,
  for an answer kept from 問 AI; the first line, for a note written by hand —
  with the date, page and the passage link. Click the headline to open it: the note
  is rendered as the answer was (tables, lists, code), with 編輯 and 刪除. 編輯 opens
  a Markdown editor with three views, 編輯 / 分割 / 預覽; 分割 puts the source and the
  rendered note side by side, scrolling together, and the view chosen is remembered.
  Half the notes are answers worth rewriting in your own words once understood.
  **AI 論點** cards are the three to five claims the paper stands on, picked by the
  AI from its marked passages (原文重點) after 深入分析: each card's headline is the
  claim in one sentence, its body says what supports it in the paper, why it is
  central and where it stops holding, and its passage link lands on the sentence in
  the PDF. Only verified highlights can be picked, so every card points at text that
  is really there. **AI 整理核心論點** in the 筆記 tab makes them for a paper analysed
  before this existed, or remakes them; a card you have edited is kept.
- **Source links in 深度講解.** While you scroll the explanation, the original on the
  left shows what the paragraph at the reading line rests on: a sentence the
  explanation quotes word for word is tinted and underlined in the PDF, and a
  close-reading section moves the PDF to that section's heading. The original is
  scrolled only when the passage is not already in view. Paragraphs and headings
  that have a place in the paper carry a thin rule on their left (accent-coloured for
  the one currently shown); clicking one leads to its passage. **原文跟隨講解**, under
  the PDF toolbar's more-tools button, switches the following off; a click still
  leads there. The links are computed, not generated: quotes of four or more English
  words and section names the close reading kept in English are looked up in the
  PDF's text, with no model call and nothing stored. A quote the paper does not
  contain gets no link, which is itself a signal to check that sentence. On 60 real
  explanations, 529 of 726 quoted passages (73%) and 161 of 223 close-reading
  sections (72%) were placed; section titles the explanation translated are not.
  A paragraph with no quote of its own is still placed: when it names a figure,
  table or section (`Figure 3`, `Table 2`, `Section 5.1`, 圖 3) the PDF goes to
  that caption or heading, and otherwise to the passage sharing most of its
  distinctive English terms and figures. That last kind is a likeness, not the
  paper's words, and is shown differently: a dotted rule beside the paragraph and
  a tint without underline in the PDF. It needs at least four shared terms that
  most of the paper does not use; an opinion the paper has no words for gets no
  link. With these, 57% of all paragraphs across the same 60 explanations have a
  place (529 quotes, 1,563 pointers, 1,640 likenesses) and every one of the 60 has
  links. A pill at the bottom right of the explanation says how many paragraphs
  can be compared, or that none can; hovering a marked paragraph says which kind
  of link it has.
  Only the typeset view follows; the plain fallback view does not.
  **問 AI** is linked the same way: each paragraph of an answer is placed by its
  quote, by the figure, table or section it names, or by likeness, and a page the
  answer cites (`原文 p.8`, `第 8 頁`) is where the likeness is looked for, or the
  place itself when the paragraph shares too little with that page. A question
  asked about a selected passage (問這段) leads back to that selection. Scrolling
  the answers moves the original only while 問 AI is the tab on screen. On the 100
  stored answers of one workspace, 99 have at least one link and 47% of their
  paragraphs have a place. 脈絡 and 筆記 are not linked this way yet.
- **問 AI** — questions answered from the paper's own extracted text through the
  AI profile chosen in settings, including CLI, vendor APIs or local models.
  **問這一頁** in the PDF toolbar narrows that to the page on screen; a question asked
  from a selection records that passage, so **＋ 存成筆記** under an answer makes a
  card that leads back there too. Each question and its answer is one card, the
  question as its header and the passage it was about beneath it. The conversation
  is stored with the paper (the `chat` table), so closing the window loses nothing;
  **刪除這組問答** removes one exchange, and a note kept from it stays. Which answers
  are worth keeping is a judgement, so it is a button rather than something that
  happens to every answer.

  **精要** (on by default, remembered) answers one question at a time: a one- or
  two-sentence conclusion, three to five supporting points each ending in its page or
  figure, and an 不確定 line only when the paper leaves it open, in about 250
  characters. Earlier turns are left out so the answer cannot drift toward them; a
  question that is really several gets the first answered and the rest listed under
  也可以問. A question asking for an explanation (講解, 解釋, 說明 or "explain") is
  answered in full even with 精要 on; the button itself stays as set. **接續上一題** brings the last exchange back for one follow-up and turns
  itself off after sending. With 精要 off, answers are full and see the last six turns,
  as before.

  **★ 關鍵筆記** under an answer asks the same AI to condense that exchange into a card:
  a one-line claim, up to three supporting points with their pages, and a blank
  **我的理解** line. The card opens in the note editor; nothing is saved until 儲存.
  The question stays as the quote line, so the note leads back to where it was asked.
  In 筆記 a key note is marked ★ 關鍵 and headed by its claim. Slides take key notes
  first as the deck's main points, label hand-written notes 讀者筆記 and answers kept
  with ＋ 存成筆記 as 問答摘錄 (AI text, not the reader's observation).
- **脈絡** reads as summary first, then detail, and places the paper in its field
  rather than in this corpus. The corpus is three ML conferences plus the lists
  imported by hand, so a lineage drawn inside it showed Cataract-1K one ancestor out of
  forty references and five descendants out of forty-seven.

  **研究脈絡** is a few sentences of before-and-after — what the problem was stuck on,
  what this paper rests on, what it added, what later work did with it, what is still
  open — and **接下來必讀**, the handful of papers backwards (承先) and forwards (啟後)
  that matter most, in reading order, title and reason only. Both are one model call
  over the two lists below, stored per paper and editable.

  The switch at the right of that row, **全域 / 作者團隊**, narrows both lists to
  the paper's own team: the earlier and later work that shares an author or a research
  institution with it. Authors and institutions come from OpenAlex by their ids, so a
  shared surname is not a match; each kept card says why (**同作者：…**, **同機構：…**),
  and a line under the switch counts how many works OpenAlex could identify. The
  first switch looks them up in the background (a few seconds per list, then cached);
  全域 is the default. The map view is not filtered.

  Below it, one switch between two itemised lists, each sortable:

  - **參考文獻** — every entry in the publisher's reference list, with what this paper
    uses it for (與原文的關係), read from the sentence that cites it. What the paper
    builds on is the top of this list when sorted by verdict, not a separate list. A
    dataset paper's citation of its own data deposit is left out. Crossref supplies
    the numbering the paper itself prints, so `[17]` is looked up rather than guessed;
    a card whose verdict rests on the title alone says so. Papers with no analysis yet
    still show their in-corpus references from Semantic Scholar's graph, labelled as
    not read from the text.
  - **後續研究** — every work that cites it, from OpenAlex (~250M works) and Semantic
    Scholar merged by DOI or title: on Cataract-1K the first found 27 and the second
    47. S2 contributes what OpenAlex lacks — abstracts it withholds for some
    publishers, and the sentence in the later paper that cites this one — and each
    work is judged from that sentence first, then its abstract: what it does with
    this paper, and whether that is worth reading. "Nobody cites it yet" is recorded
    as an answer, distinct from "never asked".

  Every item has **開啟** when the paper is already here, **插到最前面** when it is
  waiting in the main queue (reading Polar Express and clicking once puts
  Preconditioned Spectral Descent at position 1), and **加入清單** with its DOI when it
  is not here. Every verdict and reason has **編輯**; a corrected item is marked, and
  no later run overwrites it. Every line can be selected and copied.

  It all costs model calls — one per paper for the references, one or two for the
  later work, one for the overview — so all of it is stored. **深入分析** (here or
  beside the tabs) runs whatever a paper is missing; **重新查後續研究並更新脈絡** asks
  the field again later; `cites --list` and `followups --list` do a whole list; the
  nightly run does the next papers in reading order. The tab loads only when it is
  opened, since most papers are opened to read.

  Until then the tab says how much is actually known, not just what it can draw:
  "參考文獻 59 篇尚未分析，目前只列出資料庫裡有的 8 篇 · 後續研究尚未查詢（Semantic
  Scholar 記錄被引用 103 次）". Before the analysis, the only references it has are
  the few Semantic Scholar links to papers already in the corpus, and a bare
  "後續研究 0 篇" read as "nobody cites it" when it meant "never asked".

  **條列 | 引用圖** at the top of the tab is one switch with two faces: the lists, or
  a map of the same papers. The lit half is the one showing, and the choice is
  remembered. Both faces, and both sides of the list (參考文獻 / 後續研究, with their
  sort orders beside them), are made once when a paper's tab is opened -- the one
  on screen first, a dozen cards at a time, the rest while idle -- so flipping only
  shows the other one, in about a tenth of a second. It used to rebuild the whole
  tab on every flip: two to four seconds on a paper with 120 later works. On the
  map:

  - references sit to the left of the paper and later work to the right, each in a
    column per year, so the map reads from cause to consequence;
  - a circle's area grows with its citation count, on a log scale so a 90k-cite
    classic does not swallow the rest; inside it are one or two words for the paper
    (the name before the colon, a name-like first word such as `Cataract-1K`, or the
    initials). Its colour is the verdict from the lists. A solid outline means it is
    already here and a dashed one that it is not; a green ring means it has been read;
  - an arrow A → B means B cites A, the way the idea travelled. Arrows to and from
    the paper are faint, because every neighbour has one. The blue ones are the
    citations *among* the neighbours, which show which references form one line of
    work and which later papers build on each other;
  - pointing at a circle opens the same card the lists show: verdict, full title,
    year, venue, citations, 與原文的關係, 這篇在做什麼, 判斷, the sentence that cites it,
    and which other papers on the map it is linked to. Its own arrows light up and
    the rest fade. A click keeps the card open (click the background to let go), and
    its text can be selected. Double-click opens a paper that is already here;
    right-click adds one that is not to the open list (or 延伸閱讀). Drag to pan,
    wheel to zoom, double-click the background to see the whole map again;
  - when a side has more than 30 papers, **顯示** switches between the 30 most
    telling per side (worth-reading verdicts, then papers linked to other
    neighbours, then citations) and all of them.

  Only references the paper's text is seen to cite are drawn. The 參考文獻 list also
  carries entries from Semantic Scholar's reference list that were matched by title
  and never found in the text; some are mismatches (SASVi was offered "Uncle"), and a
  map would draw them as equal circles pointing into the paper. The map says how
  many it left off, and the list still shows them. Before a paper's text has been
  read, the Semantic Scholar entries are all there is, and they are drawn.

  The citations among neighbours come from Semantic Scholar's batch endpoint: each
  neighbour's reference list, a few requests and no model call. They are fetched
  once, with the lists (**深入分析**, or **重新查後續研究並更新脈絡** to refresh); a paper
  analysed before the map existed shows **查彼此引用** instead, and `cite-links` does
  it from the command line. The map says how many neighbours Semantic Scholar could
  not place, since their links are unknown rather than absent.
- **圖表** — every figure and table in the paper, rendered from the PDF with its
  caption, so "Figure 5 shows the ratio diverging around layer 12" can be checked
  without hunting through 44 pages. These are the authors' own graphics, which
  explain the work better than any diagram generated *about* it. Clicking a figure,
  or its **↩ 原文第 N 頁**, puts the PDF on that page with the caption highlighted, so
  the paragraph that discusses it is a scroll away.
  A **跳到** line pinned above the list names every figure and table; pick one to
  scroll straight to it.

Figures are found by their captions, not by `page.get_images()`: most ML figures are
vector drawings with no embedded raster to extract. `figures.py` locates
`Figure N:` / `Table N:` in the text layer and renders the region beside it — above
for a figure, below for a table — bounded by the nearest *prose* block rather than
the nearest block of any kind, because a table's own rows are text blocks and
stopping at those produced two-pixel blanks. The crop then widens to whatever is
actually drawn inside that band, since a plot legend routinely sits outside the
caption's text width and was being clipped off every multi-series chart. Renders are
cached under `data/figures/<paper_id>/`.

Everything lives in `data/papers.db`: the corpus, the queue, your notes, and the
conversation. Nothing goes through a website, which is also why nothing asks for an
approval prompt.

A paper opens with its original text only if the PDF has been downloaded, so
`prefetch` is worth keeping ahead of the queue:

```powershell
.\scripts\dev.ps1 prefetch 30
```

Without it a paper still opens — abstract, metadata, and a link — but the left pane
has nothing to show.

### Reading lists

The nightly queue answers "what should I read next from the field". A reading list
answers a different question — the bibliography of a paper being written, a
colleague's shortlist, a topic to binge — and the reader switches between them from
the dropdown beside the title.

**＋ 新增 → 建立清單…**, beside that dropdown, is the usual way in: name the list, paste the
references, watch the progress line. Import runs as a subprocess rather than a
worker thread — parsing calls the configured AI and every reference needs a Semantic
Scholar lookup, so a 30-entry list runs for minutes — and closing the dialog kills
it, so a half-finished import cannot keep writing to the database behind your back.

The same thing from the command line:

```powershell
.\scripts\dev.ps1 import-list "Quantisation refs" --file refs.txt
```

Paste the references straight out of the PDF, line numbers and page headers and
all. Parsing goes through the selected AI profile, which handles the wrapped lines and
words hyphenated across breaks; each entry is then resolved against Semantic
Scholar for authors, abstract, citations and an arXiv id, so list papers get the
same PDF pane, deep dives, notes and question box as everything else.

Two things are deliberate:

- **List papers live in the same `papers` table but never enter the nightly queue.**
  Most of them are not ICLR/ICML/NeurIPS at all — NAACL, CVPR, JMLR, arXiv-only —
  and `queue.build` is fenced to the three venues so a re-rank cannot pull them in.
- **A list keeps its own read/delivered state**, in `list_papers`, so the nightly
  rebuild leaves it untouched and a paper read in one place is not marked read in
  the other.

Entries that are not papers at all (a GitHub project, say) stay in the list with
whatever the citation said, rather than being dropped for failing to resolve.

**Finding the original.** A citation is resolved against Semantic Scholar first,
then whatever is still missing goes through CVF (for CVPR/ICCV/WACV), arXiv, and
OpenAlex — which indexes ~250M works across every publisher and is the only one of
them that carries a direct link to a legally free copy of a journal paper. That last
one was added after a list of medical-imaging work came back with entries reading
"unknown 0" and no PDF, including a Nature Scientific Data paper whose open-access
PDF was one search away.

Two things about matching are worth knowing, because both were bugs:

- **A failed lookup is not a paper that cannot be found.** Semantic Scholar answers
  429 and arXiv answers 406 whenever either is busy, and the import that hit one
  wrote a row with no PDF and never looked again. `resolve-missing` re-runs the whole
  chain over anything still unreachable, and the nightly job calls it, so a paper
  lost to a throttled minute turns up the next night.
- **A bibliography paraphrases titles.** "CSMAE: Cataract Surgery Masked Autoencoder"
  is filed as "CSMAE: Cataract Surgical Masked Autoencoder (MAE) Based Pre-Training",
  and exact-title matching will never find it. A candidate is accepted when the method
  name before the colon matches and the rest overlaps, or when almost every
  significant word does. The thresholds are deliberately high, and short entries are
  refused outright: "llama.cpp" is two words, both of which appear in a real paper
  called "llama-roofline: a portable memory-bandwidth roofline for llama.cpp", and the
  first version of this rule happily renamed the row to that.

**An imported list prepares itself.** Switching to one starts a background pass that
runs 深入分析 on the next unread papers it is missing (`analyze --ahead 3 --list`),
and its first step downloads and extracts the PDF — so the original, the explanation
and the citations arrive together rather than on first open. The nightly job then
does three more a night across every list (the 閱讀清單 count in 分析排程), so a
list imported today is ready without anyone asking.
For one you want ready now, `scripts\catch-up-dives.ps1` does the lists before
anything else.

### Reading on a phone, and reading together

Each row on the queue screen has a tick box on its left. Ticking one brings up the
batch actions (置頂, 標記已讀, 分析, 從清單移除 and the rest), and **帶出門** in the
toolbar builds one page out of whatever is ticked. What goes out is a selection, not
the queue: an hour on a train is two or three papers, and every paper in the page is
a PDF that has to travel. The selection is kept in `data/pocket/marked.json`, so
ticking three on Friday and rebuilding on Monday is the same errand.

Building only writes `data/pocket/`. Publishing belongs to a Claude session — one
sentence, "發佈口袋頁" — because an artifact is published with the user's own
credentials and this app never calls a model or an HTTP API on their behalf. The
address does not change: every publish replaces the same page, so the phone needs
the link once and never again. The dialog keeps it (`pocket.url` in `kv`).

The page carries everything the desktop reader holds for those papers: the paper's
own PDF in a built-in viewer (原文); the deep dive followed by its 逐節精讀, with the
paper's own figures and tables set where the text discusses them and a tap opening
each one full size (講解); the citation analysis with the research context at its
head (引用, as at the desk); the slide decks made for the paper (簡報), each as a
text outline with its figures and speaker notes, plus **開啟排版好的簡報** for the
slides as laid out, to read on the way and not to edit, since a deck edited in two
places is two decks; and the notes (筆記). When any of the papers belongs to a list
with a 清單綜覽, **綜覽** in the top bar opens it, one per list. Rebuild the page
after analysing or making slides, and it carries the new parts.

The same page is how other people read with you. Share it from the artifact's Share
menu — as **Contributor** for people who should write notes, Viewer for people who
only read — and they get the reader with nothing to install: the PDF, selection →
translate / explain / note, the analysis, and every note anyone has written, which
appears for everyone as it is written. Each note shows who wrote it; only its author
(and the page's owner) can delete it. In the Claude Artifact host, questions run on
the asker's own account. A custom Paperfact host supplies its own session and billing. A viewer who cannot write is told
so, rather than having notes quietly kept in one browser.

The page carried the extracted text for a while instead. Extraction is how the
pipeline reads a paper, not how a person should: a two-column surgical paper came out
with captions adrift from their figures and table cells as one-word paragraphs. The
PDF has neither problem, because it is the document.

The same page from a terminal, for a selection that is easier to express as ids:

```powershell
.\.venv\Scripts\python.exe scripts/build_pocket_reader.py ref:abc ref:def
.\.venv\Scripts\python.exe scripts/build_pocket_reader.py   # whatever is ticked
# then publish data/pocket/index.html as an Artifact, with data/pocket/files.json
# as its supporting files, declaring capabilities db, user and sample
```

On macOS/Linux, use `.venv/bin/python scripts/build_pocket_reader.py` with
the same paper IDs. These are Python helper scripts, not CLI subcommands.

`paper_daily/pocket.py` holds the building; the script and the dialog are two ways
into it.

In the research context, a work that is also in the page is a jump to it; anything
else links to its DOI. The page cannot add to a reading list — that needs papers.db —
so it says what to read and the desk does the adding.

The citation tab is the same analysis `cites.py` writes, in either of the desktop
pane's two orders — verdict first, or the paper's own reference numbering for
following a superscript you just met. Entries judged 略過 are dimmed rather than
hidden, because the point of the tab is that the list is complete.

Selecting a passage offers three things: translate it, ask about it, or write a note
against it — the page carries the `sample` capability, so the question goes to the host's AI
with that passage, its page number and the paper's identity attached, and the answer
is kept as a note too. The 筆記 tab also takes a question about the whole paper: the
page extracts the PDF's text with pdf.js, so no copy of it has to travel, and the
answer becomes a shared note like any other.

A note written against a selection — here or at the desk — has **↩ 回原文**, which
opens the PDF on its page and highlights the passage. Notes remember the words, not
pdf.js's span numbers, because pdf.js and PyMuPDF never split a page into the same
runs; the passage is found again by comparing text with whitespace and hyphens
removed, which survives a line broken as `contribu-` / `tions`. A figure opened from
the deep dive offers the same jump, to its caption.
Notes live in the artifact's own store, which survives a republish and follows you
between devices; anyone the page is shared with as a contributor writes to the same
store, so each note records the id of whoever wrote it and resolves the name at
render time (names are per-viewer and go stale, so only the id is stored). Notes
written at the desk travel too, but read-only: `papers.db` is not reachable from a
phone, so the desktop reader stays their owner.

They come back with `/paper-pull-notes` in Claude Code, which reads the store and
runs `scripts/import_pocket_notes.py`. Each note is filed against its paper with its
page, its kind (note or question) and a `[共享]` stamp, and its quote is matched
against the PDF's words to compute the desktop's own anchor — so a note a colleague
wrote on their phone is a card at the desk that jumps to the passage. Only a Claude
session can read that store, so the pull is a command rather than a cron job.
Pulling twice files nothing new.

### What the viewer does, and why it is built that way

pdf.js is vendored into `data/pocket/lib/` rather than loaded from a CDN, because a
published artifact serves its own files and a cross-origin worker is the one thing
its CSP does not clearly allow. The PDFs are re-encoded on the way out: a surgical
paper is mostly photographs at print resolution, so one of them is 27 MB, and
`rewrite_images` at screen density brings the list from 77 MB to 16 MB without
touching the text layer that selection depends on.

It shows **one page at a time**, which looks like a limitation and is not. The
artifact viewer sizes its frame to the content, so inside the page nothing can tell
which part of it the reader is looking at: every page reports itself as on screen at
once. A continuous view there means rendering all 44 pages of Cataract-LMM at retina
density, which is a gigabyte of canvas on a phone. One page is bounded whatever the
host does with the frame, and each paper remembers the page it was left on.

Selecting any run of text raises 翻譯 / 講解 / 筆記 — the phone equivalent of dragging
over a line at the desk. 譯 in the header does the whole page, for when a selection
is more trouble than it is worth. Three of the fifteen papers have no reachable PDF
(Elsevier, IEEE, and one with no DOI at all); those say so and keep their abstract.

The published page (currently Cataract-1K and Cataract-LMM) lives at
<https://claude.ai/artifact/5bCVGZY6W3u7PNtkQ3XRMa>; republishing the same file path
updates it in place, so the link survives a rebuild. It is private until shared.

### Sharing a reading with someone else

The phone page is for the person reading; it carries the PDF. A page for someone who
has *not* read the papers is a different thing, so it is a separate command. It
carries no PDF, only what the reading produced: your notes in the order of the paper,
the deep dives, the figures, the lineage and what each reference is doing, and — for
two or more papers — a side-by-side.

```powershell
.\scripts\dev.ps1 share draft ref:cataract1kdatasetfordeep ref:4240f929464ce28cde40bc60 --slug cataract-1k-lmm --compare
# edit data\share\cataract-1k-lmm\draft.md
.\scripts\dev.ps1 share build cataract-1k-lmm
```

It is two steps with a person in between. `draft` writes plain Markdown, once: run
it again and it writes `draft.new.md` beside your edited copy instead of over it,
because once a draft is edited the database is no longer its source of truth. Quotes
and figures are written out in full, so any editor can change the draft and nothing
is re-resolved at build time. Places for your own words — the one-line conclusion,
extra comparison rows — are HTML comments, so an unedited draft still builds into a
page that reads cleanly.

A note's quoted passage comes from the desktop note itself (selection notes and kept
answers quote what they were written against), and notes are ordered by page.
`--compare` is one `llm.complete` call over the two dives and abstracts; the page
labels that section as written by AI from the dives, not checked line by line.

`build` renders the Markdown in the browser with marked.js, so the draft stays the
only source. Figures are re-encoded as JPEG where that more than halves them; charts
stay PNG. The Cataract-1K / Cataract-LMM page is at
<https://claude.ai/artifact/64wyRtFrwXh7TXAganS8tf>, private until shared from the
page's Share menu. Both papers are Scientific Data (CC BY 4.0), which is what makes
carrying their figures straightforward; check the licence before sharing others.

### The web reader

There is also an Artifact version of the same reader, for reading on a phone or
another machine. It needs `sync-queue` and `reader-doc` to push data to it, and is
optional; the desktop app is the primary interface.


## Read a saved list report and its originals (v0.5 source)

Open the list overview dialog and choose **Report & sources**. When a saved
source-aware report exists, the dialog selects it initially unless you have already
chosen a tab, are editing, or have an overview job running/queued. **Editable overview** retains the earlier manually editable summary;
editing it does not change or reuse the saved report's quotation ledger.

- Read each statement with its retained quotations. Missing passages and unavailable
  originals are explicit. Source inventory describes recorded source versions,
  not a count of PDFs freshly verified on this device.
- Choose **Open original** below a quotation. A worker verifies the exact captured
  PDF and saved locations, then opens its page beside the report. The current paper
  reader and drafts stay unchanged. Use the page control and draggable divider to
  inspect the original; copy the retained quotation from the text pane.
- **Cancel** stops a pending read/inspection without changing research. **Refresh**
  retries after missing bytes or a changed report. Repeated activation cannot queue
  duplicate work. Closing cancels and drains the admitted worker.
- If an updated report awaits its bytes, the retained applied version is marked
  explicitly. A changed list/workspace/database suppresses late delivery.

Report integrity and quotation positions do not establish that a scientific claim
is supported. Inspection does not invoke AI, download originals, activate a primary
PDF or modify research. This source implementation has native/local Windows Qt
fixture evidence; installed Mac and physical-device acceptance remain open.


### Keep saved reports when preparing a synchronized workspace

The existing **Prepare a workspace copy** flow now lists **Saved source-aware
reports** in its coverage preview. Current local reports receive fresh native
list/paper/original associations in the separate prepared copy. Previous local
versions stay in its private history, and the independent backup includes their
exact retained original bytes. The source workspace and open drafts stay here.

A report with explicitly unavailable originals remains readable with that state;
old archived PDF bytes do not silently become current source grants. A damaged
required original stops preparation before any copy or backup is published.
Review/open/adopt the prepared copy and connect it explicitly. Preparing it does
not issue service credentials, connect, upload, enable automatic sync or switch the
current reader. Installed-device and hosted acceptance still apply.

### Which research goal did this report use?

The saved **Report & sources** reader shows **Research goal for this report**.
It is the goal captured when that report was produced. Editing the list's current
goal does not rewrite the saved report. Generate a new version to use a new goal.

An older report that did not record its goal says so; Paperfact does not guess
its purpose from your current settings. Goal text is displayed literally and
travels with the report through supported packages/sync. It is research intent,
not evidence that a scientific statement is supported.

In current development source, the existing survey command includes the list's
captured goal. Structured source-aware generation/persistence remains an internal
worker API pending desktop/CLI/MCP dispatch and completed-result recovery.

### Generate a list report with original sources

Open **Report & sources**, then **Generate with sources**. The app uses your
Survey AI selection and shows progress through its existing activity panel.
A saved report requires confirmation before regeneration. Previous versions and
the editable overview remain separate.

You may close the dialog while the queued/background job runs. Use the activity
result to reopen it after completion. Report reading finishes its startup setup
before capturing a snapshot; a version change can trigger one fresh read, then
stops if changes continue. It never relaxes source checks or calls AI on refresh.

A completed result that cannot safely publish is retained privately. The activity
details include its request ID; the CLI's `survey LIST --retained REQUEST` reads
its full scientific data without AI. In current source, **Completed AI results**
loads this list's completed reports in the background. Choose a captured time/model
entry to read its goal, statements and quotations, including results that could
not safely publish. **Current report** returns to the current saved version.
Nothing is regenerated or applied. Original locations in this archive view are
historical. **Open original** verifies the retained receipt, PDF hash and quote
location before displaying that exact original page. Missing or corrupt archives
fail visibly; today's primary PDF is never a substitute. This does not establish
scientific support or grant publication rights. Regeneration is disabled in this
archive view; choose **Current report** first.

Opening **Completed AI results** clears the previous preview while the list loads.
If the list is empty, **Current report** returns to the saved report.

To reuse a completed result, choose **Use this report...**. The app verifies the
retained originals and prepares the current receiver target in the background,
then asks for confirmation (Cancel is the default). Its captured research goal,
model and quotations stay historical; your current list goal is unchanged.
Previous report versions remain in history. No AI, login or download occurs.

This direct action requires the same original workspace/list and paper lifetimes,
with the original members still in the list. It refuses changed targets/goals,
missing/corrupt originals and retired owners instead of silently remapping them.
Unrelated window-setting changes do not invalidate the review. Repeated activation
starts one worker; an old retry cannot bring back an older report over a newer one.
After stopping or closing during application, check **Current report** before
retrying: a completed save may already be present. Review staging uses the
user-scoped OS temporary directory and closes its exact owned stage on cancel,
completion or dialog drain. The88595d3 installers predate this source workflow.
No sources are downloaded by this action, and an oversized input fails visibly.


### Finish an interrupted saved report

If Current report shows local completion pending, choose **Finish saved report**.
This uses the accepted report files already stored on this device, without AI,
account login or a download. It shows the available report while finishing and
refreshes the saved version afterward. Original PDFs keep their independent
availability checks; finishing a report does not declare all originals downloaded.

The button also appears when the first report was saved but never activated.
Repeated clicks start one worker. Failure keeps the pending intent for retry;
closing cancels pending work and a fresh dialog can finish it later. A completed
activation may already be saved if stopping races with completion. Changed intent,
database or registered storage is refused: refresh Current report before retrying.
No new report/source operation versions are created by this completion action.

Saved-text rendering retries locally when the same open reader changes during
a delayed rendering callback. This does not call AI. Switching papers/workspaces
or closing still discards obsolete delivery; persistent interference stays bounded
and asks you to reopen rather than publishing stale content.


### Check a saved list report's sources offline

Open a list's **Report & sources** tab and select **Check all sources**. The report
stays visible while Paperfact checks its saved original files and recorded quote
locations. The summary separates verified originals, checked locations and
unlocated quotations. It does not judge whether a paper scientifically supports
a statement. Stop cancels the check; changing workspace or closing prevents late
results from appearing elsewhere. Refresh Current report before retrying stale
research. This action neither downloads missing PDFs nor uses AI.

This is source after candidate0a64ec7; its existing installers do not contain it.
[Limits and CLI/MCP use](analysis-audit.md#saved-list-report-source-audit).
