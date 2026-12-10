# Terminal-Bench 2.1 Full-Dataset Annotation Workspace

This workspace holds the freshly curated Terminal-Bench 2.1 trajectory corpus (preserving raw ATIF step counts, original ATIF step IDs, and unmodified `Thought`, `Action`, and `Observation` fields) together with `codebook_v2.md` (Codebook v2.1) and the append-only annotation helper `review.py`.

## Coverage

| Measure | Count |
|---|---:|
| Source trajectories (`data/curated/terminal_bench_2_1/trajectories.jsonl`) | 8,640 |
| Source tasks | 89 |
| Unknown outcomes excluded | 1,237 |
| Known-outcome trajectories with detected image/PDF payloads excluded | 387 |
| Previously removed setup/listing-only records excluded | 4 |
| Out-of-scope category records excluded (`games`: 41, `personal-assistant`: 83, `video-processing`: 48) | 172 |
| Out-of-scope game-adjacent tasks excluded (`make-doom-for-mips`: 85, `winning-avg-corewars`: 84) | 169 |
| **Retained trajectories** | **6,671** |
| **Retained tasks** | **84** |
| **Retained raw ATIF steps** | **155,998** |
| Pre-imported AI annotations (`TerminalBench21_task_annotated_v2.xlsx`) | 296 (1,900 decisions) |
| Pending trajectories awaiting AI review | 6,375 |

## Stratified Ordering

`trajectories.jsonl` is ordered in three blocks so that completing Half 1 (~53% of the dataset) already yields ≥50% of every one of the 8 thesis analysis domains across all 6 harnesses and all outcomes:

1. **Block 1A — 15 gold-set tasks** (`1,248` trajectories; includes the 296 pre-imported V2 AI annotations, ordered lightest-to-heaviest).
2. **Block 1B — 29 remaining Half-1 tasks** (`2,316` trajectories; lightest remaining tasks completing ≥50% of each of the 8 analysis domains, interleaved round-robin across domains).
3. **Block 2 — 40 Half-2 tasks** (`3,107` trajectories; remaining tasks ordered lightest-to-heaviest so the heaviest tasks — `fix-ocaml-gc`, `caffe-cifar-10`, `mteb-leaderboard`, `make-mips-interpreter`, `path-tracing-reverse` — appear at the end).

Within each task, trajectories are ordered deterministically by `trial_id`.

## Files and Traceability

- `trajectories.jsonl`: **Read-only** source corpus (one complete trajectory per line with metadata, original prompt, and unmodified steps keyed by original ATIF step index `s`). Never mutated during annotation.
- `annotations.jsonl`: **Append-only** annotation log (one compact JSON line per saved review or flag). Every record stores `trial_id`, `task`, `category`, `model`, `harness`, `resolved`, `step_count`, `reviewed`, `flag`, `decisions` (keyed by original step index `s`), and `saved_at` for 1-to-1 traceability back to `trajectories.jsonl`. Never shown to the annotating agent by `review.py`.
- `index.json`: Rebuildable byte-offset lookup index over `trajectories.jsonl`.
- `codebook_v2.md`: Active decision codebook (v2.1).
- `PROMPT.md`: Annotation instructions and JSON submission format.
- `review.py`: Stdlib-only read/validate/append/summary/merge helper (no model calls and no automatic stripping or truncation of trajectory text).
- `selection.json`: Source/output SHA-256 fingerprints, exclusion counts, media regexes, 8-domain mapping, block ordering, and full excluded-record log.

## Helper Commands

Run from inside `Final Output - full dataset`:

```powershell
python review.py status                                    # Progress counts
python review.py next                                      # Next unreviewed trajectory (blind view)
python review.py get <trial_id> --steps <first> <last>     # Inspect a step range
python review.py save --stdin --next                       # Validate, append to annotations.jsonl, fetch next
python review.py save --file candidate.json --next         # Same, reading from a file
python review.py flag <trial_id> "Short reason" --next     # Flag an unreadable trajectory
python review.py unflag <trial_id>                         # Remove a flag
python review.py summary                                   # Taxonomy & visibility breakdown
python review.py merge --output merged_trajectories.jsonl  # Join trajectories.jsonl + annotations.jsonl
python review.py reindex                                   # Rebuild index.json if needed
```
