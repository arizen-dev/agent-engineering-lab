"""Render only audit findings and local aliases. Never embed raw trace payloads."""

import os
import tempfile
from base64 import b64encode
from hashlib import sha256
from html import escape
from pathlib import Path

from .wire import label

STYLE = """
*{box-sizing:border-box}
body{margin:auto;max-width:49rem;padding:clamp(1rem,4vw,3rem);background:#f5f4ef;
color:#172938;font:1rem/1.55 system-ui;overflow-wrap:anywhere}
h1{font-size:clamp(1.7rem,6vw,3.3rem);line-height:1.1;margin:.35em 0}
header{border-top:5px solid #185d64;padding-top:1rem}
small{font-weight:bold;letter-spacing:.1em}
a{color:#145960;text-underline-offset:.2em}
summary,label{cursor:pointer;font-weight:650}
details{margin:.8rem 0;background:white;border-left:5px solid #577582;padding:1rem}
details:target{outline:3px solid #145960}
.HOLD{border-color:#a13425;color:#902c22}
.INCONCLUSIVE{border-color:#996100;color:#794800}
input:checked~main .clear{display:none}
input{width:1.2rem;height:1.2rem;vertical-align:middle}
footer{border-top:1px solid #97a5ae;margin-top:1.6rem;padding-top:1rem}
@media print{input,label,nav{display:none}input:checked~main .clear{display:block}}
"""


class Findings(dict):
    """Keep the CLI's first occurrence and retain repeated findings for drilldown."""

    def __init__(self, replay, severity):
        self.replay = replay
        self.severity = severity

    def setdefault(self, reason, step):
        if self.replay:
            self.replay.issues.setdefault(step, []).append((self.severity, reason))
        return super().setdefault(reason, step)


class Replay:
    def __init__(self):
        self.steps = {}
        self.issues = {}
        self.operations = {}

    def observe(self, step, row):
        tool, key = row.get("tool"), row.get("idempotency_key")
        op = "unknown"
        if label(tool) and label(key):
            op = self.operations.setdefault((tool, key), len(self.operations) + 1)
        outcome = row.get("status")
        if outcome not in ("timeout", "ok", "success", "replayed", "error"):
            outcome = "unknown"
        self.steps[step] = f"Operation {op} · {outcome}"

    def write(self, path, status, budget, protocol, history):
        verdict = ("PASS", "HOLD", "INCONCLUSIVE")[status]
        digest = b64encode(sha256(STYLE.encode()).digest()).decode()
        scope = "Receiver history requested" if history else "Trace only"
        steps = sorted((self.steps.keys() | self.issues.keys()) - {None})
        if None in self.issues:
            steps.append(None)
        cards = []
        first = None
        for index, step in enumerate(steps):
            title = f"Step {step}" if step is not None else "Receiver history"
            issues = self.issues.get(step, [])
            severity = (
                "HOLD"
                if any(s == "HOLD" for s, _ in issues)
                else "INCONCLUSIVE"
                if issues
                else "clear"
            )
            if first is None and severity == verdict:
                first = index
            reasons = "".join(
                f"<li>{s} · {escape(reason)}</li>" for s, reason in issues
            )
            info = self.steps.get(step, "No counted dispatch" if step else scope)
            detail = f"<ul>{reasons}</ul>" if reasons else "No finding at this step."
            cards.append(
                f'<details id="s{index}" class="{severity}" {"open" if issues else ""}>'
                f"<summary>{title} · {escape(info)}</summary>{detail}</details>"
            )
        jump = (
            f'<p><a href="#s{first}">Jump to first {verdict} finding</a></p>'
            if first is not None
            else ""
        )
        action = (
            "Check outcome quality separately.",
            "Pause and reconcile before retrying.",
            "Obtain missing evidence before deciding.",
        )[status]
        page = f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'">
<title>{verdict} · Tool call replay</title><style>{STYLE}</style>
<header><small>TOOL CALL REPLAY / {escape(protocol.upper())}</small>
<h1 class="{verdict}">{verdict}</h1>{len(self.steps)} calls · budget {budget} · {scope}
<p>{action}</p></header>
<nav>{jump}</nav>
<input type="checkbox" id="filter"><label for="filter"> Show findings only</label>
<main>{"".join(cards)}</main>
<footer>Open any step to inspect the audit. Matching operation numbers link retries within this report.
A tool result does not establish a committed effect. No action is executed or authorized here.</footer></html>"""
        # Link only after close succeeds. An existing name always wins.
        with tempfile.TemporaryDirectory(
            dir=Path(path).parent, prefix=".report-"
        ) as work:
            staged = os.path.join(work, "data")
            with open(
                staged, "xb", opener=lambda name, flags: os.open(name, flags, 0o600)
            ) as stream:
                stream.write(page.encode())
            os.link(staged, path)
