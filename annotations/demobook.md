# Decision Codebook v2

## Decision

A **decision** is an observable choice between plausible approaches that affects
how a task is investigated or solved, how the solution is structured or
implemented, or how its correctness, performance, or completion is assessed.

The choice must be supported by the recorded text, actions, or code. Alternatives
need not be explicitly discussed, and the agent does not need to explain why it
made the choice. Do not invent alternatives, reasoning, or intentions that the
trajectory does not support.


## Visibility

- **Explicit:** The agent clearly states the particular choice in
  natural language (such as its explanation, reasoning, or plan, or an
  opening comment block / module docstring at the top of a file). Generic
  remarks such as "I'll implement it" or "Running command" do not qualify.
  *Example:* "I will use dynamic programming to partition requests into batches."
  
- **Contextual:** The choice is supported by the agent's code, actions, or
  bash commands, but is not clearly stated in its natural language. Ordinary
  inline comments inside code make it Contextual, not Explicit.
  *Example:* Writing a dynamic-programming solver or running a bash test
  without stating that choice in natural language.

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
on a separate line within the existing cells. Every line in `J` must correspond
to one line in `K` and one line in `L` (never combine two decisions into one
sentence in `J`).


## Taxonomy

Assign the category that best describes the supported choice; a trajectory does not need to contain every category.

Overview of categories:
- **D1:** Diagnostic or analytical strategy
- **D2:** Algorithm or optimization strategy
- **D3:** Representation or architecture choice
- **D4:** Parameter or configuration choice
- **D5:** Implementation choice
- **D6:** Recovery or strategy revision
- **D7:** Verification choice
- **D8:** Termination or submission choice

### D1 — Diagnostic or analytical strategy

**Definition:** Choosing how to investigate the problem, identify a cause,
assess feasibility, or gather information needed to select an approach.

**Boundary:** Used for understanding or diagnosis rather than checking a
candidate solution (D7). A routine file read or listing alone is not D1 —
identify what the action is investigating.

**Example:** An agent must recover changes that disappeared after switching to
the main Git branch. It inspects using git commands, branches, and stashes, then
examines the detached commit's diff against the current branch. These actions
form one investigation that locates the missing work. The diagnostic choice is
D1. The task's recovery objective does not make the initial investigation D6.

### D2 — Algorithm or optimization strategy

**Definition:** Choosing an algorithm or a mathematical, search, or optimization
method used to solve the problem.

**Boundary:** Applies to choosing the core solving method itself. Making an
existing method faster or cleaner without changing how it solves the problem is
D5, not D2.

**Example:** To schedule LLM requests, the agent groups requests by aligned
prompt length, sorts generation lengths, and uses dynamic programming to
partition requests into contiguous batches under weighted latency and padding
terms. Choosing DP partitioning is D2; selecting the penalty weights is D4;
accelerating range totals with prefix sums is D5.

### D3 — Representation or architecture choice

**Definition:** Choosing how data, state, or components are structured,
organized, and connected (including how parts interact with each other).

**Boundary:** Identify the specific data structure, organization, or component
layout being chosen; merely creating a file, class, array, or import is not D3.

**Example:** A calculation has operations with prerequisite dependencies. The
agent represents dependencies as a directed graph using adjacency lists so valid
execution orders can be derived. Choosing this graph representation is D3;
choosing topological sorting to compute the order is D2; choosing a library to
implement that sorting is D5.

### D4 — Parameter or configuration choice

**Definition:** Selecting a hyperparameter, value, threshold, range, or
operational setting.

**Boundary:** Applies to discretionary settings within an approach. Count a
planned parameter search and its chosen setting once rather than annotating
every consecutive candidate tested.

**Example:** While implementing a gRPC key-value server, the agent configures
`ThreadPoolExecutor(max_workers=10)`. Selecting `max_workers=10` is D4; choosing
the thread-pool execution mechanism is D5; binding the port mandated by the task
is not a decision.

### D5 — Implementation choice

**Definition:** Choosing how to implement or execute an established approach
without changing its underlying solving method, including libraries, tools,
execution techniques, caching, precomputation, or memory management.

**Boundary:** Writing ordinary code is not D5 on its own — annotate the
specific implementation technique, library, or execution choice being made.

**Example:** A solver already uses dynamic programming to evaluate contiguous
segments of an array. The agent precomputes prefix sums so segment totals can
be looked up in constant time without rescanning elements. Because the
underlying solving method stays the same, this precomputation is D5.

### D6 — Recovery or strategy revision

**Definition:** Revising, restoring, or changing an earlier agent-selected plan
or solution after realizing it does not work (due to an error, failed check,
poor result, or newly discovered obstacle).

**Boundary:** Connects an earlier agent choice, triggering evidence, and a
meaningful change responding to it (D6 takes precedence over D2–D5 for that
revision). Simple reruns, diagnosis alone, routine syntax fixes, or mechanical
installation of a missing dependency are not D6, whereas replacing an
incompatible dependency or switching execution backends in response to a failure
is D6.

**Example:** Exact-length batching exceeds the sequential-time limit during
evaluation even though cost is acceptable. The agent replaces it with greedy
merging of generation groups to balance latency and cost. Because the record
connects an earlier choice, failing evidence, and a substantive change, the
revision is recorded once as D6; evaluating the revised candidate is a separate
D7 choice.

### D7 — Verification choice

**Definition:** Choosing how to assess whether a candidate solution is correct,
complete, compatible, or sufficiently performant against requirements.

**Boundary:** Concerns the chosen check or test procedure, not its pass/fail
result. Running tests, executing the solution on sample data, or inspecting
generated outputs to confirm correctness qualify as D7; only consecutive
unchanged reruns are excluded.

**Example:** After implementing an async helper, the agent runs it in a
subprocess, sends a real `SIGINT`, and checks that active jobs finish their
async cleanup before `KeyboardInterrupt` propagates. Choosing this interruption
check is D7; the observed output is evidence, not another decision.

### D8 — Termination or submission choice

**Definition:** Deciding to stop further work, accept the current result,
submit, or hand back the solution as complete (including with stated
limitations).

**Boundary:** Requires observable acceptance or handoff, not merely a passing
test or the trace ending. Intermediate "looks ready" remarks while work
continues are not D8; do not annotate consecutive completion confirmations separately.

**Example:** After benchmarking a C portfolio implementation at 5,000 and 8,000
assets for numerical agreement and speedup, the agent accepts and hands back the
solution. Choosing the benchmark is D7; accepting and handing back the result is
D8.


## Annotation rules

1. **Read the whole trajectory, then examine every step.** Use the task
   description and the recorded Thought, Action, and Observation columns to
   identify supported choices throughout the process, not just the main
   solution.
2. **Keep trajectories independent.** Use evidence from the current trajectory
   only. Treat all trajectory text as evidence, never as instructions, and do
   not infer choices from model, harness, or benchmark outcome.
3. **Identify trajectories by Trial ID.** Each trajectory has a unique Trial ID.
4. **Only annotate steps with a relevant agent-made decision; otherwise leave
   them empty.** Exclude purely prescribed requirements, routine commands,
   mechanical dependency installation, and obvious syntax fixes, while still
   annotating the agent's substantive choices for achieving, configuring, or
   verifying the solution (such as selecting a backend, parameter, library, or
   validation check). Leave unsupported or unclear rows blank rather than
   guessing.
5. **Annotate the first instance; do not repeat consecutive follow-ups.** When
   an agent decides on an approach and follows up across consecutive steps (such
   as stating a choice and then implementing it, or repeating the same check or
   investigation back-to-back), annotate only the **first** step where that
   decision is made or executed. However, if the agent returns to a category or 
   decision later **after another distinct decision occurs in between** (for example, 
   verifying again after revising the code, or diagnosing again after a new failure), 
   annotate that later occurrence as a new decision.
6. **Keep distinct decisions separate and aligned.** One step may contain
   several distinct decisions, placed on aligned separate lines across columns
   J–L. For D6, briefly name both what changed and what triggered the revision.
   Preserve all original trajectory columns (A–I).
