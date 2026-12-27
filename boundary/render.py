"""Render static, script-free receipts from the same evidence as the CLI."""

import json
from html import escape as esc
from pathlib import Path

HERE = Path(__file__).parent
REPO = "https://github.com/AbhishekSubramanian/change-boundary-receipt"
CASES = {
    "bad": ("Skip page two", "The shortcut stops after the first page. A one-item test passes, "
            "but three products disappear from the listing."),
    "good": ("Bulk read", "The loader requests all six rows in one call. It keeps the display "
             "order and returns the same details for a product on page two."),
    "missing": ("Missing probe", "The bulk read looks good. Neither run checked item details, "
                "so the contract stays open and the gate blocks the change."),
    "unchanged": ("No gain", "Running the original loader on both sides preserves every "
                  "protected result. It also saves zero reads."),
    "error": ("Store offline", "A simulated outage interrupts the candidate’s listing query. "
              "A failed read cannot count as a saving. Independent probes still run."),
}


def code(data):
    return esc(json.dumps(data, ensure_ascii=True, sort_keys=True, indent=2))


def badge(status):
    return f'<strong class="badge {status}">{status}</strong>'


def value(side):
    if "value" not in side:
        return f'<em>{esc(side["reason"].replace("_", " "))}</em>'
    return f'<code>{esc(json.dumps(side["value"], sort_keys=True))}</code>'


def comparison(row):
    """Compact position-by-position diff for short scalar lists."""
    left, right = row["before"], row["after"]
    a, b = left.get("value"), right.get("value")
    if (isinstance(a, list) and isinstance(b, list) and 0 < max(len(a), len(b)) <= 12
            and all(isinstance(v, str) and 0 < len(v) <= 8 and v.isprintable() for v in a + b)):
        def chips(current, other):
            parts = []
            for i in range(max(len(current), len(other))):
                if i >= len(current):
                    parts.append('<span class="lost" aria-label="Absent">—</span>')
                else:
                    diff = i >= len(other) or current[i] != other[i]
                    parts.append(f'<span class="{"diff" if diff else ""}">{esc(current[i])}</span>')
            return '<div class="chips">' + "".join(parts) + "</div>"

        first, second = chips(a, b), chips(b, a)
    else:
        first, second = value(left), value(right)
    return (f'<div class="pair"><span>Base</span>{first}'
            f'<span>Candidate</span>{second}</div>')


def evidence(row):
    if row["kind"] == "improvement":
        rule = f'{row["direction"].capitalize()} by at least {row["min_delta"]}'
    else:
        rule = "Exact " + row["type"] + " match"
    note = esc(row["reason"].replace("_", " "))
    if "first_difference" in row:
        pointer = row["first_difference"]
        if row["type"] == "array" and pointer[1:].isdigit():
            note = f"First difference at position {int(pointer[1:]) + 1} (index {pointer[1:]})"
        else:
            note = "First difference at " + (esc(json.dumps(pointer)) if pointer else "the root")
    return f"""
    <article class="promise {row['status']}">
      <div class="meta">{badge(row['status'])}<h3>{esc(row['label'])}</h3>
      <small>{esc(row['probe'])}</small><div>{rule}</div></div>
      <div>{comparison(row)}
        <details><summary>Inspect both runs</summary><pre>{code(row)}</pre></details>
        <div class="reason">{note}</div>
      </div>
    </article>"""


def panel(case, report):
    rows = report["promises"]
    metric = rows[0]
    status = report["status"]
    passed = sum(row["status"] == "PASS" for row in rows)
    if case == "single":
        title = esc(report["name"])
        description = "All promises passed." if status == "PASS" else "The strict gate blocked this change."
    else:
        title, description = CASES[case]
    if report["conflicts"]:
        description += " Mismatched inputs include " + ", ".join(report["conflicts"]) + "."
    before = metric["before"].get("value", "—")
    after = metric["after"].get("value", "—")
    delta = f'{metric["direction"]} ≥ {metric["min_delta"]}'
    # Move the first failed or missing invariant up without relabeling the raw receipt.
    guards = sorted(rows[1:], key=lambda row: row["status"] == "PASS")
    ordered = guards[:1] + [metric] + guards[1:]
    key = "filter-" + case
    empty = '<p class="empty">All promises passed.</p>' if status == "PASS" else ""
    return f"""
    <section class="panel" id="panel-{case}" aria-label="{title}">
      <div class="ticket">
        <div>
          <div class="verdict">{badge(status)}<span>{passed} of {len(rows)} promises met</span>
          <span>Exit {report['exit_code']}</span></div>
          <h2>{title}</h2><p>{description}</p>
        </div>
        <div class="metric">
          <small>{esc(metric['label'])}</small>
          <div class="numbers">{before} <i>→</i> {after}</div>
          <div>Base to candidate · {delta}</div>
        </div>
      </div>
      <input type="checkbox" class="filter" id="{key}">
      <div class="toolbar"><h2>Evidence</h2><label for="{key}">Only unresolved</label></div>
      <div class="promises">{''.join(evidence(row) for row in ordered)}
        {empty}
      </div>
      <details class="raw"><summary>Provenance &amp; JSON receipt</summary>
        <p>Both runs per side, source and input digests, and supplied commit IDs. A null commit
        means the producer supplied no revision.</p><pre>{code(report)}</pre></details>
    </section>"""


def page(reports, tour=False):
    css = (HERE / "style.css").read_text(encoding="utf-8")
    intro = (HERE / "intro.html").read_text(encoding="utf-8") if tour else ""
    guide = (HERE / "guide.html").read_text(encoding="utf-8") if tour else ""
    radios, labels, rules = [], [], []
    if tour:
        for i, key in enumerate(reports):
            active = "checked" if i == 0 else ""
            radios.append(f'<input class="choice" type="radio" id="{key}" name="case" '
                          f'aria-controls="panel-{key}" {active}>')
            labels.append(f'<label for="{key}">{CASES[key][0]}</label>')
            button = f'~ .tabs label[for="{key}"]'
            rules.extend([f'#{key}:checked ~ #panel-{key} {{display:block}}',
                          f'#{key}:checked {button} {{background:var(--ink);color:white}}',
                          f'#{key}:focus-visible {button} {{outline:3px solid #316ed4}}'])
    else:
        intro = '<h1 class="standalone">Change Boundary Receipt</h1>'
    title = "Change Boundary Receipt" + (" · Day 06" if tour else "")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{title}</title>
<style>{css}
{chr(10).join(rules)}</style>
</head>
<body>
<header><div class="wrap"><span class="logo"><b aria-hidden="true"></b>Change Boundary Receipt</span>
<a href="{REPO}">Repository ↗︎</a></div></header>
<main class="wrap">{intro}
<div class="{'tour' if tour else 'single'}" role="group" aria-label="Compare scenarios">
{''.join(radios)}
<div class="tabs">{''.join(labels)}</div>
{''.join(panel(k, r) for k, r in reports.items())}
</div>
{guide}
</main>
<footer class="wrap">Strict policy · Two runs per side · Evidence covers only the named probes and inputs.</footer>
</body>
</html>
"""
