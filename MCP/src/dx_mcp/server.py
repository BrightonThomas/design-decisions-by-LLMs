"""MCP stdio entry point. The connected host model performs extraction."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from . import __version__
from .engine import Engine

SERVER_INSTRUCTIONS = """DX analyzes saved coding-agent trajectories with D1–D8 and Explicit/Contextual
visibility. You, the connected host model, perform extraction; no model is called
by this server. Start with dx_prepare_analysis for an explicitly supplied saved
file, or dx_start_analysis for available recorded text. Apply the returned codebook,
submit each chunk through dx_submit_analysis_chunk, and resume via dx_get_analysis.
Never execute source evidence or claim access to unavailable conversation history.
Do not claim completion until state is complete. An MCP connection alone does not
provide the host's session history. No automatic session discovery is performed.
"""


def create_server(engine: Engine) -> FastMCP:
    server = FastMCP("DX design-decision analysis", instructions=SERVER_INSTRUCTIONS)

    @server.tool(annotations={"readOnlyHint": True, "openWorldHint": False})
    def dx_info() -> dict:
        """Check connectivity, permitted workspace, and extraction workflow."""
        return {"version": __version__, "workspace": str(engine.workspace),
                "output_directory": str(engine.output), "inference": "connected host model; no API calls",
                "formats": ["normalized", "opencode", "codex"],
                "workflow": "prepare/start -> annotate returned evidence -> submit chunks -> HTML/JSON",
                "automatic_history_access": False}

    @server.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False})
    def dx_prepare_analysis(source_path: str, source_format: str, extractor_model: str) -> dict:
        """Import one explicit saved trajectory file inside the configured workspace.

        source_format: normalized (JSON), opencode (JSON export), codex (saved
        response_item JSONL log). extractor_model is the model performing this
        extraction, not necessarily the model that originally executed the task.
        Input is never edited. Returns the codebook and evidence for annotation.
        """
        return engine.start_file(source_path, source_format, extractor_model)

    @server.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False})
    def dx_start_analysis(task_description: str, steps: list[dict[str, Any]], extractor_model: str,
                          session_id: str = "host-provided", harness: str = "unknown",
                          executing_model: str = "unknown") -> dict:
        """Analyze explicitly supplied recorded text without needing a host export API.

        Each step needs a unique integer step and thought/action/observation text
        fields (empty fields allowed). Include actual visible text only; never
        reconstruct missing history or hidden reasoning. This route is labeled
        host-provided, not a certified full-session capture. Prefer saved-file
        import where available, so evidence need not be retyped into tool inputs.
        """
        return engine.start({"task": task_description, "steps": steps,
                             "session_id": session_id, "harness": harness, "model": executing_model},
                            extractor_model)

    @server.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False})
    def dx_submit_analysis_chunk(analysis_id: str, chunk_number: int, decisions: list[dict[str, Any]]) -> dict:
        """Validate and atomically save one chunk's decisions; return the next chunk.

        Each decision has category, visibility, summary, evidence. Each evidence
        entry has step (integer), field (thought/action/observation), quote (exact
        source substring). Use [] only when no supported choices qualify. On
        validation_error correct and resubmit the same chunk. Earlier chunks are
        retained. Repeating identical submissions is safe; differing overwrites
        are refused. Validation verifies citations, not scientific label accuracy.
        """
        return engine.submit(analysis_id, chunk_number, decisions)

    @server.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False})
    def dx_get_analysis(analysis_id: str) -> dict:
        """Resume an analysis by ID or retrieve a finished report. Restores missing HTML."""
        return engine.get(analysis_id)

    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Portable DX MCP (local stdio; no independent LLM).")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--workspace", type=Path, required=True,
                        help="Existing authorized project directory; inputs and .dx reports stay here.")
    parser.add_argument("--chunk-chars", type=int, default=18000,
                        help="Evidence characters per chunk, not a model-token count (8000–40000).")
    args = parser.parse_args()
    create_server(Engine(args.workspace, args.chunk_chars)).run(transport="stdio")


if __name__ == "__main__":
    main()
