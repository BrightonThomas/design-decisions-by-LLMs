"""Normalize Terminal-Bench 2.1 downloads into the unified trajectory schema.

Terminal-Bench 2.1 uses the Agent Trajectory Interchange Format (ATIF).
Unrecognized or malformed records are reported and skipped so a single bad
trajectory does not interrupt corpus processing.

Usage:
    python -m zest.parse --source tbench21
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path

from .paths import NORMALIZED_DIR, RAW_TBENCH21, ensure_dirs
from .schema import Step, Trajectory, write_jsonl

MAX_FIELD_CHARS = 20_000  # keep pathological observations from bloating the corpus

# Synthetic wrapper messages emitted by some harnesses on tool-call steps.
_BOILERPLATE_MSG_RE = re.compile(
    r"^(?:\(tool use\)|Executed\s+\S+\s+\S+)$",
    re.IGNORECASE,
)

# Low-level tool execution plumbing keys that carry no design-decision signal.
_IGNORED_ARG_KEYS = frozenset(
    {
        "description",
        "yield_time_ms",
        "max_output_tokens",
        "session_id",
        "duration",
        "timeout",
        "timeoutBehavior",
        "hardTimeout",
        "toolCallId",
        "conversationId",
        "fileOutputThresholdBytes",
        "skipApproval",
        "isBackground",
        "is_background",
        "run_in_background",
        "dangerouslyDisableSandbox",
        "hasInputRedirect",
        "hasOutputRedirect",
        "parsingResult",
        "simpleCommands",
        "replace_all",
        "allow_multiple",
        "expected_replacements",
        "headLimit",
        "offset",
        "limit",
        "start_line",
        "end_line",
        "caseInsensitive",
        "multiline",
        "action_type",
        "cell_id",
        "max_tokens",
        "max_results",
        "wait_for_previous",
        "closeStdin",
        "workdir",
        "workingDirectory",
    }
)

# Natural-language planning/topic keys routed into `thought`.
_THOUGHT_ARG_KEYS = (
    "description",
    "title",
    "strategic_intent",
    "summary",
    "instruction",
    "plan",
    "todos",
)

# Direct command/code payload keys formatted cleanly as `<fn> <payload>`.
_PRIMARY_COMMAND_KEYS = (
    "command",
    "cmd",
    "keystrokes",
    "input",
    "chars",
    "patch",
    "code",
)

_PATH_KEYS = ("file_path", "path", "dir_path", "target_file", "filename", "file")


def _clip(text) -> str | None:
    if text is None:
        return None
    s = str(text)
    if len(s) > MAX_FIELD_CHARS:
        return s[:MAX_FIELD_CHARS] + f"\n...[clipped {len(s) - MAX_FIELD_CHARS} chars]"
    return s


def _clean_agent_message(message) -> str | None:
    """Return user-facing agent prose, filtering out synthetic tool-use wrappers."""
    if not isinstance(message, str):
        return None
    stripped = message.strip()
    if not stripped or _BOILERPLATE_MSG_RE.match(stripped):
        return None
    return stripped


def _is_env_context_prompt(message) -> bool:
    """Detect wrapper user turns (e.g. Codex <environment_context>) that precede the task prompt."""
    if not isinstance(message, str):
        return False
    stripped = message.strip()
    if not stripped:
        return True
    if stripped.startswith("<environment_context>") and stripped.endswith("</environment_context>"):
        return True
    if stripped.startswith("<environment_context>") and len(stripped) < 500:
        return True
    return False


def _format_value(value) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def _extract_arg_thought(args: dict) -> str | None:
    """Extract natural-language planning/intent fields from tool arguments."""
    parts: list[str] = []
    for key in _THOUGHT_ARG_KEYS:
        val = args.get(key)
        if val in (None, "", [], {}):
            continue
        text = _format_value(val).strip()
        if not text:
            continue
        if key == "description":
            parts.append(text)
        else:
            parts.append(f"{key}: {text}")
    return "\n".join(parts) if parts else None


def _combine_thought(*parts: str | None) -> str | None:
    cleaned: list[str] = []
    for part in parts:
        if not part:
            continue
        text = part.strip()
        if not text:
            continue
        if any(text == existing or text in existing for existing in cleaned):
            continue
        cleaned.append(text)
    return _clip("\n".join(cleaned)) if cleaned else None


def _format_tool_action(fn: str, args: dict) -> str | None:
    """Format a tool call into a readable action string without dropping core payloads."""
    fn_clean = fn.strip()
    if not isinstance(args, dict) or not args:
        return _clip(fn_clean) if fn_clean else None

    # 1. Direct command / keystrokes / input / patch / code tools.
    for key in _PRIMARY_COMMAND_KEYS:
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            payload = val.rstrip("\n") if key == "keystrokes" else val
            return _clip(f"{fn_clean} {payload}".strip())

    # 2. File write / edit / read / search tools.
    path_val = next((args[k] for k in _PATH_KEYS if isinstance(args.get(k), str) and args[k].strip()), None)
    content = args.get("content") if isinstance(args.get("content"), str) and args["content"] else None
    old_str = args.get("old_string") if isinstance(args.get("old_string"), str) else None
    new_str = args.get("new_string") if isinstance(args.get("new_string"), str) else None

    if path_val is not None or content is not None or new_str is not None:
        header = f"{fn_clean} {path_val}".strip() if path_val else fn_clean
        sections = [header] if header else []
        if content is not None:
            sections.append(content)
        elif old_str is not None or new_str is not None:
            if old_str:
                sections.append(f"--- old\n{old_str}")
            if new_str is not None:
                sections.append(f"+++ new\n{new_str}")
        # Preserve any additional non-metadata search/filter args (e.g., pattern, glob).
        used = set(_PATH_KEYS) | {"content", "old_string", "new_string"} | _IGNORED_ARG_KEYS | set(_THOUGHT_ARG_KEYS)
        extras = [
            f"{k}={_format_value(v)}"
            for k, v in args.items()
            if k not in used and v not in (None, "", False, [], {})
        ]
        if extras:
            sections.append(" ".join(extras))
        return _clip("\n".join(sections)) if sections else None

    # 3. Remaining non-metadata, non-thought arguments (e.g. query, pattern, url).
    skip = _IGNORED_ARG_KEYS | set(_THOUGHT_ARG_KEYS)
    remaining = {
        k: v
        for k, v in args.items()
        if k not in skip and v not in (None, "", False, [], {})
    }
    if remaining:
        if len(remaining) == 1:
            only_val = _format_value(next(iter(remaining.values())))
            return _clip(f"{fn_clean} {only_val}".strip())
        formatted = " ".join(f"{k}={_format_value(v)}" for k, v in remaining.items())
        return _clip(f"{fn_clean} {formatted}".strip())

    return _clip(fn_clean) if fn_clean else None


# ------------------------------------------------------- ATIF (Terminal-Bench)

def is_atif(obj) -> bool:
    """ATIF = Agent Trajectory Interchange Format, used by tbench.ai leaderboard
    trajectory downloads (schema_version like 'ATIF-v1.6')."""
    return isinstance(obj, dict) and str(obj.get("schema_version", "")).upper().startswith("ATIF")


def _atif_observation(step: dict) -> str | None:
    """Observation sits at the STEP level (sibling of tool_calls) as
    observation.results[].content, and is the environment's reply to the
    step's tool call(s)."""
    obs = step.get("observation") or {}
    results = obs.get("results") if isinstance(obs, dict) else None
    if not results:
        return None
    parts = [str(r.get("content", "")) for r in results if isinstance(r, dict)]
    return _clip("\n".join(p for p in parts if p)) or None


def _parse_ts(ts) -> datetime | None:
    if not isinstance(ts, str) or not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def atif_trajectory(obj: dict, fallback_id: str, source: str = "tbench21") -> Trajectory | None:
    """Normalize one ATIF document into a unified Trajectory.

    Preserves the native ATIF turn structure (1 raw ATIF agent step = 1 Step)
    and retains the original ATIF ``step_id`` as ``Step.index``:

    - system step  -> meta['system_prompt'] (once), not an agent step
    - user steps   -> first non-wrapper user turn -> meta['task_prompt']
      (wrapper turns like Codex <environment_context> go to meta['environment_context'])
    - agent step   -> one Step keeping the raw ATIF ``step_id``:
      * thought = user-facing raw['message'] (excluding synthetic tool wrappers)
        combined with any natural-language tool fields (description, plan, title,
        summary, strategic_intent, etc.) from that turn's tool calls
      * action  = formatted tool call(s) from that turn (numbered when a turn
        contains multiple tool calls)
      * observation = nested results content for that turn

    Provider-specific ``reasoning_content`` (internal chain-of-thought exposed by
    only a subset of models) is intentionally excluded to keep trace visibility
    comparable across models.

    Every raw step (system/user/agent alike) carries an ATIF ``timestamp``.
    Trajectory-level ``duration_seconds`` is the span between the earliest and
    latest parseable timestamp across ALL raw steps (including system/user), so
    it reflects the true wall-clock length of the whole run.
    """
    raw_steps = obj.get("steps")
    if not isinstance(raw_steps, list):
        return None

    agent_info = obj.get("agent") or {}
    meta: dict = {
        "schema_version": obj.get("schema_version"),
        "session_id": obj.get("session_id"),
        "total_tokens": (obj.get("final_metrics") or {}).get("total_tokens"),
    }

    steps: list[Step] = []
    all_ts: list[datetime] = []
    for raw_pos, raw in enumerate(raw_steps):
        if not isinstance(raw, dict):
            continue
        step_source = raw.get("source")
        message = raw.get("message")
        tool_calls = raw.get("tool_calls") or []
        ts = raw.get("timestamp")
        parsed_ts = _parse_ts(ts)
        if parsed_ts is not None:
            all_ts.append(parsed_ts)

        if step_source == "system":
            meta.setdefault("system_prompt", _clip(message))
            continue
        if step_source == "user":
            # Skip wrapper turns (e.g. Codex <environment_context>) so the real
            # task instruction becomes task_prompt; keep wrapper in meta.
            if _is_env_context_prompt(message):
                if isinstance(message, str) and message.strip():
                    meta.setdefault("environment_context", _clip(message))
            else:
                meta.setdefault("task_prompt", _clip(message))
            continue

        # Agent step: keep 1 raw ATIF turn = 1 Step with original ATIF step_id.
        raw_sid = raw.get("step_id")
        step_index = raw_sid if (type(raw_sid) is int and raw_sid >= 0) else raw_pos
        if steps and step_index <= steps[-1].index:
            step_index = steps[-1].index + 1

        clean_msg = _clean_agent_message(message)
        valid_tcs = [tc for tc in tool_calls if isinstance(tc, dict)]
        step_obs = _atif_observation(raw)

        if valid_tcs:
            thought_parts: list[str | None] = [clean_msg]
            action_parts: list[str] = []
            for tc in valid_tcs:
                args = tc.get("arguments") or {}
                if not isinstance(args, dict):
                    args = {}
                fn = tc.get("function_name") or ""
                thought_parts.append(_extract_arg_thought(args))
                act = _format_tool_action(fn, args)
                if act:
                    action_parts.append(act)

            thought = _combine_thought(*thought_parts)
            if len(action_parts) == 1:
                action = _clip(action_parts[0])
            elif action_parts:
                action = _clip(
                    "\n\n".join(f"[{k}] {part}" for k, part in enumerate(action_parts, 1))
                )
            else:
                action = None

            steps.append(
                Step(
                    index=step_index,
                    thought=thought,
                    action=action,
                    observation=step_obs,
                    timestamp=ts,
                )
            )
        elif clean_msg or step_obs:
            steps.append(
                Step(
                    index=step_index,
                    thought=_clip(clean_msg),
                    observation=step_obs,
                    timestamp=ts,
                )
            )

    if "task_prompt" not in meta and "environment_context" in meta:
        meta["task_prompt"] = meta["environment_context"]

    if not steps:
        return None

    duration = (max(all_ts) - min(all_ts)).total_seconds() if len(all_ts) >= 2 else None
    if duration is not None and duration < 1.0:
        duration = 1.0  # some ATIF exports batch-write near-identical timestamps

    return Trajectory(
        source=source,
        agent=str(agent_info.get("name") or "unknown"),
        model=agent_info.get("model_name"),
        task_id=str(obj.get("session_id") or fallback_id),
        resolved=None,  # ATIF carries no pass/fail; outcome unknown
        steps=steps,
        duration_seconds=duration,
        meta=meta,
    )


# ------------------------------------------------------------------- sources


def parse_tbench21() -> list[Trajectory]:
    """Parse Terminal-Bench 2.1 trajectories mined from the Harbor hub into
    `data/raw/tbench2.1/<agent>__<model>/<trialId>-traj.json` (ATIF-v1.7).
    Applies the `_rewards.json` map (trial_id -> reward) to set `resolved`,
    and `_task_names.json` (trial_id -> task name) to set `task_id` -- the
    task name is the real, cross-agent-stable identifier; trial_id itself is
    unique per run/attempt and can never show overlap across agents."""
    base = RAW_TBENCH21
    out, skipped = [], []
    if not base.exists():
        _report("tbench21", out, skipped)
        return out

    rewards = {}
    rewards_file = base / "_rewards.json"
    if rewards_file.exists():
        try:
            rewards = json.loads(rewards_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass

    task_names = {}
    task_names_file = base / "_task_names.json"
    if task_names_file.exists():
        try:
            task_names = json.loads(task_names_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass

    for f in sorted(base.rglob("*-traj.json")):
        try:
            obj = json.loads(f.read_text(encoding="utf-8", errors="replace"))
        except json.JSONDecodeError:
            skipped.append(f.name)
            continue
        if not is_atif(obj):
            skipped.append(f.name)
            continue
        trial_id = f.stem.replace("-traj", "")
        traj = atif_trajectory(obj, fallback_id=trial_id, source="tbench21")
        if traj is None:
            skipped.append(f.name)
            continue
        traj.task_id = task_names.get(trial_id, trial_id)
        traj.meta["file"] = f.name
        traj.meta["entry"] = f.parent.name
        if trial_id in rewards:
            traj.resolved = rewards[trial_id] >= 1
            traj.meta["reward"] = rewards[trial_id]
        out.append(traj)
    _report("tbench21", out, skipped)
    return out


# --------------------------------------------------------------------- CLI

def _report(source: str, out: list, skipped: list) -> None:
    print(f"[{source}] parsed {len(out)} trajectories, skipped {len(skipped)} unrecognized files/records")
    for name in skipped[:10]:
        print(f"  skipped: {name}")
    if len(skipped) > 10:
        print(f"  ... and {len(skipped) - 10} more")


PARSERS = {
    "tbench21": parse_tbench21,
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", choices=[*PARSERS, "all"], default="tbench21")
    args = ap.parse_args()

    ensure_dirs()
    sources = list(PARSERS) if args.source == "all" else [args.source]
    for src in sources:
        trajectories = PARSERS[src]()
        if trajectories:
            path = NORMALIZED_DIR / f"{src}.jsonl"
            n = write_jsonl(trajectories, path)
            print(f"[{src}] wrote {n} -> {path}\n")
        else:
            print(f"[{src}] nothing to write (no raw data downloaded yet?)\n")
    print("Next: python -m zest.stats")


if __name__ == "__main__":
    main()
