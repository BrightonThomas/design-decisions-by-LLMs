# Trajectory Annotation

Work in `Final Output - full dataset`. Read `codebook_v2.md` once and follow all definitions, visibility criteria, and annotation rules strictly.

**Operational boundaries:** Annotation only, one agent at a time — do not solve tasks, browse, call another model, spawn subagents, or use keyword/regex heuristics.
- **Allowed:** Read `PROMPT.md` and `codebook_v2.md`; run `review.py` (`next`, `get`, `save`, `flag`, `summary` — `review.py` appends validated reviews to `annotations.jsonl` for you); write `candidate.json` only if needed for `save --file`.
- **Do not read or edit directly:** `annotations.jsonl`, `trajectories.jsonl`, `index.json`, `selection.json`.
- **Do not modify:** `codebook_v2.md`, `PROMPT.md`, `review.py`.

**Reading long trajectories:** Always read every `t` (thought) field in full; skim verbose `a` (action) and `o` (observation) fields (focusing on key commands/code and the start/end of long logs). If terminal output truncates or a step is unclear, fetch the missing range with `python review.py get <trial_id> --steps <first> <last>`.

## Workflow

Start or resume with:

```powershell
python review.py next
```

This prints one unmodified unreviewed trajectory (`trial_id`, `task`, `step_count`, `prompt`, `steps`, where each step uses original step index `s` and fields `t`, `a`, `o`).

After reviewing the full trajectory, submit one compact JSON object (use `"decisions": {}` if a reviewed trajectory has no supported decisions):

```json
{
  "trial_id": "ACTUAL_TRAJECTORY_ID",
  "decisions": {
    "ORIGINAL_STEP_NUMBER": [
      {"c": "D3", "v": "Contextual", "t": "Short one-line description."}
    ]
  },
  "reviewed": true
}
```

Pipe directly to `save --stdin --next` using a single-quoted PowerShell here-string (run `$OutputEncoding = [System.Text.UTF8Encoding]::new($false)` once per shell session):

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
@'
{"trial_id":"...","decisions":{},"reviewed":true}
'@ | python review.py save --stdin --next
```

If stdin piping is unavailable, write `candidate.json` and run `python review.py save --file candidate.json --next`.

`save` validates and appends to `annotations.jsonl`, returning the next trajectory in `"next"` (use it directly instead of calling `next` again). Identical retries are safe; never claim completion unless `save` returns `"saved": true` or `"already_saved": true`.

If a trajectory is genuinely unreadable, corrupted, or too ambiguous/confusing to annotate reliably without guessing, flag it (sparingly — do not skip normal complex trajectories) and move straight to the next one:

```powershell
python review.py flag <trial_id> "Short reason" --next
```

Follow the user's requested count (default: 20 trajectories). When done, run `python review.py summary` once and report completed count, total decisions, mean/median per trajectory, D1–D8 / visibility totals, flags, and pending count concisely.
