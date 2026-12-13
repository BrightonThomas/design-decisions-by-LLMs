"""Read immutable trajectories.jsonl and append validated reviews to annotations.jsonl.

No model calls and no automatic stripping or truncation of trajectory evidence.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import statistics
import sys
from tempfile import NamedTemporaryFile
import time


FOLDER = Path(__file__).resolve().parent
DATA = "trajectories.jsonl"
ANNOTATIONS = "annotations.jsonl"
INDEX = "index.json"
CATEGORIES = {f"D{i}" for i in range(1, 9)}
VISIBILITIES = {"Explicit", "Contextual"}


def encoded(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


@contextmanager
def locked(folder: Path, timeout: float = 10.0):
    """Protect brief read/append operations, waiting briefly if another worker holds the lock."""
    with (folder / ".review.lock").open("a+b") as lock:
        if lock.seek(0, os.SEEK_END) == 0:
            lock.write(b"0")
            lock.flush()
        deadline = time.monotonic() + timeout
        while True:
            lock.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if time.monotonic() >= deadline:
                    raise ValueError("Another helper operation is running. Try again when it finishes.") from exc
                time.sleep(0.05)
        try:
            yield
        finally:
            lock.seek(0)
            if os.name == "nt":
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def validate_events(events):
    if not isinstance(events, list) or not events:
        raise ValueError("Each annotated step must map to a nonempty list of decisions")
    for event in events:
        if not isinstance(event, dict) or set(event) != {"c", "v", "t"}:
            raise ValueError("Each decision must contain only c, v, and t")
        if not isinstance(event["c"], str) or event["c"] not in CATEGORIES:
            raise ValueError("Category c must be one of D1-D8")
        if not isinstance(event["v"], str) or event["v"] not in VISIBILITIES:
            raise ValueError("Visibility v must be Explicit or Contextual")
        if not isinstance(event["t"], str) or not event["t"].strip():
            raise ValueError("Each decision needs a nonempty short summary t")


def fingerprint(path: Path) -> dict:
    stat = path.stat()
    return {"bytes": stat.st_size, "mtime_ns": stat.st_mtime_ns}


def write_index(folder: Path, entries: dict) -> dict:
    index = {
        "format_version": 3,
        "benchmark": "terminal_bench_2_1",
        "file": fingerprint(folder / DATA),
        "records": entries,
    }
    temporary = None
    try:
        with NamedTemporaryFile(dir=folder, prefix=".index-", suffix=".tmp", delete=False) as out:
            temporary = Path(out.name)
            out.write(encoded(index))
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, folder / INDEX)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return index


def reindex(folder: Path) -> dict:
    """Build byte-offset index over immutable trajectories.jsonl."""
    entries = {}
    offset = 0
    with (folder / DATA).open("rb") as src:
        for line_number, line in enumerate(src, 1):
            if not line.strip():
                offset += len(line)
                continue
            try:
                item = json.loads(line)
                rid = item["trial_id"]
                if not isinstance(rid, str) or not rid.startswith("tbench21:"):
                    raise ValueError("Expected Terminal-Bench 2.1 trial_id")
                if rid in entries:
                    raise ValueError(f"Duplicate trial_id: {rid}")
                steps = item["steps"]
                if not isinstance(steps, list) or not steps or item.get("step_count") != len(steps):
                    raise ValueError(f"{rid}: step_count mismatch")
                last = -1
                for step in steps:
                    s = step.get("s")
                    if type(s) is not int or s <= last:
                        raise ValueError(f"{rid}: invalid original step index {s!r}")
                    last = s
                entries[rid] = {
                    "offset": offset,
                    "bytes": len(line),
                    "task": item["task"],
                    "category": item.get("category"),
                    "model": item.get("model"),
                    "harness": item.get("harness"),
                    "resolved": item.get("resolved"),
                    "step_count": len(steps),
                }
            except (ValueError, TypeError, KeyError) as exc:
                raise ValueError(f"{DATA} line {line_number}: {exc}") from exc
            offset += len(line)
    if not entries:
        raise ValueError(f"{DATA} is empty")
    return write_index(folder, entries)


def get_index(folder: Path, force: bool = False) -> dict:
    if not force:
        try:
            index = load_json(folder / INDEX)
            if (
                isinstance(index, dict)
                and index.get("format_version") == 3
                and index.get("file") == fingerprint(folder / DATA)
            ):
                return index
        except (OSError, ValueError):
            pass
    return reindex(folder)


def load_annotations(folder: Path, entries: dict) -> dict:
    """Load latest state per trial_id from append-only annotations.jsonl."""
    ann_path = folder / ANNOTATIONS
    state = {}
    if not ann_path.exists():
        return state
    with ann_path.open("r", encoding="utf-8") as src:
        for line_number, line in enumerate(src, 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                rid = rec["trial_id"]
                if rid not in entries:
                    raise ValueError(f"Unknown trial_id in {ANNOTATIONS}: {rid}")
                if type(rec.get("reviewed")) is not bool:
                    raise ValueError(f"{rid}: reviewed must be boolean")
                if rec["reviewed"]:
                    decisions = rec.get("decisions")
                    if not isinstance(decisions, dict):
                        raise ValueError(f"{rid}: decisions must be an object")
                    for events in decisions.values():
                        validate_events(events)
                state[rid] = rec
            except (ValueError, TypeError, KeyError) as exc:
                raise ValueError(f"{ANNOTATIONS} line {line_number}: {exc}") from exc
    return state


def append_annotation(folder: Path, record: dict) -> None:
    ann_path = folder / ANNOTATIONS
    with ann_path.open("ab") as out:
        out.write(encoded(record))
        out.flush()
        os.fsync(out.fileno())


def read_record(folder: Path, entries: dict, rid: str) -> dict:
    if rid not in entries:
        raise ValueError(f"Unknown trial_id: {rid}")
    entry = entries[rid]
    with (folder / DATA).open("rb") as src:
        src.seek(entry["offset"])
        item = json.loads(src.read(entry["bytes"]))
    if item.get("trial_id") != rid:
        raise ValueError("Index mismatch; run python review.py reindex")
    return item


def review_view(item: dict, bounds=None) -> dict:
    """Return unmodified original evidence without model, harness, or resolved outcome."""
    steps = item["steps"]
    if bounds is not None:
        first, last = bounds
        steps = [s for s in steps if first <= s["s"] <= last]
        if not steps:
            raise ValueError("No original steps in that range")
    return {
        "trial_id": item["trial_id"],
        "task": item["task"],
        "step_count": item["step_count"],
        "prompt": item["prompt"],
        "steps": steps,
    }


def filter_entries_by_task(entries: dict, task_filter: str | None) -> dict:
    if not task_filter:
        return entries
    needle = task_filter.strip()
    matched = {
        rid: meta
        for rid, meta in entries.items()
        if meta.get("task") == needle or meta.get("task", "").split("/")[-1] == needle
    }
    if not matched:
        raise ValueError(f"Unknown task: {task_filter!r}")
    return matched


def next_record(folder: Path, entries: dict, ann_state: dict, task_filter: str | None = None):
    scoped = filter_entries_by_task(entries, task_filter)
    for rid in scoped:
        st = ann_state.get(rid)
        if st is None or (not st.get("reviewed") and not st.get("flag")):
            return review_view(read_record(folder, entries, rid))
    return None


def validate_candidate(candidate: dict, item: dict) -> None:
    if not isinstance(candidate, dict) or set(candidate) != {"trial_id", "decisions", "reviewed"}:
        raise ValueError("Submit exactly trial_id, decisions, and reviewed")
    if candidate["trial_id"] != item["trial_id"] or candidate["reviewed"] is not True:
        raise ValueError("Matching trial_id and reviewed:true required after reading all steps")
    decisions = candidate["decisions"]
    if not isinstance(decisions, dict):
        raise ValueError("decisions must map original step numbers to decision lists")
    valid_steps = {str(s["s"]) for s in item["steps"]}
    for step_key, events in decisions.items():
        if not isinstance(step_key, str) or step_key not in valid_steps:
            raise ValueError(f"Step {step_key!r}: must be a recorded original step number in this trajectory")
        validate_events(events)


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def save_review(folder: Path, entries: dict, ann_state: dict, candidate: dict) -> dict:
    if not isinstance(candidate, dict) or not isinstance(candidate.get("trial_id"), str):
        raise ValueError("Submission must contain trial_id")
    rid = candidate["trial_id"]
    item = read_record(folder, entries, rid)
    validate_candidate(candidate, item)

    existing = ann_state.get(rid)
    if existing and existing.get("reviewed"):
        if existing.get("decisions") == candidate["decisions"]:
            return {"trial_id": rid, "already_saved": True}
        raise ValueError(f"{rid}: already reviewed; existing annotations were not overwritten")
    if existing and existing.get("flag"):
        raise ValueError(f"{rid}: trajectory is flagged; unflag before reviewing it")

    # Sort step keys numerically by original ATIF step index for clean diffs
    sorted_decisions = {
        str(k): candidate["decisions"][str(k)]
        for k in sorted((int(s) for s in candidate["decisions"]))
    }
    record = {
        "trial_id": rid,
        "task": item["task"],
        "category": item.get("category"),
        "model": item.get("model"),
        "harness": item.get("harness"),
        "resolved": item.get("resolved"),
        "step_count": item["step_count"],
        "reviewed": True,
        "flag": None,
        "decisions": sorted_decisions,
        "saved_at": now_utc(),
    }
    append_annotation(folder, record)
    ann_state[rid] = record
    count = sum(len(v) for v in sorted_decisions.values())
    return {"trial_id": rid, "saved": True, "decisions": count}


def set_flag(folder: Path, entries: dict, ann_state: dict, rid: str, reason: str | None) -> dict:
    item = read_record(folder, entries, rid)
    existing = ann_state.get(rid)
    if existing and existing.get("reviewed"):
        raise ValueError(f"{rid}: cannot flag/unflag an already reviewed trajectory")
    if reason is not None:
        reason = reason.strip()
        if not reason:
            raise ValueError("Flag reason must be nonempty")
    record = {
        "trial_id": rid,
        "task": item["task"],
        "category": item.get("category"),
        "model": item.get("model"),
        "harness": item.get("harness"),
        "resolved": item.get("resolved"),
        "step_count": item["step_count"],
        "reviewed": False,
        "flag": reason,
        "decisions": {},
        "saved_at": now_utc(),
    }
    append_annotation(folder, record)
    ann_state[rid] = record
    return {"trial_id": rid, "flag": reason}


def build_status(entries: dict, ann_state: dict, task_filter: str | None = None) -> dict:
    scoped = filter_entries_by_task(entries, task_filter)
    total = len(scoped)
    reviewed = sum(1 for rid in scoped if ann_state.get(rid, {}).get("reviewed"))
    flagged = sum(
        1 for rid in scoped
        if not ann_state.get(rid, {}).get("reviewed") and ann_state.get(rid, {}).get("flag")
    )
    pending = total - reviewed - flagged
    out = {
        "total": total,
        "reviewed": reviewed,
        "flagged": flagged,
        "pending": pending,
    }
    if task_filter:
        out["task"] = task_filter
    return out


def build_summary(entries: dict, ann_state: dict, task_filter: str | None = None) -> dict:
    scoped = filter_entries_by_task(entries, task_filter)
    status = build_status(entries, ann_state, task_filter=task_filter)
    cats = Counter()
    vis = Counter()
    by_harness = defaultdict(Counter)
    per_traj = []
    for rid in scoped:
        st = ann_state.get(rid)
        if not st or not st.get("reviewed"):
            continue
        harness = st.get("harness") or scoped[rid].get("harness") or "unknown"
        n = 0
        for events in st.get("decisions", {}).values():
            for ev in events:
                cats[ev["c"]] += 1
                vis[ev["v"]] += 1
                by_harness[harness][ev["v"]] += 1
                n += 1
        per_traj.append(n)

    total_dec = sum(per_traj)
    return {
        **status,
        "decisions": total_dec,
        "mean_decisions": round(statistics.mean(per_traj), 3) if per_traj else 0.0,
        "median_decisions": statistics.median(per_traj) if per_traj else 0.0,
        "by_category": {f"D{i}": cats[f"D{i}"] for i in range(1, 9)},
        "by_visibility": {
            "Explicit": vis["Explicit"],
            "Contextual": vis["Contextual"],
        },
        "by_harness": {
            h: {
                "Explicit": by_harness[h]["Explicit"],
                "Contextual": by_harness[h]["Contextual"],
                "total": by_harness[h]["Explicit"] + by_harness[h]["Contextual"],
            }
            for h in sorted(by_harness)
        },
    }


def merge_dataset(folder: Path, entries: dict, ann_state: dict, output_path: Path) -> dict:
    """Combine read-only trajectories.jsonl + annotations.jsonl into one merged JSONL."""
    written = 0
    reviewed = 0
    with (folder / DATA).open("rb") as src, output_path.open("wb") as out:
        for line in src:
            if not line.strip():
                continue
            item = json.loads(line)
            rid = item["trial_id"]
            st = ann_state.get(rid)
            decisions = st.get("decisions", {}) if (st and st.get("reviewed")) else {}
            item["reviewed"] = bool(st and st.get("reviewed"))
            item["flag"] = st.get("flag") if st else None
            for step in item["steps"]:
                step["annotations"] = decisions.get(str(step["s"]), [])
            out.write(encoded(item))
            written += 1
            if item["reviewed"]:
                reviewed += 1
    return {"output": str(output_path), "written": written, "reviewed": reviewed}


def build_tasks(entries: dict, ann_state: dict, pending_only: bool = False) -> list[dict]:
    order = []
    counts = defaultdict(lambda: [0, 0, 0])  # total, reviewed, flagged
    for rid, meta in entries.items():
        slug = meta.get("task", "").split("/")[-1]
        if slug not in counts:
            order.append(slug)
        c = counts[slug]
        c[0] += 1
        st = ann_state.get(rid)
        if st and st.get("reviewed"):
            c[1] += 1
        elif st and st.get("flag"):
            c[2] += 1
    rows = []
    for slug in order:
        tot, rev, flg = counts[slug]
        pend = tot - rev - flg
        if pending_only and pend == 0:
            continue
        rows.append({"task": slug, "total": tot, "reviewed": rev, "flagged": flg, "pending": pend})
    return rows


def emit(obj) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Terminal-Bench 2.1 annotation helper")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_status = sub.add_parser("status", help="Show review progress counts")
    p_status.add_argument("--task", help="Filter progress to a single task slug or full name")

    p_summary = sub.add_parser("summary", help="Show taxonomy and visibility summary across reviewed trajectories")
    p_summary.add_argument("--task", help="Filter summary to a single task slug or full name")

    p_tasks = sub.add_parser("tasks", help="List per-task progress counts in queue order")
    p_tasks.add_argument("--pending", action="store_true", help="Show only tasks with pending trajectories")

    sub.add_parser("reindex", help="Rebuild index.json from trajectories.jsonl")

    p_next = sub.add_parser("next", help="Print the next unreviewed trajectory")
    p_next.add_argument("--task", help="Restrict to a single task slug or full name")

    p_get = sub.add_parser("get", help="Print a trajectory by trial_id")
    p_get.add_argument("trial_id")
    p_get.add_argument("--steps", nargs=2, type=int, metavar=("FIRST", "LAST"))

    p_save = sub.add_parser("save", help="Validate and append a completed trajectory review")
    src_grp = p_save.add_mutually_exclusive_group(required=True)
    src_grp.add_argument("--stdin", action="store_true")
    src_grp.add_argument("--file", type=Path)
    p_save.add_argument("--next", action="store_true", dest="show_next")
    p_save.add_argument("--task", help="When used with --next, return the next pending trajectory in this task")

    p_flag = sub.add_parser("flag", help="Flag an unreadable trajectory")
    p_flag.add_argument("trial_id")
    p_flag.add_argument("reason")
    p_flag.add_argument("--next", action="store_true", dest="show_next")
    p_flag.add_argument("--task", help="When used with --next, return the next pending trajectory in this task")

    p_unflag = sub.add_parser("unflag", help="Clear a flag on a trajectory")
    p_unflag.add_argument("trial_id")

    p_merge = sub.add_parser("merge", help="Export merged trajectories + annotations JSONL")
    p_merge.add_argument("--output", type=Path, default=FOLDER / "merged_trajectories.jsonl")

    args = parser.parse_args(argv)
    folder = FOLDER

    with locked(folder):
        if args.cmd == "reindex":
            idx = reindex(folder)
            emit({"reindexed": len(idx["records"])})
            return 0

        entries = get_index(folder)["records"]
        ann_state = load_annotations(folder, entries)

        if args.cmd == "status":
            emit(build_status(entries, ann_state, task_filter=args.task))
        elif args.cmd == "summary":
            emit(build_summary(entries, ann_state, task_filter=args.task))
        elif args.cmd == "tasks":
            emit(build_tasks(entries, ann_state, pending_only=args.pending))
        elif args.cmd == "next":
            rec = next_record(folder, entries, ann_state, task_filter=args.task)
            emit(rec if rec is not None else {"done": True, **build_status(entries, ann_state, task_filter=args.task)})
        elif args.cmd == "get":
            bounds = tuple(args.steps) if args.steps else None
            emit(review_view(read_record(folder, entries, args.trial_id), bounds=bounds))
        elif args.cmd == "save":
            raw_text = sys.stdin.read() if args.stdin else args.file.read_text(encoding="utf-8-sig")
            candidate = json.loads(raw_text)
            res = save_review(folder, entries, ann_state, candidate)
            if args.show_next:
                res["next"] = next_record(folder, entries, ann_state, task_filter=args.task)
            emit(res)
        elif args.cmd == "flag":
            res = set_flag(folder, entries, ann_state, args.trial_id, args.reason)
            if args.show_next:
                res["next"] = next_record(folder, entries, ann_state, task_filter=args.task)
            emit(res)
        elif args.cmd == "unflag":
            emit(set_flag(folder, entries, ann_state, args.trial_id, None))
        elif args.cmd == "merge":
            emit(merge_dataset(folder, entries, ann_state, args.output))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        sys.stderr.write(f"Error: {exc}\n")
        raise SystemExit(1)
