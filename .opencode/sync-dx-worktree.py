"""OpenCode project startup hook: carry the local DX setup into a worktree."""

from pathlib import Path
from shutil import copyfile
from subprocess import run


ROOT = Path(__file__).resolve().parents[1]
DX_FILES = (
    ".opencode/start-dx-mcp.py",
    ".opencode/plugins/show-dx.ts",
    "opencode.jsonc",
)


def git(directory: Path, *args: str) -> bytes:
    return run(
        ["git", *args], cwd=directory, capture_output=True, check=True, timeout=10,
    ).stdout


def git_path(directory: Path, flag: str) -> Path:
    return Path(git(directory, "rev-parse", "--path-format=absolute", flag).decode("utf-8").strip()).resolve()


def normalized(content: bytes) -> bytes:
    return content.replace(b"\r\n", b"\n")


def sync(worktree: Path) -> int:
    worktree = worktree.resolve()
    if worktree == ROOT:
        return 0
    if git_path(worktree, "--show-toplevel") != worktree:
        raise ValueError("Run the DX setup from a thesis worktree root.")
    if git_path(worktree, "--git-common-dir") != git_path(ROOT, "--git-common-dir"):
        raise ValueError("This worktree does not belong to the thesis project.")

    # Check all three targets before writing any. Preserve unrelated and custom edits.
    updates = []
    for name in DX_FILES:
        source, target = ROOT / name, worktree / name
        if not source.is_file() or target.resolve() != target:
            raise ValueError(f"Unsafe or missing DX setup file: {name}")
        current = target.read_bytes() if target.exists() else None
        if current is not None and normalized(current) == normalized(source.read_bytes()):
            continue
        tracked = bool(git(worktree, "ls-tree", "--name-only", "HEAD", "--", name).strip())
        committed = git(worktree, "show", f"HEAD:{name}") if tracked else None
        if (None if current is None else normalized(current)) != (
            None if committed is None else normalized(committed)
        ):
            raise ValueError(f"Preserving an edited DX setup file: {target}")
        updates.append((source, target))

    for source, target in updates:
        target.parent.mkdir(parents=True, exist_ok=True)
        copyfile(source, target)
    return len(updates)


if __name__ == "__main__":
    try:
        count = sync(Path.cwd())
    except (OSError, ValueError) as error:
        raise SystemExit(f"DX setup: {error}") from error
    print(f"DX setup ready ({count} files updated).")
