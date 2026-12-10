"""Normalize explicit saved inputs. Never discover or scrape private sessions."""

from __future__ import annotations

import json
from typing import Any


def text(value: Any) -> str:
    if value is None:
        return ""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def content_text(content: Any) -> str:
    if not isinstance(content, list):
        return text(content)
    # Images, encrypted reasoning, and binary content are not textual evidence.
    return "\n".join(text(p.get("text")) for p in content if isinstance(p, dict)
                     and p.get("type") in {"text", "input_text", "output_text"})


def analysis_request(value: str) -> bool:
    return value.strip().startswith(("/show_dx", "[DX_ANALYSIS_REQUEST]"))


def normalized(data: dict) -> dict:
    if not isinstance(data.get("steps"), list):
        raise ValueError("Expected a trajectory object with a steps array, not a dataset.")
    steps, ids = [], set()
    for ordinal, raw in enumerate(data["steps"], 1):
        if not isinstance(raw, dict):
            raise ValueError(f"Step {ordinal} must be an object.")
        number = raw.get("step", raw.get("s", raw.get("index", ordinal)))
        if type(number) is not int or number < 0 or number in ids:
            raise ValueError("Step IDs must be unique nonnegative integers in recorded order.")
        ids.add(number)
        item = {"step": number}
        for field, short in (("thought", "t"), ("action", "a"), ("observation", "o")):
            item[field] = text(raw.get(field, raw.get(short)))
        if not any(item[f] for f in ("thought", "action", "observation")):
            raise ValueError(f"Step {number} has no recorded text. Remove empty placeholders explicitly.")
        item["source"] = raw.get("source", {"input_step": number})
        steps.append(item)
    if not steps or not any(s["thought"] or s["action"] for s in steps):
        raise ValueError("No recorded assistant text or tool actions to analyze.")
    return {
        "session_id": text(data.get("session_id") or data.get("trial_id") or "saved-trajectory"),
        "task": text(data.get("task_description") or data.get("prompt") or data.get("task")),
        "harness": text(data.get("harness") or "unknown"),
        "model": text(data.get("model") or "unknown"),
        "steps": steps,
    }


def opencode(data: dict) -> dict:
    exported = data.get("export", data)
    if not isinstance(exported, dict) or not isinstance(exported.get("messages"), list):
        raise ValueError("Expected an OpenCode export with a messages array.")
    steps, requests, excluded, model, ignored = [], [], False, "unknown", set()
    for mi, message in enumerate(exported["messages"]):
        info = message.get("info", message)
        parts = message.get("parts", message.get("content", []))
        role = info.get("role", info.get("type"))
        if role == "user":
            value = content_text(parts) or text(info.get("text"))
            excluded = analysis_request(value) or bool(info.get("metadata", {}).get("dx_analysis_request"))
            if not excluded and value:
                requests.append(value)
            continue
        if role != "assistant" or excluded:
            continue
        model = text(info.get("modelID") or info.get("model") or model)
        for pi, part in enumerate(parts):
            kind = part.get("type", part.get("kind", ""))
            thought = action = observation = ""
            if kind in {"text", "reasoning", "thinking", "message"}:
                thought = content_text(part.get("content")) if isinstance(part.get("content"), list) else text(part.get("text") or part.get("content"))
            elif kind in {"tool", "tool-call", "tool_call"}:
                state = part.get("state") or {}
                name = text(part.get("tool") or part.get("name") or "tool")
                action = name + ": " + text(state.get("input", part.get("input", part.get("arguments"))))
                output = state.get("output", part.get("output", state.get("content")))
                observation = content_text(output) if isinstance(output, list) else text(output)
                error = state.get("error", part.get("error"))
                if error:
                    observation += "\n" + text(error)
            elif kind in {"patch", "edit", "file-change", "file_change"}:
                action = text(part)
            else:
                ignored.add(str(kind))
            if any((thought, action, observation)):
                steps.append({"step": len(steps) + 1, "thought": thought, "action": action,
                              "observation": observation, "source": {"message": mi, "part": pi}})
    result = normalized({"session_id": data.get("session_id") or exported.get("info", {}).get("id"),
                         "task": "\n\n".join(requests), "harness": "opencode", "model": model, "steps": steps})
    result["adapter_notes"] = ["Only recorded text and tool parts are included; no hidden reasoning."]
    if ignored:
        result["adapter_notes"].append("Non-text/unsupported part types omitted: " + ", ".join(sorted(ignored)))
    return result


def codex(records: list[dict]) -> dict:
    """Best-effort adapter for response_item-based saved Codex JSONL logs.

    event_msg duplicates and encrypted reasoning are deliberately not evidence.
    Tool outputs are attached to their corresponding call, not invented steps.
    """
    steps, requests, calls, ignored = [], [], {}, set()
    session_id, model, excluded, unmatched = "saved-codex-session", "unknown", False, 0
    for line, record in enumerate(records, 1):
        kind, payload = record.get("type"), record.get("payload", {})
        if not isinstance(payload, dict):
            continue
        if kind == "session_meta":
            session_id = text(payload.get("id") or session_id)
            continue
        if kind == "turn_context":
            model = text(payload.get("model") or model)
            continue
        if kind != "response_item":
            continue
        item_type = payload.get("type")
        if item_type == "message":
            value = content_text(payload.get("content", []))
            if payload.get("role") == "user":
                excluded = analysis_request(value)
                if value and not excluded:
                    requests.append(value)
            elif payload.get("role") == "assistant" and value and not excluded:
                steps.append({"step": len(steps) + 1, "thought": value, "source": {"line": line}})
        elif item_type in {"function_call", "custom_tool_call"} and not excluded:
            name = text(payload.get("name"))
            # Exclude DX analysis tools even if no slash-command marker is present.
            if "dx_prepare_analysis" in name or "dx_submit_analysis_chunk" in name or "dx_start_analysis" in name:
                continue
            step = {"step": len(steps) + 1, "action": name + ": " + text(payload.get("arguments", payload.get("input"))),
                    "source": {"line": line, "call_id": text(payload.get("call_id"))}}
            steps.append(step)
            calls[payload.get("call_id")] = step
        elif item_type in {"function_call_output", "custom_tool_call_output"} and not excluded:
            if payload.get("call_id") in calls:
                calls[payload["call_id"]]["observation"] = text(payload.get("output"))
            else:
                unmatched += 1
        elif item_type not in {"reasoning", "message"}:
            ignored.add(str(item_type))
    result = normalized({"session_id": session_id, "model": model, "harness": "codex",
                         "task": "\n\n".join(requests), "steps": steps})
    result["adapter_notes"] = [
        "Best-effort saved-log adapter; event_msg duplicates, system/developer instructions and reasoning payloads are excluded.",
        "No hidden reasoning is reconstructed. Completeness refers to imported textual evidence, not the host's entire history.",
    ]
    if ignored:
        result["adapter_notes"].append("Unsupported response_item types omitted: " + ", ".join(sorted(ignored)))
    if unmatched:
        result["adapter_notes"].append(f"Unmatched tool outputs omitted: {unmatched}")
    return result


def load_input(value: str, source_format: str) -> dict:
    if source_format == "codex":
        records = [json.loads(line) for line in value.splitlines() if line.strip()]
        if not all(isinstance(r, dict) for r in records):
            raise ValueError("Each Codex JSONL record must be an object.")
        return codex(records)
    data = json.loads(value)
    if not isinstance(data, dict):
        raise ValueError("Input must be one trajectory JSON object.")
    if source_format == "normalized":
        return normalized(data)
    if source_format == "opencode":
        return opencode(data)
    raise ValueError("source_format must be normalized, codex, or opencode.")
