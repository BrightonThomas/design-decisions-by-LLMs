# `/show_dx` for OpenCode

This integration analyzes a **saved OpenCode Desktop session on demand**. It does
not capture a live stream. The command reads the complete current session from
the already-running Desktop service before posting an analysis request, then
calls the local `dx` MCP server. No separate OpenCode CLI installation is needed.
The model selected in OpenCode applies the D1–D8 definitions in
`annotations/codebook_v2.md`. The MCP validates the citations and returns
an HTML review with links to the recorded source steps.

## Requirements

- OpenCode V2, which supports `.opencode/plugins/` command registration and
  local MCP servers.
- The repository's Python environment (`uv sync` installs the `mcp` package).
- The local OpenCode API client (`npm ci --prefix .opencode` after a fresh clone).
- Python on PATH so OpenCode can start the launcher. Set up the Python and
  OpenCode client dependencies once in the main checkout, not in each worktree.
- A selected OpenCode model that can call tools and return structured
  arguments. No Ollama service or separate inference credentials are needed.

If the selected model uses a remote provider, the provider receives the
recorded evidence during annotation. Its usual access and usage limits apply.

Open this repository or its demo subfolder in OpenCode Desktop. OpenCode loads
`opencode.jsonc` and `.opencode/plugins/show-dx.ts` automatically. The launcher
starts the MCP with the main checkout's virtual environment and working
directory; the plugin uses the same checkout for snapshots. Linked worktrees
also share that installation, provided they contain the updated configuration
and plugin files. On a local checkout with uncommitted DX changes, set the
OpenCode project's workspace startup script to run
`python "<main checkout>/.opencode/sync-dx-worktree.py"`. It copies just the
three DX setup files into new worktrees and refuses to overwrite edited files.
Check `/mcps` to confirm that `dx` is connected. Complete a
task and then enter:

```
/show_dx
```

The command snapshots the full session through the Desktop service's export API,
then posts only `/show_dx — Analyze this session's design decisions.` in chat.
A session `context` hook supplies the operational instructions to the outgoing
model request without storing them as the visible user prompt. Request metadata
links that short message to its saved snapshot. Instructions apply only while
that message is the latest committed user request, including tool continuations;
they do not apply to later coding requests or other sessions.

The OpenCode model calls `dx_prepare_analysis` to get the codebook and first
chunk, then `dx_submit_analysis_chunk` to submit each set of annotations. It
uses the model selected for the session; the MCP makes no inference calls.
The reply gives the status, counts, up to three decisions with source steps,
and the path to the HTML review. Snapshots and reports are saved under
`outputs/opencode_dx/`, which is excluded from Git.

Restart OpenCode Desktop after updating the plugin. Existing long command
messages are not changed. This is a visual cleanup, not token reduction: the
model still receives the instructions, and tool activity/results remain visible.
Earlier DX requests and their replies are excluded from subsequent trajectory
analysis, including both the old long prompt and the new short message.

`DX_OUTPUT_DIR` can relocate snapshots and results, but the OpenCode
plugin and MCP server must receive the same value.

## Output and limits

Each result contains the normalized recorded trajectory, D1–D8 decisions,
visibility (`EXPLICIT`, `CONTEXTUAL`), exact evidence excerpts,
and source message/part IDs. The HTML review lists decisions in recorded order,
with category, visibility and links to the relevant steps. The task request,
evidence, recorded steps, and analysis details can be expanded as needed.
Partial reports display a warning and keep technical diagnostics under
**Analysis details**. A repeated analysis of the same recorded
coding trajectory with the same model and codebook reuses its saved result,
even if an earlier `/show_dx` exchange is now present in the session. A cached
complete analysis can regenerate its HTML without another extractor call.

Long sessions are analyzed in overlapping chunks. Each submitted annotations
array is saved next to the JSON and HTML results under
the Git-ignored `outputs/opencode_dx/results/` directory. Decisions are
validated individually against exact recorded evidence. An invalid decision is
listed with its index and error while other valid decisions are kept, and the
report is marked **partial**. A turn that stops before submitting all chunks
does not produce a finished report. Only complete results are reused from
cache. The normalized `thought` field contains
only recorded assistant text or reasoning parts, not hidden internal reasoning.
The unit of analysis is the whole OpenCode session, so use one session per
coding task when comparing agents.

The tools accept snapshots only from `outputs/opencode_dx/snapshots/` (or
the configured output directory), and require an OpenCode extractor model
recorded by the plugin.

## Current codebook

The extractor loads the Design decision, Taxonomy, Visibility and Annotation
rules sections from `annotations/codebook_v2.md`, including category boundaries
and examples. Workbook-specific cell instructions are excluded. Unsupported or
unclear candidates are omitted, not assigned a third visibility label. Evidence
validation checks exact excerpts and step references; it does not independently
prove that the model's category interpretation is correct.

The `show-dx-v3-opencode` extraction version keeps old provider results
separate from the new workflow. Saved JSON results remain unchanged. Restart
OpenCode Desktop or reconnect the MCP server after updating its Python code.

## Local task example

The multi-source data merger example is in
`outputs/opencode_dx/example_environment/multi-source-data-merger/`.
It uses the original Terminal-Bench 2.1 JSON, CSV and Parquet inputs. Its
`README.md` contains the OpenCode task prompt and local verification instructions.
Use a fresh session for the task. The separately stored verifier is excluded from the coding
agent's permitted scope by the task prompt, not by a filesystem security boundary.
