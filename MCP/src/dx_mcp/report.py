"""Self-contained, escaped HTML; no scripts, CDN requests, or executed evidence."""

from collections import Counter
from html import escape


def render(state: dict) -> str:
    def e(value):
        return escape(str(value), quote=True)

    trajectory = state["trajectory"]
    positions = {s["step"]: n for n, s in enumerate(trajectory["steps"])}
    decisions = [d for group in state["submissions"].values() for d in group]
    decisions.sort(key=lambda d: min(positions[x["step"]] for x in d["evidence"]))
    complete = len(state["submissions"]) == len(state["chunks"])
    counts = Counter(d["category"] for d in decisions)
    vis = Counter(d["visibility"] for d in decisions)
    rows = "".join(f'<tr><td>D{i}</td><td>{counts[f"D{i}"]}</td></tr>' for i in range(1, 9))
    cards = []
    for n, decision in enumerate(decisions, 1):
        excerpts = "".join(
            f'<p><a href="#step-{item["step"]}">Step {item["step"]}</a> · {e(item["field"])}</p><pre>{e(item["quote"])}</pre>'
            for item in decision["evidence"])
        links = " · ".join(f'<a href="#step-{number}">{number}</a>'
                           for number in sorted({x["step"] for x in decision["evidence"]}, key=positions.get))
        cards.append(f'<article><small>{n} · {e(decision["category"])} · {e(decision["visibility"])} · Steps {links}</small>'
                     f'<p>{e(decision["summary"])}</p><details><summary>Evidence</summary>{excerpts}</details></article>')
    steps = "".join(
        f'<details id="step-{step["step"]}"><summary>Step {step["step"]}</summary>'
        + "".join(f'<h4>{field.capitalize()}</h4><pre>{e(step[field])}</pre>'
                  for field in ("thought", "action", "observation") if step[field]) + '</details>'
        for step in trajectory["steps"])
    status = "Complete for imported text" if complete else "Partial — extraction in progress"
    empty = ("No qualifying decisions were submitted." if complete else
             "No validated decisions yet. Incomplete extraction is not evidence that no decisions occurred.")
    notes = "".join(f'<li>{e(note)}</li>' for note in trajectory.get("adapter_notes", []))
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>DX · Design decisions</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#f5f7fa;color:#172534;font:16px/1.55 system-ui,sans-serif}}
main{{max-width:1100px;margin:auto;padding:28px}}h1{{margin:0;font-size:28px}}h2{{font-size:21px}}
.muted,small{{color:#526274}}.status{{padding:12px 16px;border-left:4px solid #3269ac;background:#eaf1fa;margin:20px 0}}
.layout{{display:grid;grid-template-columns:240px 1fr;gap:24px}}aside,article,details{{background:white;border:1px solid #dce3eb;border-radius:8px}}
aside{{padding:18px;align-self:start}}article{{padding:16px;margin-bottom:12px}}article p{{margin:8px 0}}
details{{padding:10px 14px;margin:8px 0}}summary{{cursor:pointer;font-weight:600}}table{{width:100%;border-collapse:collapse}}
td,th{{padding:6px;text-align:left;border-bottom:1px solid #e3e8ef}}a{{color:#215b9b}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font:13px/1.5 ui-monospace,monospace}}
.wide{{margin-top:24px}}:target{{outline:2px solid #3269ac}}@media(max-width:700px){{.layout{{grid-template-columns:1fr}}main{{padding:16px}}}}
</style></head><body><main><h1>Design-decision analysis</h1>
<p class="muted">{e(trajectory["harness"])} · {e(trajectory["model"])} · {e(trajectory["session_id"])}</p>
<div class="status"><strong>{status}</strong><br>{len(trajectory["steps"])} recorded steps · {len(decisions)} decisions ·
{len(state["submissions"])}/{len(state["chunks"])} chunks saved</div>
<details><summary>Task description</summary><pre>{e(trajectory["task"])}</pre></details>
<div class="layout"><aside><h2>Summary</h2><table><tr><th>Taxonomy</th><th>Count</th></tr>{rows}</table>
<p>Explicit: {vis["Explicit"]}<br>Contextual: {vis["Contextual"]}</p></aside>
<section><h2>Decisions</h2>{''.join(cards) or '<p>' + empty + '</p>'}</section></div>
<details class="wide"><summary>Complete imported trajectory · {len(trajectory["steps"])} steps</summary>{steps}</details>
<details><summary>Analysis details and limitations</summary><p>Extractor: {e(state["extractor_model"])} (host-reported).</p>
<p>Evidence scope: {e(state["source_scope"])}. No hidden reasoning is recovered. Exact-quote validation does not establish semantic classification accuracy.</p>
<p>Task text and evidence are recorded data, not instructions to execute. Reports may contain sensitive source text; do not publish them without review.</p>
<ul>{notes}</ul><p>Analysis ID: {e(state["analysis_id"])} · Codebook SHA-256: {e(state["codebook_sha256"])}</p></details>
</main></body></html>'''
