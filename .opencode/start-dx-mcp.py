"""Launch the MCP from the main thesis checkout, not the session folder."""

import os
from pathlib import Path
import subprocess
import sys


def main_checkout(directory: Path) -> Path:
    # Linked Git worktrees share the main checkout's .git directory.
    try:
        common = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=directory, capture_output=True, text=True, check=True, timeout=5,
        )
        checkout = Path(common.stdout.strip()).resolve().parent
        if (checkout / "zest/opencode_dx/mcp_server.py").is_file():
            return checkout
    except (OSError, subprocess.SubprocessError):
        pass

    for checkout in (directory, *directory.parents):
        if (checkout / "zest/opencode_dx/mcp_server.py").is_file():
            return checkout
    raise SystemExit("DX: open the thesis project or one of its worktrees in OpenCode.")


def main() -> int:
    checkout = main_checkout(Path.cwd())
    interpreter = checkout / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
    if not interpreter.is_file():
        raise SystemExit(f"DX: run uv sync in {checkout} to set up the shared Python environment.")

    # Keep stdout reserved for MCP messages; the child inherits the three streams.
    return subprocess.call(
        [str(interpreter), "-B", "-u", "-m", "zest.opencode_dx.mcp_server"], cwd=checkout,
    )


if __name__ == "__main__":
    sys.exit(main())
