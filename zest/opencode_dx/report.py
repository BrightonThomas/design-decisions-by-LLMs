"""Render a self-contained, read-only review of an OpenCode analysis."""

from __future__ import annotations

from collections import Counter, defaultdict
from html import escape
from string import Template
from typing import Any


CATEGORY_LABELS = {
    "D1": "Diagnosis",
    "D2": "Algorithm",
    "D3": "Structure",
    "D4": "Configuration",
    "D5": "Implementation",
    "D6": "Revision",
    "D7": "Verification",
    "D8": "Termination",
}
FIELD_LABELS = {
    "thought": "Assistant text",
    "action": "Recorded action",
    "observation": "Tool output",
}
PART_LABELS = {
    "reasoning": "Recorded reasoning",
    "thinking": "Recorded reasoning",
    "text": "Assistant message",
    "message": "Assistant message",
    "tool": "Tool call",
    "tool-call": "Tool call",
    "tool_call": "Tool call",
    "patch": "File edit",
    "file": "File operation",
    "edit": "File edit",
    "file-change": "File edit",
    "file_change": "File edit",
}


def _text(value: Any) -> str:
    return escape(str(value)) if value is not None else ""


def _count(number: int, singular: str, plural: str | None = None) -> str:
    return f"{number:,} {singular if number == 1 else (plural or singular + 's')}"


def _step_link(step: int) -> str:
    number = _text(step)
    return f'<a href="#step-{number}">Step {number}</a>'


def _decision_item(event: dict[str, Any]) -> str:
    event_id = _text(event["event_id"])
    code = event["primary_category"]
    evidence = event["evidence"]
    choice = event.get("selected_option", "").strip()
    summary = event["decision_summary"].strip()
    selection = (
        f'<p class="choice"><strong>Selected option:</strong> {_text(choice)}</p>'
        if choice and choice.casefold() != summary.casefold()
        else ""
    )
    excerpts = "".join(
        f'<div class="excerpt"><p>{_step_link(item["step"])}'
        f' <span>· {_text(FIELD_LABELS.get(item["field"], item["field"]))}</span></p>'
        f'<pre>{_text(item["excerpt"])}</pre></div>'
        for item in evidence
    )
    links = " ".join(_step_link(step) for step in event["source_steps"])
    return (
        f'<li class="decision" id="decision-{event_id}" tabindex="-1">'
        f'<div class="decision-meta"><span class="event-id">{event_id}</span>'
        f'<span class="tag">{_text(code)} {_text(CATEGORY_LABELS.get(code))}</span>'
        f'<span class="visibility">{_text(event["visibility"].capitalize())}</span></div>'
        f'<p class="decision-text">{_text(summary)}</p>'
        f'<div class="step-links" aria-label="Source steps">{links}</div>'
        f'<details class="evidence"><summary>Evidence ({len(evidence)})</summary>'
        f'{selection}{excerpts}</details></li>'
    )


def _step_item(step: dict[str, Any], events: list[str]) -> str:
    step_num = _text(step["step"])
    part = step.get("source", {}).get("part_type")
    label = PART_LABELS.get(part, "Recorded entry")
    backlinks = " ".join(f'<a href="#decision-{_text(event)}">{_text(event)}</a>' for event in events)
    related = f'<div class="step-links">Decisions: {backlinks}</div>' if backlinks else ""
    fields = "".join(
        f'<div class="excerpt"><p>{field_label}</p><pre>{_text(step[field])}</pre></div>'
        for field, field_label in FIELD_LABELS.items()
        if step.get(field)
    )
    return (
        f'<details class="step" id="step-{step_num}"><summary>Step {step_num}'
        f' <span>· {label}</span></summary>{related}{fields}</details>'
    )


def _diagnostics(failures: list[dict[str, Any]]) -> str:
    if not failures:
        return ""
    items = []
    for failure in failures:
        rejected = f', decision {_text(failure["decision_index"])}' if "decision_index" in failure else ""
        path = failure.get("raw_response_path")
        raw = f'<p>Raw response: <code>{_text(path)}</code></p>' if path else ""
        items.append(
            f'<li><strong>Chunk {_text(failure["chunk"])}{rejected}</strong>'
            f' · steps {_text(failure["first_step"])}–{_text(failure["last_step"])}'
            f'<p>{_text(failure["error"])}</p>{raw}</li>'
        )
    return (
        f'<details class="disclosure" id="diagnostics"><summary>Failed or rejected items ({len(items)})</summary>'
        f'<ul class="diagnostics">{"".join(items)}</ul></details>'
    )


def render_html(trajectory: dict[str, Any], result: dict[str, Any]) -> str:
    """Render saved extraction data; never infer or change a decision."""
    decisions = sorted(
        result["decisions"], key=lambda event: (event["source_steps"][0], event["source_steps"][-1])
    )
    steps = sorted(trajectory["steps"], key=lambda step: step["step"])
    complete = result["complete"]
    failures = result["failures"]
    counts = Counter(event["primary_category"] for event in decisions)
    category_counts = "".join(
        f'<div><dt>{code} {label}</dt><dd>{counts[code]}</dd></div>'
        for code, label in CATEGORY_LABELS.items() if counts[code]
    )
    categories = f'<dl class="category-counts" aria-label="Decision counts by category">{category_counts}</dl>' if category_counts else ""
    events_by_step: defaultdict[int, list[str]] = defaultdict(list)
    for event in decisions:
        for step in event["source_steps"]:
            events_by_step[step].append(event["event_id"])
    request = trajectory.get("task_description")
    request_section = (
        f'<details class="disclosure"><summary>Task request</summary><pre>{_text(request)}</pre></details>'
        if request else ""
    )
    if decisions:
        decision_list = f'<ol class="decision-list">{"".join(map(_decision_item, decisions))}</ol>'
    else:
        empty_message = (
            "No qualifying design decision was extracted." if complete
            else "No validated decisions are available. An incomplete extraction does not establish that no decisions were made."
        )
        decision_list = f'<p class="empty">{empty_message}</p>'
    notice = ""
    if not complete:
        detail_link = (
            f' <a href="#diagnostics">Review {_count(len(failures), "issue")}.</a>' if failures else ""
        )
        notice = (
            '<p class="notice">Some extraction work failed or was rejected. '
            f'This report may not show every decision.{detail_link}</p>'
        )
    return _PAGE.substitute(
        status="Complete" if complete else "Partial",
        status_class="complete" if complete else "partial",
        total=f'{_count(len(decisions), "validated decision")} · {_count(len(steps), "recorded step")}',
        notice=notice,
        request=request_section,
        categories=categories,
        decisions=decision_list,
        steps="".join(_step_item(step, events_by_step[step["step"]]) for step in steps),
        step_count=_count(len(steps), "recorded step"),
        diagnostics=_diagnostics(failures),
        session_id=_text(trajectory["trial_id"]),
        source_model=_text(trajectory.get("model") or "Not recorded"),
        extractor=_text(result["extractor_model"]),
        version=_text(result.get("version") or "Not recorded"),
    )


_PAGE = Template("""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Design decisions · OpenCode session review</title>
<style>
:root {
  color-scheme: light;
  --ink: #17243a; --muted: #4c5c71; --line: #d9e2ec;
  --surface: #fff; --soft: #f3f6fa; --accent: #215588;
}
* { box-sizing: border-box; }
body {
  margin: 0; color: var(--ink); background: var(--soft);
  font: 1rem/1.55 system-ui, "Segoe UI", sans-serif;
  overflow-wrap: anywhere;
}
main {
  max-width: 56rem; margin: 0 auto; min-height: 100vh;
  background: var(--surface); padding: 2.7rem clamp(1rem, 5vw, 3.4rem) 3rem;
}
h1, h2, p, dl, dd { margin: 0; }
h1 { font-size: clamp(1.9rem, 5vw, 2.7rem); line-height: 1.16; letter-spacing: -.035em; }
h2 { font-size: 1.25rem; letter-spacing: -.012em; }
a { color: var(--accent); text-underline-offset: .17em; }
a:focus-visible, summary:focus-visible, [tabindex="-1"]:focus-visible {
  outline: 2px solid var(--accent); outline-offset: 3px;
}
:target { scroll-margin-top: 1rem; }
.eyebrow { color: var(--accent); font-weight: 700; font-size: .84rem; margin-bottom: .45rem; }
.overview { display: flex; flex-wrap: wrap; gap: .4rem .85rem; align-items: center; margin-top: .7rem; }
.overview > p { color: var(--muted); }
.status, .tag {
  padding: .12rem .55rem; border-radius: .3rem; font-size: .82rem;
  line-height: 1.5; font-weight: 650;
}
.complete { background: #e6f3ed; color: #215841; }
.partial { background: #fff0d3; color: #744507; }
.jump { display: flex; flex-wrap: wrap; gap: .35rem 1.15rem; margin-top: 1.05rem; font-size: .9rem; }
.notice { margin-top: 1rem; background: #fff7e6; border-left: .2rem solid #c48123; padding: .7rem .9rem; }
.section { border-top: 1px solid var(--line); padding-top: 1.2rem; margin-top: 1.55rem; }
.hint { color: var(--muted); font-size: .87rem; margin: .15rem 0 .6rem; }
.category-counts { display: flex; flex-wrap: wrap; gap: .4rem; margin: .85rem 0 .35rem; }
.category-counts div {
  display: flex; gap: .5rem; align-items: baseline; padding: .24rem .55rem;
  border: 1px solid var(--line); border-radius: .35rem; font-size: .82rem;
}
.category-counts dt { color: var(--muted); }
.category-counts dd { font-weight: 700; font-variant-numeric: tabular-nums; }
.decision-list { margin: 0; padding: 0; list-style: none; }
.decision { padding: 1.1rem 0; border-bottom: 1px solid var(--line); }
.decision:last-child { border-bottom: 0; padding-bottom: 0; }
.decision-meta, .step-links { display: flex; gap: .42rem .65rem; align-items: baseline; flex-wrap: wrap; }
.event-id, .visibility, .step-links, .choice { font-size: .85rem; color: var(--muted); }
.event-id { font-variant-numeric: tabular-nums; }
.tag { color: #204f7c; background: #e8f0f9; }
.decision-text { font-weight: 620; margin: .35rem 0; max-width: 72ch; }
.step-links a {
  text-decoration: none; padding: .05rem .38rem; border-radius: .26rem;
  border: 1px solid var(--line);
}
.step-links a:hover { background: var(--soft); text-decoration: underline; }
summary { cursor: pointer; font-weight: 650; }
.evidence { margin-top: .4rem; }
.evidence summary { color: var(--accent); font-size: .86rem; }
.disclosure { margin-top: .75rem; }
.disclosure > summary, .step > summary { padding: .45rem 0; }
.step { border-bottom: 1px solid var(--line); padding: .05rem 0 .15rem; margin-left: 1rem; }
.step:last-child { border-bottom: 0; }
.step summary span, .excerpt p span { font-weight: 400; color: var(--muted); }
.step[open] { padding-bottom: .55rem; }
.choice, .excerpt { margin-top: .55rem; }
.excerpt p { font-size: .84rem; font-weight: 650; margin-bottom: .22rem; }
pre {
  margin: .2rem 0 0; background: var(--soft); border-radius: .35rem;
  padding: .65rem .75rem; max-height: 20rem; overflow: auto;
  font: .84rem/1.5 ui-monospace, Consolas, monospace;
  white-space: pre-wrap; overflow-wrap: anywhere;
}
.empty { margin-top: .6rem; color: var(--muted); }
.diagnostics { margin: .45rem 0 0; padding-left: 1.25rem; font-size: .87rem; }
.diagnostics li + li { margin-top: .5rem; }
.metadata { margin: .45rem 0 0; font-size: .86rem; }
.metadata div { display: grid; grid-template-columns: 7rem minmax(0, 1fr); gap: .4rem; padding: .16rem 0; }
.metadata dt { color: var(--muted); }
.footnote { font-size: .83rem; color: var(--muted); margin-top: 1rem; }
@media (max-width: 560px) { main { padding-top: 1.65rem; } .step { margin-left: .5rem; } }
@media print {
  body { background: white; } main { max-width: none; padding: 0; }
  .jump { display: none; } .decision { break-inside: avoid; }
}
</style>
</head>
<body>
<main>
  <header>
    <p class="eyebrow">OpenCode session review</p>
    <h1>Design decisions</h1>
    <div class="overview"><span class="status $status_class">$status</span><p>$total</p></div>
    <nav class="jump" aria-label="Report sections">
      <a href="#decisions">Decisions</a><a href="#recorded-steps">Recorded steps</a><a href="#analysis-details">Analysis details</a>
    </nav>
    $notice
    $request
  </header>
  <section class="section" id="decisions" tabindex="-1" aria-labelledby="decisions-heading">
    <h2 id="decisions-heading">Decisions</h2>
    <p class="hint">Listed by first recorded step.</p>
    $categories
    $decisions
  </section>
  <section class="section" id="recorded-steps" tabindex="-1" aria-labelledby="steps-heading">
    <h2 id="steps-heading">Recorded steps</h2>
    <details class="disclosure" id="trajectory"><summary>Browse $step_count</summary>$steps</details>
  </section>
  <section class="section" id="analysis-details" tabindex="-1" aria-labelledby="analysis-heading">
    <h2 id="analysis-heading">Analysis details</h2>
    $diagnostics
    <details class="disclosure"><summary>Session and extractor</summary>
      <dl class="metadata">
        <div><dt>Session</dt><dd><code>$session_id</code></dd></div>
        <div><dt>Source model</dt><dd>$source_model</dd></div>
        <div><dt>Extractor</dt><dd>$extractor</dd></div>
        <div><dt>Version</dt><dd>$version</dd></div>
      </dl>
    </details>
    <p class="footnote">Decisions are grounded in recorded evidence. This report does not assess whether they were correct.</p>
  </section>
</main>
<script>
function revealTarget() {
  const target = document.getElementById(location.hash.slice(1));
  if (!target) return;
  if (target.id === "recorded-steps") document.getElementById("trajectory").open = true;
  for (let item = target; item; item = item.parentElement) {
    if (item.tagName === "DETAILS") item.open = true;
  }
  const focus = target.tagName === "DETAILS" ? target.querySelector("summary") : target;
  focus.focus({preventScroll: true});
  target.scrollIntoView({block: "start"});
}
addEventListener("hashchange", revealTarget);
document.addEventListener("click", (event) => {
  const link = event.target.closest('a[href^="#"]');
  if (link && link.hash === location.hash && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
    event.preventDefault();
    revealTarget();
  }
});
if (location.hash) revealTarget();
</script>
</body>
</html>
""")
