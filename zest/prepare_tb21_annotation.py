"""Prepare and checkpoint Terminal-Bench 2.1 annotations without calling a model."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "curated" / "terminal_bench_2_1" / "trajectories.jsonl"
DEFAULT_OUTPUT = ROOT / "Final Output"
DEFAULT_CATEGORY_SOURCE = (
    ROOT.parent / "TerminalBenchAnalysis-main" / "data" / "processed_live"
    / "longitudinal" / "trajectory_longitudinal.csv"
)
INPUT_NAME = "trajectories.jsonl"
INDEX_NAME = "index.json"
ID_PATTERN = re.compile(r"tbench21:[A-Za-z0-9_-]+")
FIELDS = {"thought": "t", "action": "a", "observation": "o"}
TAXONOMY = {f"D{i}" for i in range(1, 9)}
VISIBILITY = {"Explicit", "Contextual"}
SCIENCE_IT_CATEGORIES = (
    "data-processing", "data-querying", "data-science", "debugging",
    "machine-learning", "model-training", "optimization", "scientific-computing",
    "software-engineering", "video-processing",
)


def json_line(value):
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def compact_record(raw):
    record_id = raw.get("id")
    if raw.get("source") != "tbench21" or not isinstance(record_id, str) or not ID_PATTERN.fullmatch(record_id):
        raise ValueError("Non-TB2.1 record or invalid trajectory ID")
    task, prompt = raw.get("task_id"), (raw.get("meta") or {}).get("task_prompt")
    if not isinstance(task, str) or not task.strip() or not isinstance(prompt, str) or not prompt.strip():
        raise ValueError(f"{record_id}: missing task or prompt")
    steps = []
    for step in raw.get("steps") or []:
        s = step.get("index")
        if type(s) is not int or s < 0 or (steps and s <= steps[-1]["s"]):
            raise ValueError(f"{record_id}: steps must have increasing original indices")
        compact = {"s": s}
        for field, short in FIELDS.items():
            value = step.get(field)
            if value is not None and not isinstance(value, str):
                raise ValueError(f"{record_id}: non-text step field {field}")
            if value:
                compact[short] = value
        steps.append(compact)
    if not steps or not any(len(step) > 1 for step in steps):
        raise ValueError(f"{record_id}: no usable trajectory content")
    return {"id": record_id, "task": task, "prompt": prompt, "steps": steps}


def prepare(folder):
    folder.mkdir(parents=True, exist_ok=True)
    if any((folder / name).exists() for name in (INPUT_NAME, INDEX_NAME, "annotations")):
        raise ValueError("Prepared files or checkpoints already exist; use a new output folder to rebuild")
    stats = Counter()
    tasks = set()
    entries = {}
    with TemporaryDirectory(dir=folder) as stage_dir:
        stage = Path(stage_dir)
        offset = 0
        with SOURCE.open("rb") as source, (stage / INPUT_NAME).open("wb") as output:
            for line_no, line in enumerate(source, 1):
                if not line.strip():
                    continue
                try:
                    raw = json.loads(line)
                    item = compact_record(raw)
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"Curated input line {line_no}: {exc}") from exc
                record_id = item["id"]
                if record_id in entries:
                    raise ValueError(f"Duplicate trajectory ID: {record_id}")
                payload = json_line(item)
                resolved = raw.get("resolved")
                if resolved is not None and type(resolved) is not bool:
                    raise ValueError(f"{record_id}: invalid outcome")
                steps = item["steps"]
                clipped = sum(any("\n...[clipped " in v for k, v in step.items() if k != "s") for step in steps)
                entries[record_id] = {
                    "offset": offset, "bytes": len(payload), "task": item["task"],
                    "step_count": len(steps), "harness": raw.get("agent"),
                    "model": raw.get("model"), "resolved": resolved,
                }
                output.write(payload)
                offset += len(payload)
                tasks.add(item["task"])
                stats["steps"] += len(steps)
                stats["preclipped_steps"] += clipped
                stats["runs_with_preclipped_steps"] += bool(clipped)
                stats[{True: "resolved", False: "unresolved", None: "outcome_unknown"}[resolved]] += 1
                stats["max_record_bytes"] = max(stats["max_record_bytes"], len(payload))
        if not entries:
            raise ValueError("Input contains no trajectories")
        counts = {"trajectories": len(entries), "tasks": len(tasks), "jsonl_bytes": offset, **stats}
        index = {
            "format_version": 1, "benchmark": "terminal_bench_2_1",
            "source": SOURCE.relative_to(ROOT).as_posix(), "counts": counts, "records": entries,
        }
        (stage / INDEX_NAME).write_bytes(json_line(index))
        os.replace(stage / INPUT_NAME, folder / INPUT_NAME)
        os.replace(stage / INDEX_NAME, folder / INDEX_NAME)
    (folder / "annotations").mkdir()
    return counts


def read_record(folder, entries, record_id):
    if record_id not in entries:
        raise ValueError(f"Unknown trajectory ID: {record_id}")
    entry = entries[record_id]
    with (folder / INPUT_NAME).open("rb") as source:
        source.seek(entry["offset"])
        item = json.loads(source.read(entry["bytes"]))
    if item.get("id") != record_id:
        raise ValueError("Trajectory file no longer matches its index")
    return item


def result_path(folder, record_id, directory="annotations"):
    if not ID_PATTERN.fullmatch(record_id):
        raise ValueError("Invalid trajectory ID")
    return folder / directory / (record_id.split(":", 1)[1] + ".json")


def validate_result(result, item):
    if not isinstance(result, dict) or set(result) != {"id", "d"} or result["id"] != item["id"]:
        raise ValueError("Result must contain only 'id' (matching the input) and 'd'")
    decisions = result["d"]
    if not isinstance(decisions, dict):
        raise ValueError("'d' must group decisions by step; use {} only after a complete review with no decisions")
    indices = {str(step["s"]) for step in item["steps"]}
    for step, events in decisions.items():
        if step not in indices:
            raise ValueError(f"Unknown recorded step: {step}")
        if not isinstance(events, list) or not events:
            raise ValueError(f"Step {step}: expected a nonempty list of decisions")
        for i, decision in enumerate(events, 1):
            ref = f"Step {step}, decision {i}"
            if not isinstance(decision, dict) or set(decision) != {"c", "v", "t"}:
                raise ValueError(f"{ref}: expected only c, v, and t")
            if not isinstance(decision["c"], str) or decision["c"] not in TAXONOMY:
                raise ValueError(f"{ref}: category must be D1–D8")
            if not isinstance(decision["v"], str) or decision["v"] not in VISIBILITY:
                raise ValueError(f"{ref}: visibility must be Explicit or Contextual")
            if not isinstance(decision["t"], str) or not decision["t"].strip():
                raise ValueError(f"{ref}: summary must be nonempty")


def save_result(folder, entries, record_id, result_file):
    target = result_path(folder, record_id)
    if target.exists():
        raise ValueError(f"Already annotated: {record_id}")
    item = read_record(folder, entries, record_id)
    result = json.loads(result_file.read_text(encoding="utf-8-sig"))
    validate_result(result, item)
    try:
        write_checkpoint(target, result)
    except FileExistsError as exc:
        raise ValueError(f"Already annotated: {record_id}") from exc


def write_checkpoint(target, payload, *, pretty=False):
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = None
    try:
        with NamedTemporaryFile(mode="wb", dir=target.parent, suffix=".tmp", delete=False) as file:
            stage = Path(file.name)
            if pretty:
                file.write((json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
            else:
                file.write(json_line(payload))
            file.flush()
            os.fsync(file.fileno())
        publish_new_file(stage, target)
    finally:
        if stage is not None:
            stage.unlink(missing_ok=True)


def publish_new_file(stage, target):
    # On Windows rename publishes the complete file without replacing an existing file.
    if os.name == "nt":
        os.rename(stage, target)
    else:
        os.link(stage, target)


def checkpoint_ids(folder, entries, directory):
    return {
        f"tbench21:{path.stem}" for path in (folder / directory).glob("*.json")
        if f"tbench21:{path.stem}" in entries and path.is_file()
    }


def flag_result(folder, entries, record_id, reason):
    if record_id not in entries:
        raise ValueError(f"Unknown trajectory ID: {record_id}")
    if result_path(folder, record_id).exists():
        raise ValueError(f"Already annotated: {record_id}")
    reason = reason.strip()
    if not reason:
        raise ValueError("Provide a short reason for deferring the trajectory")
    target = result_path(folder, record_id, "flagged")
    try:
        write_checkpoint(target, {"id": record_id, "reason": reason, "utc": datetime.now(timezone.utc).isoformat()})
    except FileExistsError:
        # Defer once; keep the original explanation for later investigation.
        pass
    return {"flagged": record_id}


def build_subset(
    entries, category_source, target, included_categories, included_tasks=None,
    *, known_outcomes_only=False,
):
    """Join downloaded category metadata once per task, then count all local attempts."""
    categories = {}
    with category_source.open(encoding="utf-8-sig", newline="") as source:
        rows = csv.DictReader(source)
        required = {"benchmark", "file_run_id", "category"}
        if not required.issubset(rows.fieldnames or []):
            raise ValueError("Category metadata is missing required columns")
        for row in rows:
            if row["benchmark"] != "terminal_bench_2_1":
                continue
            entry = entries.get(f"tbench21:{row['file_run_id']}")
            category = (row["category"] or "").strip()
            if entry is None or not category:
                continue
            task = entry["task"]
            if categories.setdefault(task, category) != category:
                raise ValueError(f"Conflicting source categories for {task}")
    counts = Counter(entry["task"] for entry in entries.values())
    if missing := sorted(counts.keys() - categories.keys()):
        raise ValueError(f"Missing task categories: {', '.join(missing)}")
    inventory = {
        task: {"category": categories[task], "trajectories": counts[task]}
        for task in sorted(counts)
    }
    manifest = {
        "benchmark": "terminal_bench_2_1",
        "tasks": inventory,
    }
    if included_tasks is not None:
        included = {task if "/" in task else f"terminal-bench/{task}" for task in included_tasks}
        if unknown := sorted(included - inventory.keys()):
            raise ValueError(f"Unknown tasks: {', '.join(unknown)}")
        selected = sorted(included)
        manifest["included_tasks"] = selected
    else:
        included = set(included_categories)
        if unknown := sorted(included - set(categories.values())):
            raise ValueError(f"Unknown task categories: {', '.join(unknown)}")
        selected = [task for task in inventory if categories[task] in included]
        manifest["included_categories"] = sorted(included)
    if known_outcomes_only:
        manifest["known_outcomes_only"] = True
    filtered = select_entries(entries, manifest)
    # Keep the filter easy to inspect and edit. Never replace an existing selection.
    if target.exists():
        raise ValueError(f"Selection already exists: {target}")
    try:
        write_checkpoint(target, manifest, pretty=True)
    except FileExistsError as exc:
        raise ValueError(f"Selection already exists: {target}") from exc
    return {
        "file": str(target), "tasks": len(selected),
        "trajectories": len(filtered),
    }


def filter_entries(entries, subset_path):
    subset = json.loads(subset_path.read_bytes())
    return select_entries(entries, subset)


def select_entries(entries, subset):
    if subset.get("benchmark") != "terminal_bench_2_1":
        raise ValueError("Selection must describe Terminal-Bench 2.1")
    inventory = subset["tasks"]
    counts = Counter(entry["task"] for entry in entries.values())
    if set(counts) != set(inventory) or any(
        inventory[task]["trajectories"] != count for task, count in counts.items()
    ):
        raise ValueError("Selection inventory does not match this trajectory index")
    if ("included_tasks" in subset) == ("included_categories" in subset):
        raise ValueError("Selection must list either included_tasks or included_categories")
    if "included_tasks" in subset:
        selected = set(subset["included_tasks"])
        if not selected or selected - counts.keys():
            raise ValueError("Selection must list valid task IDs from the inventory")
    else:
        categories = set(subset["included_categories"])
        if not categories or categories - {task["category"] for task in inventory.values()}:
            raise ValueError("Selection must list valid categories from the inventory")
        selected = {task for task, details in inventory.items() if details["category"] in categories}
    known_only = subset.get("known_outcomes_only", False)
    if type(known_only) is not bool:
        raise ValueError("known_outcomes_only must be a boolean")
    return {
        record_id: entry for record_id, entry in entries.items()
        if entry["task"] in selected
        and (not known_only or type(entry.get("resolved")) is bool)
    }


def export_subset(folder, entries, subset_path):
    """Copy selected JSONL records verbatim without exposing outcome metadata."""
    if not entries:
        raise ValueError("No matching trajectories to export")
    target = folder / f"trajectories.{subset_path.stem}.jsonl"
    if target.exists():
        raise ValueError(f"Subset export already exists: {target}")
    with TemporaryDirectory(dir=folder) as stage_dir:
        stage = Path(stage_dir) / target.name
        with (folder / INPUT_NAME).open("rb") as source, stage.open("wb") as output:
            for record_id, entry in entries.items():
                source.seek(entry["offset"])
                line = source.read(entry["bytes"])
                if not line.endswith(b"\n") or json.loads(line).get("id") != record_id:
                    raise ValueError(f"Trajectory input and index do not match at {record_id}")
                output.write(line)
        publish_new_file(stage, target)
    return {
        "file": str(target), "tasks": len({entry["task"] for entry in entries.values()}),
        "trajectories": len(entries),
    }


def collect(folder, entries, completed, subset_path=None):
    if not completed:
        raise ValueError("No saved annotations to collect")
    target = folder / (f"annotations.{subset_path.stem}.jsonl" if subset_path else "annotations.jsonl")
    with TemporaryDirectory(dir=folder) as stage_dir:
        stage = Path(stage_dir) / target.name
        with stage.open("wb") as output:
            for record_id in entries:
                if record_id not in completed:
                    continue
                result = json.loads(result_path(folder, record_id).read_bytes())
                validate_result(result, read_record(folder, entries, record_id))
                output.write(json_line(result))
        os.replace(stage, target)
    return {"exported": len(completed), "pending": len(entries) - len(completed), "file": str(target)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--subset", type=Path, help="optional task selection JSON")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "status", "collect", "flagged", "export-subset"):
        commands.add_parser(name)
    next_command = commands.add_parser("next")
    next_command.add_argument("--id-only", action="store_true", help="show ID and size without the trace")
    get = commands.add_parser("get")
    get.add_argument("id")
    get.add_argument("--steps", nargs=2, metavar=("FIRST", "LAST"), type=int, help="inclusive original step range")
    save = commands.add_parser("save")
    save.add_argument("id")
    save.add_argument("result_file", type=Path)
    flag = commands.add_parser("flag", help="set aside an unfinished trajectory and record why")
    flag.add_argument("id")
    flag.add_argument("reason")
    build = commands.add_parser("build-subset", help="build a task inventory and selection")
    build.add_argument("file", type=Path, help="new selection JSON path")
    build.add_argument("--category-source", type=Path, default=DEFAULT_CATEGORY_SOURCE)
    build.add_argument("--known-outcomes-only", action="store_true")
    scope = build.add_mutually_exclusive_group()
    scope.add_argument("--categories", nargs="+")
    scope.add_argument("--tasks", nargs="+", help="explicit task IDs or short task names")
    args = parser.parse_args()
    folder = args.output
    try:
        if args.subset is not None and args.command in {"prepare", "build-subset"}:
            raise ValueError("--subset cannot be used with prepare or build-subset")
        if args.command == "export-subset" and args.subset is None:
            raise ValueError("export-subset requires --subset")
        if args.command == "prepare":
            result = prepare(folder)
        else:
            index = json.loads((folder / INDEX_NAME).read_bytes())
            entries = index["records"]
            if args.subset is not None:
                entries = filter_entries(entries, args.subset)
            if args.command == "build-subset":
                result = build_subset(
                    entries, args.category_source, args.file,
                    args.categories or SCIENCE_IT_CATEGORIES, args.tasks,
                    known_outcomes_only=args.known_outcomes_only,
                )
            elif args.command == "export-subset":
                result = export_subset(folder, entries, args.subset)
            elif args.command == "get":
                result = read_record(folder, entries, args.id)
                if args.steps is not None:
                    first, last = args.steps
                    steps = [step for step in result["steps"] if first <= step["s"] <= last]
                    if not steps:
                        raise ValueError("Requested range contains no recorded steps")
                    result["steps"] = steps
            elif args.command == "save":
                save_result(folder, entries, args.id, args.result_file)
                result = {"saved": args.id}
            elif args.command == "flag":
                result = flag_result(folder, entries, args.id, args.reason)
            else:
                completed = checkpoint_ids(folder, entries, "annotations")
                flagged = checkpoint_ids(folder, entries, "flagged") - completed
                if args.command == "next":
                    excluded = completed | flagged
                    next_id = next((record_id for record_id in entries if record_id not in excluded), None)
                    if next_id is None:
                        result = None
                    elif args.id_only:
                        entry = entries[next_id]
                        result = {"id": next_id, "bytes": entry["bytes"], "step_count": entry["step_count"]}
                    else:
                        result = read_record(folder, entries, next_id)
                elif args.command == "status":
                    result = {
                        "total": len(entries), "completed": len(completed),
                        "pending": len(entries) - len(completed), "flagged": len(flagged),
                        "ready": len(entries) - len(completed) - len(flagged),
                    }
                elif args.command == "flagged":
                    result = [
                        json.loads(result_path(folder, record_id, "flagged").read_bytes())
                        for record_id in sorted(flagged)
                    ]
                else:
                    result = collect(folder, entries, completed, args.subset)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    sys.stdout.buffer.write(json_line(result))


if __name__ == "__main__":
    main()
