# Connect a local project or agent to Paperfact

**Available in 0.3.0:** local MCP over stdio and a JSON CLI use the same offline
research operations as the desktop's structured import. An external agent can
save a reading list without calling another model. The desktop can be closed.

## Connect once

In Paperfact, open **研究資料 → 本地整合 · 連接 agent… → 連接 agent** and copy the
generated configuration. It contains the executable and **this workspace's data
folder**, with no account keys. Add it to a host supporting `mcpServers` JSON.
For hosts using another configuration format, copy the same `command` and `args`
into that host's MCP settings; the JSON wrapper itself is not universal.

```json
{
  "mcpServers": {
    "paperfact": {
      "command": "C:\\Apps\\Paperfact\\paperfact-cli.exe",
      "args": ["mcp", "--workspace", "D:\\Research\\Paperfact"]
    }
  }
}
```

The example paths are placeholders; prefer the generated settings. A source
checkout generates its Python interpreter with `-m paper_daily`; installed
Windows and macOS builds use the bundled `paperfact-cli` executable. The Linux
AppImage uses its persistent file path with `--cli` rather than a temporary mount path.
The helper works independently of the terminal's current directory. Re-copy
settings after moving the checkout, executable or workspace.

**Antigravity (agy) in one click.** **AI 設定 → 連接外部 agent → 連接 Antigravity（agy）**
lists the two files it will write and, after you confirm, writes them:

| File | What changes |
|---|---|
| `~/.gemini/config/mcp_config.json` | The `paperfact` entry is added or updated (a `disabled` flag on it is removed). Every other server and field is kept; the previous file is copied to `mcp_config.json.paperfact-<time>.bak` first. |
| `~/.gemini/config/skills/paperfact-mcp/SKILL.md` | A skill telling agy how to use the tools: pending requests first, then task → answer → save. |

Success reads **已連接…**; a second click reads **agy 的設定已是最新，沒有變更。** A
configuration that is not valid JSON is left untouched and reported. Paperfact
never reads agy's sign-in files and never sends it a prompt. Restart agy, then ask it
**“處理 Paperfact 的待辦”**. Loading of the skill by agy has not been checked in a
live agy session; the paths follow [Antigravity's MCP](https://antigravity.google/docs/mcp)
and [skills](https://antigravity.google/docs/skills.md) documentation.

**Leave 深入分析 to the agent.** On the same tab, **「深入分析」按鈕交給外部 agent**
changes what the reader's 深入分析 button does (off by default, kept per workspace
on this device):

| | In-app AI (default) | Agent host (switch on) |
|---|---|---|
| Pressing 深入分析 | Starts the analysis | Queues the deep dive and the reference analysis for the paper, and copies **處理 Paperfact 的待辦** to the clipboard |
| Who starts the AI | Paperfact | You, by sending that sentence in the agent |
| While waiting | 深入分析中, **停止** | 等待外部 agent, **取消等待** |
| Result | Appears by itself | Appears by itself once the agent saves it (checked every two seconds while the paper is open) |
| Account | The one chosen in AI settings | The agent's own plan |
| Covers | Every step | Deep dive and reference analysis. Once both are saved, pressing the button again runs the remaining steps (original highlights, later work) with the in-app AI |

With **交出工作時，替我開一個 agy 視窗** (on by default, Windows only) Paperfact also
opens one agy console window, unless the one it opened is still running. It starts
the program with no prompt: the reader pastes and sends the sentence, because
Antigravity's consumer terms do not allow another app to drive it. `agy` has an
initial-prompt flag (`--prompt-interactive`); Paperfact deliberately does not use it.
Not checked in a live agy session: the end-to-end run from the queued request to
the saved result.

Ask your connected agent: **“Save these papers as a Paperfact list called
Model quantization, in this reading order. Preview uncertain matches first.”**
The host discovers tools and invokes them; you do not type protocol messages.
Host permission prompts still follow that host's settings.

No MCP-capable host? The same dialog's **匯入 agent 整理的清單** tab accepts the
JSON format below. Preview it, check the papers, then save. Full research packages
with PDFs, notes and slides still use **研究資料 → 匯入研究資料包**.

## One operation, three entry points

```mermaid
flowchart LR
    UI["Desktop JSON import"] --> Core["Shared research operations"]
    Script["Local project"] --> CLI["JSON CLI"] --> Core
    Host["Agent host + MCP client"] --> MCP["Local stdio helper"] --> Core
    Core --> DB[("One selected workspace")]
    DB -. "revision checked every 2 seconds" .-> Refresh["Refresh desktop lists"]
```

MCP is a **protocol**, and Paperfact supplies a **server process** implementing
it. With stdio, the host starts that process and exchanges requests through its
standard input/output. There is no HTTP listener, public URL, cloud deployment
or always-running Windows service. The helper stays alive while the host keeps
the connection open, using memory and waiting for requests; it does not load the
desktop, an AI model, or a background analysis loop. The host controls when it exits.
[Official MCP architecture](https://modelcontextprotocol.io/docs/learn/architecture)
and [transport specification](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports).

Refresh is driven by a committed database revision, so legacy CLI commands,
bundle imports and ordinary SQLite writes also update list views. It only observes
the selected workspace: a write to another data folder cannot update this one.
Installed builds default to the platform app-data directory; a source checkout
may select another folder through `.env`. Copy the desktop's generated MCP settings
or explicitly set `PAPERFACT_DATA` for legacy CLI commands.

Desktop list refresh preserves the active list, overview selection, filters and
open reader. A modal dialog defers the refresh until closed. It does not switch
to a new list or reload an in-progress editor. Local bundle import/export also
already share a service; older AI bibliography/topic commands remain separate
workflows and are not converted into MCP calls.

## Preview, select, save

```mermaid
sequenceDiagram
    participant Agent as Agent + MCP client
    participant MCP as Paperfact helper
    participant Core as Shared operations
    participant DB as Local workspace
    Agent->>MCP: imports.propose with name and papers
    MCP->>Core: Validate fields and match local identities
    Core->>DB: Save seven-day preview
    Core-->>Agent: Preview ID, candidate IDs, matches and warnings
    Agent->>MCP: imports.commit with selection and operation ID
    MCP->>Core: Check retry identity and current paper matches
    Core->>DB: Atomic list, members, result and change revision
    Core-->>Agent: List ID and added count
    Note over Agent,DB: Retry the same operation ID and payload to recover the same result
```

| Tool / CLI operation | Result |
|---|---|
| `lists.list` | IDs, names and paper counts; pagination up to 100 lists |
| `lists.read` | Ordered titles, identifiers and source URLs; up to 100 papers per page |
| `lists.context` | v0.5 development: a list's note, reading goal, field survey and read-state counts |
| `papers.search` | v0.5 development: paper IDs whose title, notes or Q&A contain every query word; whole workspace or one list |
| `papers.read` | v0.5 development: everything saved about one paper, by section (below) |
| `imports.propose` | Validate 1–500 structured papers and save a preview for seven days |
| `imports.commit` | Save selected candidate IDs in their supplied order, atomically |
| `imports.discard` | Cancel a preview, leaving saved research untouched |
| `operations.inspect` | Recover a completed commit by operation ID |
| `analysis.audit` | v0.5 development: `paper_id` with optional `corpus_key` selects a paper/Lineage audit; alternatively supply only `list_id` to check saved report originals and recorded quote locations. No AI or edits; mixed paper/list targets are rejected. |

The ten list, import and research-reading operations above are **offline and use no AI**. Metadata supplied by an agent
is not publication verification. Sources are stored as data; URLs are not fetched
by these tools. Open the list to use the desktop's existing PDF preparation,
or request AI analysis separately through the app or the existing `analyze` CLI.
MCP job-control tools are not included in this release.

### Research context and deep dives answered by the host

The connected agent can write a paper's research context (what each reference is
doing in it) and its deep dive with **its own** model account, so a Claude, Codex or Gemini
subscription is used from its official program, never through Paperfact:

| Tool / CLI operation | Result |
|---|---|
| `research.citations.task` | v0.5 development: `instructions`, `material` (the reference list with the sentences citing each entry) and the `keys` to answer. Paperfact makes no model call; reference metadata may be looked up at Crossref and Semantic Scholar. |
| `research.citations.save` | v0.5 development: stores the host's JSON answer through the same checks as the app's own analysis. Unknown keys and incomplete entries are dropped, reader-edited rows are kept, and fewer than four in five answered keys add rather than replace (`complete: false`). |
| `research.dive.task` | v0.5 development: `instructions` (the deep-dive specification), `material` (the paper's briefing pack) and `full_text`. Paperfact makes no model call; preparing the pack may fetch the paper's page or PDF. |
| `research.dive.save` | v0.5 development: publishes the host's Markdown dive like a generated one, bound to the paper's current inputs. A body under 800 characters is rejected (`dive_answer_rejected`); a paper the nightly run gave up on becomes eligible again. The close reading and highlights that the app chains after a dive are not run. |

| `research.ask.task` | v0.5 development: with `paper_id` and `question`, stores the question in the paper's Q&A and returns `request_id`, `instructions` and `material` (answering rules, the paper's text, earlier turns, the question); with `request_id` alone, reopens a question that has no answer. Paperfact makes no model call. |
| `research.ask.save` | v0.5 development: publishes the host's answer as the reply to that question through the same checks as the app's own Q&A. Text outside `<answer>` tags is dropped; an empty answer or an already answered question is rejected (`ask_answer_rejected`). `status` is `accepted`, or `candidate` when the inputs changed meanwhile. |
| `research.tasks.pending` | v0.5 development: the requests the reader left for an agent host, oldest first, each with `feature`, `paper_id`, `title`, `task_tool` and `save_tool`. A saved answer closes its request; a partial reference analysis leaves it open. The queue is local to the device. The reader's 深入分析 button adds to it when it is set to leave the work to an agent host. |

Ask the agent: **"Rerun the research context of the Paperfact paper I am reading"**, or
**"Write the deep dive for that paper."**
See [AI access policy](ai-access-policy.md) for why this direction is the one that
keeps every vendor's subscription terms.

### Reading a paper's research

`papers.read` takes a `paper_id`, an optional `sections` list, `max_chars` (default
20 000, at most 100 000) and `offset`. Leaving out `sections` returns every section
except `full_text`.

| Section | Contents |
|---|---|
| `paper` | Metadata, authors, abstract, links, and each list it is in with its read state |
| `dive` / `close_reading` | The deep dive and the section-by-section close reading (Markdown) |
| `notes` | Reader notes: `note` (handwritten), `ask` (a kept answer), `key` (a key-note card) |
| `chat` | Every Q&A turn, in order |
| `highlights` | AI marks and the reader's own marks with pages, plus the AI highlight analysis |
| `questions` / `context` | Research questions; the research-context summary and reading order |
| `citations` / `later_work` | What each reference does in the paper; later work and how it relates |
| `resources` | Code, data and model links |
| `full_text` | The extracted text of the paper; only when named |

Long texts return `text`, `length` and `next_offset`. To read further, name that one
section and pass `offset=next_offset`. Lists return at most 300 items with `more`.

```sh
printf '%s' '{"paper_id":"PAPER_ID","sections":["dive","notes"]}' | paperfact integration papers.read --workspace /absolute/workspace
```

Success prints `{"ok": true, "result": {"paper_id": ..., "sections": {"dive": {"text": ...}, "notes": {"items": [...]}}}}`.
Notes and Q&A are the reader's own research; a connected cloud-backed host sees
them in its model context, like titles.

## v0.5 development: continue a recovered note

Ten `review.notes.*` operations now connect historical-note continuation to the
same native rules used by desktop review: explicit target, durable private draft,
owned source inspection, revision checks and retry-safe Apply. They are an
unreleased development candidate. The current registry has 26 tools, including
the nine claim tools below; all are offline;
adding these tools does not add AI jobs or remote synchronization.

[Workflow, source rules and limits](local-note-review.md) ·
[Executed user scenarios](testing/local-note-review-scenarios.md)

## v0.5 development: revise retained research claims

Nine `review.claims.*` tools expose explicit receiver choice, private structured
edits, fresh original/quotation inspection and atomic confirmed Apply. They share
the desktop native review boundary. Accepted retries remain stable across process
restart and do not overwrite later research. No model, login or selected-PDF
activation is implicit. Detached recovery remains read-only until editable adoption.

[Operation contract and workflow](local-claim-review.md) ·
[Executed scenarios and limits](testing/claim-review-operation-scenarios.md)

## JSON CLI from any project

Use `paperfact integration OPERATION --workspace ABSOLUTE_FOLDER --file input.json`.
Omit `--file` to read UTF-8 JSON from stdin (`{}` for operations with no arguments).
Use the same folder the desktop shows in **本地整合**. The explicit argument wins
over inherited environment variables and a source checkout's `.env`.

For a source checkout, replace `paperfact` with its absolute Python executable
and `-m paper_daily`. See [platform-specific executable paths](cli-reference.md).

Create `papers.json`:

```json
{
  "name": "Model quantization",
  "papers": [
    {
      "title": "Example paper title",
      "authors": ["A. Researcher"],
      "year": 2025,
      "doi": "10.1234/example",
      "url": "https://example.org/paper",
      "pdf_url": "https://example.org/paper.pdf",
      "reason": "Read first for the background and notation."
    }
  ]
}
```

Only `name`, `papers`, and each paper's `title` are required. Other accepted paper
fields are `venue` and `arxiv_id`; unknown fields are rejected. Omit unavailable
fields rather than inserting `null`. Input is limited to 2 MB. To append to an
existing list, add `target_list_id` from `lists.list`; its existing name and
members stay unchanged.

Windows PowerShell:

```powershell
& "C:\Projects\Paperfact\.venv\Scripts\python.exe" -m paper_daily integration imports.propose `
  --workspace "D:\Research\Paperfact" --file "C:\Projects\Experiment\papers.json"
```

macOS / Linux source checkout:

```bash
/path/to/Paperfact/.venv/bin/python -m paper_daily integration imports.propose \
  --workspace "$HOME/Research/Paperfact" --file ./papers.json
```

The response is one JSON envelope: `{"ok":true,"result":{...}}`. Copy the returned
`preview_id`, choose candidate IDs (`"0"`, `"1"`, …), and create `commit.json`:

```json
{"preview_id":"COPY_RETURNED_ID","operation_id":"experiment-import-001","selected":["0"]}
```

Run the same command with `imports.commit --file commit.json`. CLI failures return
`{"ok":false,"error":{"code":"...","message":"..."}}` and exit code 2.
MCP domain failures set the tool error flag with the same error object as JSON
text. SDK schema errors are reported by MCP before the operation executes.

To generate the launch configuration without opening the app:

```bash
paperfact integration config --workspace /absolute/path/to/workspace
```

## Retries, matching and boundaries

- Generate an operation ID once per intended commit and keep it across timeouts.
  The same ID and request return the original result; changing selection or
  preview under that ID returns `conflict`. A new ID means a new operation.
- `operations.inspect` returns `committed` plus the saved result, or
  `not_committed`. A concurrent commit may still be finishing; retry with the
  original ID. Success records persist even after preview expiry or cancellation.
- DOI and arXiv matches reuse existing papers. Conflicting identifiers fail the
  entire transaction. Title-only matches are warnings, not automatic merges.
  After checking identity, supply `reuse: {"0":"EXISTING_PAPER_ID"}` to commit.
- Existing notes, explanations, reading order and metadata are preserved. New
  members append in selected order; missing identifiers/URLs may be filled.
  Source URLs and reading reasons remain with the saved research.
- Previews expire after seven days and are cleaned on a later proposal. Use
  `imports.discard` to remove one sooner. Commit receipts persist for retry safety.
  These integration records are local bookkeeping, not shared research-package content.
- Tools cannot switch workspace, run shell/SQL, read arbitrary files, select AI
  accounts, or export credentials. Connecting a host grants access to the tool
  set for that workspace. Titles returned to a cloud-backed host can enter its
  model context; local storage is not a guarantee of local-only model processing.
- No analytics uploader or OpenTelemetry exporter is added by this integration.

The official Python SDK is exercised through real stdio subprocesses in tests;
the frozen-app acceptance check repeats discovery, commit and retry. Host-specific
settings screens and real Claude/Codex/Gemini sessions are separate manual checks.
For future paid execution and external source integrations, see
[MCP and execution modes](mcp-and-modes.md).


The v0.5 `analysis.audit` tool returns saved text and quoted passages, which may be
private and can enter the calling host's model context. It reports explicit source
uncertainty and coverage gaps; it does not certify scientific conclusions. See
[the audit contract](analysis-audit.md). Existing stable releases do not expose this
new operation until an updated build is installed.


### Prepare imported research for synchronization

A reviewed first-enrollment copy can retain known import previews/receipts as
private history while preserving their resulting lists, papers, notes and verified
PDFs. Old preview/request IDs are not installed as live retry authority in the new
workspace. New list ordinals start at zero; existing list order remains unchanged
when appending. See [the copy contract](workspace-enrollment.md) and
[history/ordering migration](initial-enrollment-history.md#local-agent-import-history).
Unknown receipt schemas still require an explicit adapter; no AI or network call
is needed to validate/store reference input or prepare this local copy.
