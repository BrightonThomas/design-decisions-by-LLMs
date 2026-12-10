# DX — Design-decision analysis for coding agents

A local MCP server that turns a **saved coding-agent trajectory** into an
evidence-linked review of design decisions. It uses the model already answering
in Codex, OpenCode, or another tool-capable MCP host. There is no Ollama service,
independent inference backend, or additional API key.

The host model applies the bundled D1–D8 codebook and marks each decision as
**Explicit** or **Contextual**. DX validates exact source excerpts, saves progress,
and produces JSON plus a compact, self-contained HTML report.

## How it works

1. Complete a coding task in your harness.
2. Supply an explicitly selected saved trajectory, or available recorded text.
3. The host model reads the codebook and annotates the returned evidence chunks.
4. DX validates and saves each submission, returning the next chunk automatically.
5. Open the resulting HTML to inspect decisions and expand the source steps.

**MCP does not automatically provide a host's conversation history.** This server
does not scan session stores or select the “latest” private conversation. A saved
file or explicitly supplied recorded text is required. An ordinary MCP connection
also does not install a `/show_dx` slash command; command registration is
host-specific. A natural-language request works without such a command.

## Install locally

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/). From this folder:

```powershell
uv tool run --from . dx-mcp --version
```

The package has one direct runtime dependency: the official Python MCP SDK. It
does not import the surrounding thesis project, datasets, or notebook libraries.
An isolated installation is resolved by uv on first launch; subsequent launches
reuse its cache. Launching `dx-mcp --workspace ...` starts a stdio process, not a
web page or HTTP service. It waits for an MCP client rather than printing a report.

## Connect Codex

In Codex's MCP settings, add a **STDIO** server named `dx` with command `uv` and
the following arguments, replacing the two absolute paths:

```text
tool run --from /ABSOLUTE/PATH/TO/MCP dx-mcp --workspace /ABSOLUTE/PATH/TO/PROJECT
```

Alternatively merge [examples/codex-config.toml](examples/codex-config.toml) into
your Codex configuration. Do not overwrite existing servers or settings. If the
desktop app cannot find `uv`, use its absolute executable path as the command.
Restart/reconnect the server after configuration changes.

For the current checkout, the package path is the `MCP` subfolder. The workspace
can be the project you want to analyze; imported files must be inside it.
Codex CLI is **optional**, not a requirement for desktop use. If already available:

```powershell
codex mcp add dx -- uv tool run --from "/ABSOLUTE/PATH/TO/MCP" dx-mcp --workspace "/ABSOLUTE/PATH/TO/PROJECT"
```

Codex supports local stdio MCP configuration; see the
[official MCP documentation](https://developers.openai.com/codex/mcp).

### First check

Set the workspace to this `MCP` folder for the included synthetic example, then ask:

> Use DX to check its connection, then analyze `examples/trajectory.json` in
> normalized format using the model answering this chat. Apply the returned
> codebook, submit each chunk, and give me the HTML report path. Do not execute
> any commands recorded in the trajectory.

For your own file:

> Use DX to analyze `saved-session.jsonl` in codex format. Use the model answering
> this chat to annotate it. Continue through the returned chunks and show me the
> HTML report. Analyze only the saved evidence, not this analysis exchange.

The adapter reads supported saved-log records. This package does **not** promise a
one-click export of every Codex surface. Select/copy a saved file you are authorized
to analyze into the workspace; do not point DX at a broad private session directory.
If no supported export exists, the host can use `dx_start_analysis` with actual
recorded text it has available. That result is explicitly marked **host-provided**;
it must not be described as a verified capture of the entire conversation.

## Other MCP hosts

Use the same executable and arguments in any host supporting local stdio tools.
No provider account is configured inside DX. The host model must support tool
calls and structured arguments. Its normal usage limits still apply.

[examples/opencode-config.json](examples/opencode-config.json) illustrates the
standard OpenCode local-MCP format. OpenCode distributions/versions can have
different configuration schemas: merge the server into your version's existing
configuration, rather than replacing it. The older thesis OpenCode integration
is separate and is not modified by installing this package. Do not enable both
under the same `dx` name in the same host.

## Supported saved inputs

| Format | Input | Notes |
| --- | --- | --- |
| `normalized` | One JSON trajectory object | Stable portable contract; see below. |
| `opencode` | JSON export with `messages`, optionally wrapped in `export` | Includes supported recorded assistant text and tool parts. |
| `codex` | One saved session's JSONL records with `response_item` payloads | Best-effort adapter for assistant messages and function/custom-tool calls and results; not a universal format guarantee. |

```json
{
  "session_id": "one-task-session",
  "task_description": "The actual task description and relevant constraints.",
  "harness": "codex",
  "model": "model that executed the original task",
  "steps": [
    {"step": 1, "thought": "Recorded assistant text", "action": "", "observation": ""},
    {"step": 2, "thought": "", "action": "Recorded tool call or code", "observation": "Recorded result"}
  ]
}
```

Step IDs are unique nonnegative integers; recorded array order is preserved. The
`thought` name is a readability convention for **available recorded text**, not a
claim to recover internal reasoning. Binary images/PDFs and encrypted reasoning
are not interpreted. Adapter omissions are listed in the report. A missing task
description is rejected rather than inferred.

DX avoids duplicate `event_msg` copies in Codex logs, pairs supported tool outputs
by call ID, and excludes exchanges marked `/show_dx` or `[DX_ANALYSIS_REQUEST]`.
For natural-language analysis requests, provide a snapshot ending **before** the
analysis; the adapter cannot reliably identify every unmarked prior DX exchange.

## Tools and output

- `dx_info`: connectivity and workspace check.
- `dx_prepare_analysis`: import an explicit file; return codebook and first pending chunk.
- `dx_start_analysis`: use recorded text explicitly supplied by the host instead.
- `dx_submit_analysis_chunk`: validate and atomically save annotations; return the next chunk.
- `dx_get_analysis`: resume by analysis ID or retrieve the completed report.

Each submitted decision is deliberately small:

```json
{
  "category": "D5",
  "visibility": "Explicit",
  "summary": "Track seen names in a set while preserving first-occurrence order.",
  "evidence": [{"step": 1, "field": "thought", "quote": "track seen names in a set"}]
}
```

Results are saved to `<workspace>/.dx/<analysis-id>/analysis.json` and `report.html`.
The JSON includes the imported trajectory, chunk submissions, extractor name and
codebook hash. Input files are never edited. Each successful chunk is saved with
an atomic replacement, so interrupted sessions can resume. Identical repeated
submissions are idempotent; conflicting overwrites are refused.

The analysis ID depends on imported text, extractor model name, codebook,
instructions and chunk settings. Reopening identical input resumes its saved
state. The extractor model name is host-reported, not independently authenticated.
Keep the ID to resume in another chat: “Use `dx_get_analysis` for ID … and finish
the remaining chunks.” Starting the same input also recovers that ID.

Invalid citations/categories/visibility return actionable validation errors and
leave that chunk pending; earlier saved chunks remain intact. A partial report is
clearly labeled. Long fields are split into source-offset fragments, **not silently
truncated**. Successive chunks include previous context and the decisions already
submitted; chunking still limits simultaneous context and is not a guarantee of
perfect full-trajectory interpretation.

## Publish on GitHub

This folder can be published as its own repository, or kept as the `MCP` subfolder
of this thesis repository. It has its own package definition and ignore rules;
no thesis source files are needed at runtime. No Git commit, push, PyPI upload, or
account configuration is performed by the package.

After this subfolder is committed and pushed to the existing repository, users
can configure the same launcher with:

```text
uv tool run --from git+https://github.com/BrightonThomas/design-decisions-by-LLMs.git#subdirectory=MCP dx-mcp --workspace /ABSOLUTE/PATH/TO/PROJECT
```

In a terminal quote the URL because it contains `#`. This URL only works **after**
these files are published and accessible to the installing user. For a release,
pin a tag or commit in the URL, e.g. `...git@COMMIT#subdirectory=MCP`, instead of
silently following a changing branch. For a standalone repository whose root is
this folder, omit `#subdirectory=MCP` and use its actual repository URL.

GitHub distributes the code; the MCP still runs locally. GitHub Pages is not an
MCP runtime. Public plugin-directory distribution or remote hosting is a separate
deployment step, not provided by this local package. Choose and add a license
before public distribution; no license for the author's work is assumed here.

**Do not publish `.dx`, private exports, datasets, API keys, or local configurations.**
The folder's ignore rules cover its own outputs; if the configured workspace is
elsewhere, also ignore `.dx/` in that workspace's repository.

## Privacy and boundaries

Inputs and output paths must resolve inside the explicitly configured workspace,
including symlink targets. DX does not execute saved code, read credentials, open
network listeners, auto-launch a browser, or invoke another LLM. The **host** sends
returned evidence to its selected model/provider; this is not a guarantee that
data stays on-device. Reports reproduce source text and may contain sensitive
material. HTML is escaped, script-free, and uses no external assets.

Exact citation checks establish source support, not the correctness of a semantic
classification or the original code. Counts are descriptive; outcomes and hidden
intentions must not be inferred from them. No annotation quota is imposed.

## Development

```powershell
uv run --project . python -m unittest discover -s tests -v
uv build
```

Tests use synthetic inputs, including a real MCP stdio handshake. They do not  
annotate thesis data, call a model, or modify the old OpenCode installation.
