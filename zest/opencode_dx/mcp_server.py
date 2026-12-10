"""Supply recorded evidence to OpenCode and validate its submitted annotations."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from .core import AnalysisInput, cached_result, chunk_context, extraction_instructions, load_analysis, save_analysis


mcp = FastMCP("Design decision analysis")


def _submission_path(run: AnalysisInput, index: int) -> Path:
    # Isolate concurrent /show_dx requests, including separate retries of a partial run.
    return run.result_dir / "pending" / run.analysis_id / run.snapshot_path.stem / f"{index:04d}.json"


def _next_chunk(run: AnalysisInput) -> int | None:
    return next((index for index in range(1, len(run.chunks) + 1) if not _submission_path(run, index).is_file()), None)


def _advance(run: AnalysisInput) -> dict:
    index = _next_chunk(run)
    if index is None:
        return {"state": "finished", "report": save_analysis(
            run, lambda number: _submission_path(run, number).read_text(encoding="utf-8"),
        )}
    steps = run.chunks[index - 1]
    return {
        "state": "annotate_chunk",
        "analysis_id": run.analysis_id,
        "chunk_number": index,
        "chunk_count": len(run.chunks),
        "first_step": steps[0]["step"],
        "last_step": steps[-1]["step"],
        "recorded_evidence": chunk_context(run.trajectory, steps),
    }


@mcp.tool()
def prepare_analysis(snapshot_path: str) -> dict:
    """Read the /show_dx snapshot and return the codebook and first chunk for annotation.

    The selected OpenCode model performs the annotation; this tool calls no model.
    A complete cached report can be returned instead.
    """
    run = load_analysis(Path(snapshot_path))
    cached = cached_result(run)
    if cached is not None:
        return {"state": "finished", "report": cached}
    result = _advance(run)
    if result["state"] == "annotate_chunk":
        result["annotation_instructions"] = extraction_instructions(run.taxonomy)
    return result


@mcp.tool()
def submit_analysis_chunk(
    snapshot_path: str, analysis_id: str, chunk_number: int, decisions: list[dict[str, Any]],
) -> dict:
    """Submit the decisions array for the requested chunk, including [] if none qualify.

    Returns the next chunk or the finished report. Decisions are checked against
    the recorded evidence and unsupported entries are marked as rejected.
    """
    run = load_analysis(Path(snapshot_path))
    if analysis_id != run.analysis_id:
        raise ValueError("Analysis ID does not match the snapshot and codebook. Run /show_dx again.")
    if not 1 <= chunk_number <= len(run.chunks):
        raise ValueError("Invalid analysis chunk number.")
    cached = cached_result(run)
    if cached is not None:
        return {"state": "finished", "report": cached}
    text = json.dumps({"decisions": decisions}, ensure_ascii=False, sort_keys=True)
    if len(text.encode("utf-8")) > 256_000:
        raise ValueError("Chunk annotations exceed the limit. Use concise summaries and short exact evidence excerpts.")
    path = _submission_path(run, chunk_number)
    if path.is_file():
        if path.read_text(encoding="utf-8") != text:
            raise ValueError("That chunk already has a different submission. Run /show_dx again to retry the analysis.")
    else:
        if chunk_number != _next_chunk(run):
            raise ValueError("Submit the requested chunk in order.")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as handle:
            handle.write(text)
    return _advance(run)


if __name__ == "__main__":
    mcp.run(transport="stdio")
