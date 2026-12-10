# Decision Codebook v1

## Decision

A **decision** is an observable choice between plausible approaches that affects
how a task is investigated or solved, how the solution is structured or
implemented, or how its correctness, performance, or completion is assessed.

The choice must be supported by the recorded text, actions, or code. Alternatives
need not be explicitly discussed, and the agent does not need to explain why it
made the choice. Do not invent alternatives, reasoning, or intentions that the
trajectory does not support.


## Decision visibility

- **Explicit:** The agent clearly states the particular choice in its own
  explanation (for example, "I will use dynamic programming.").
- **Contextual:** The choice is supported by the agent's code or actions or from bash commands, but is
  not clearly stated in its explanation.

Visibility describes how the choice is expressed, not whether its reason is
explained. Use only these two values for supported decisions.


## Annotation fields

Write annotations into columns J–L of the spreadsheet:

- **Decision details (col J):** A short one-line description of what the agent
  decided to do, naming the relevant function, method, command, or package used
  when applicable.
- **Taxonomy category (col K):** The best-fitting category, D1–D8.
- **Visibility (col L):** `Explicit` or `Contextual`.

If several distinct decisions occur in one spreadsheet row, place each decision
on a separate line within the existing cells. Keep the decision details,
category, and visibility lines aligned so that each line refers to the same
decision.


## Taxonomy

The examples below are illustrative. Assign the category that best describes the
supported choice; a trajectory does not need to contain every category.

### D1 — Diagnostic or analytical strategy

**Definition:** Choosing how to investigate the problem, identify its cause, or
collect information needed to select an approach.

**Example:** Run a focused profiling experiment to identify which stage causes
the slowdown before deciding what to optimize.

### D2 — Algorithm or optimization strategy

**Definition:** Choosing an algorithm, computational, mathematical, or optimization method used
to solve the problem.

**Example:** Use dynamic programming rather than exhaustive enumeration to
partition requests into batches.

### D3 — Representation or architecture choice

**Definition:** Choosing how data, state, components, or interfaces are structured
and related.

**Example:** Separate parsing, validation, and execution into distinct components
rather than placing all logic in one function.

### D4 — Parameter or configuration choice

**Definition:** Selecting a hyper parameter, value, threshold, range, or operational setting.

**Example:** Compare several batch sizes and select one that fits the memory
limit while maintaining throughput.

### D5 — Implementation choice

**Definition:** Choosing how to implement an established approach, including
libraries, tools, caching, precomputation, or memory management.

**Example:** Precompute prefix sums so a dynamic-programming solver can calculate
candidate-batch totals without repeatedly scanning the same requests.

### D6 — Recovery or strategy revision

**Definition:** Revising, restoring, or changing an earlier plan or approach
after realizing it does not work (due to an error, failed check, or obstacle).

**Example:** Revert a broken change and switch from a regex parser to a
recursive-descent parser after tests fail.

### D7 — Verification choice

**Definition:** Choosing how to check whether a candidate solution is correct,
complete, compatible, or sufficiently performant.

**Example:** Compare the outputs of the original and optimized SQL queries to
check that the optimization preserves the results.

### D8 — Termination or submission choice

**Definition:** Deciding that the available result is sufficient to stop further
work, submit the solution, or hand it back as complete.

**Example:** Stop the parameter search and submit after a candidate satisfies all
required constraints and the selected validation checks pass.


## Annotation rules

1. **Read the whole trajectory, then examine every step.** Use the task
   description and the information recorded in the Thought, Action, and
   Observation columns to identify supported choices throughout the process,
   not just the main solution.
2. **Keep trajectories independent.** Use evidence from the current trajectory
   only. Apply the same codebook without carrying over another trajectory's
   solution or annotations.
3. **Identify trajectories by Trial ID.** Each trajectory has a unique Trial ID.
4. **Only annotate steps with a relevant agent-made decision; otherwise leave
   them empty.** If the agent simply executes an approach directly specified in
   the task description, runs a routine command, or has no clear relevant
   decision in that step, leave the annotation cells empty. Do not force an
   annotation when a decision is unclear.
5. **Annotate the first instance; do not repeat consecutive follow-ups.** When an
   agent decides on an approach and follows up across consecutive steps (such as
   stating a choice and then implementing it, or repeating the same check or
   investigation back-to-back), annotate only the **first** step where that
   decision is made or executed. Do not annotate consecutive follow-up steps of
   the same decision again. However, if the agent returns to that category or
   decision later **after another distinct decision occurs in between** (for
   example, verifying again after revising the code, or diagnosing again after a
   new failure), annotate that later occurrence as a new decision.
6. **Allow multiple distinct decisions within a step.** One step may contain
   several distinct decisions, placed on aligned separate lines.
