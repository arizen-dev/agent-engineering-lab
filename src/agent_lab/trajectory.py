"""Audit captured turns against a fixed caller-supplied policy. Never dispatch tools."""

import json
from base64 import b64encode
from collections import Counter
from hashlib import sha256
from html import escape

from .delegation import Chain, natural, validate_chain
from .replay import STYLE, publish
from .wire import label

TYPES = {"string": str, "integer": int, "boolean": bool}
LIMITS = {"max_calls", "max_attempts", "max_cost"}


def validate(policy):
    if set(policy) - {"delegation"} != LIMITS | {"tools"} or not all(
        natural(policy[k]) for k in LIMITS
    ):
        raise ValueError
    tools = policy["tools"]
    if not isinstance(tools, dict) or not tools:
        raise ValueError
    for name, spec in tools.items():
        if (
            not label(name)
            or not isinstance(spec, dict)
            or set(spec) != {"cost", "schema"}
            or not natural(spec["cost"])
            or not isinstance(spec["schema"], dict)
            or not all(
                label(k) and isinstance(v, str) and v in TYPES
                for k, v in spec["schema"].items()
            )
        ):
            raise ValueError
    if "delegation" in policy:
        validate_chain(policy["delegation"], tools)


def audit(rows, policy, aliases):
    chain = Chain(policy["delegation"]) if "delegation" in policy else None
    attempts: Counter = Counter()
    bindings = {}
    requests: Counter = Counter()
    cost = total = 0
    turns = []
    for number, row in enumerate(rows, 1):
        if (
            set(row) != {"turn", "calls"}
            or type(row["turn"]) is not int
            or row["turn"] != number
            or not isinstance(row["calls"], list)
        ):
            raise ValueError
        calls = []
        findings = []
        for i, call in enumerate(row["calls"], 1):
            total += 1
            optional = {"control"} if chain else set()
            if type(call) is not dict or set(call) - optional != {
                "tool",
                "operation",
                "arguments",
                "outcome",
            }:
                raise ValueError
            tool, key, args, outcome = (
                call[k] for k in ("tool", "operation", "arguments", "outcome")
            )
            if (
                not label(tool)
                or not label(key)
                or outcome not in ("ok", "timeout", "error")
            ):
                raise ValueError
            alias = aliases.setdefault((tool, key), len(aliases) + 1)
            signature = json.dumps(args, sort_keys=True, allow_nan=False)
            issues = []
            if bindings.setdefault(alias, signature) != signature:
                issues.append("operation arguments changed")
            attempts[alias] += 1
            if attempts[alias] > policy["max_attempts"]:
                issues.append("retry storm")
            if total > policy["max_calls"]:
                issues.append("call cap exceeded")
            spec = policy["tools"].get(tool)
            if spec is None:
                issues.append("unapproved tool")
            else:
                schema = spec["schema"]
                if (
                    type(args) is not dict
                    or set(args) != set(schema)
                    or any(type(args[k]) is not TYPES[v] for k, v in schema.items())
                ):
                    issues.append("schema drift")
                cost += spec["cost"]
                requests[tool, signature] += 1
                if cost > policy["max_cost"] and spec["cost"]:
                    issues.append(
                        "cost loop"
                        if attempts[alias] > 1 or requests[tool, signature] > 1
                        else "cost cap exceeded"
                    )
            detail = ""
            if chain:
                detail = " · " + chain.observe(
                    call, spec["cost"] if spec else 0, issues
                )
            findings.extend(f"call {i} · {issue}" for issue in issues)
            unit = spec["cost"] if spec else "unknown"
            calls.append(
                f"op {alias} · attempt {attempts[alias]} · {outcome} · cost {unit}{detail}"
            )
        turns.append((calls, findings))
    return turns, total, cost, bool(chain and chain.incomplete)


def describe(turns, index):
    if index >= len(turns):
        return "unobserved"
    calls, issues = turns[index]
    return (", ".join(calls) or "no calls") + "".join(f" | {issue}" for issue in issues)


def compare(before, after, policy):
    validate(policy)
    aliases = {}
    left, n1, c1, gap1 = audit(before, policy, aliases)
    right, n2, c2, gap2 = audit(after, policy, aliases)
    if not left and not right:
        raise ValueError
    summary = (
        f"Calls {n1} → {n2} (limit {policy['max_calls']}) · "
        f"known cost {c1} → {c2} (limit {policy['max_cost']}) · "
        f"attempt limit {policy['max_attempts']} per operation"
    )
    if gap1 or gap2:
        summary += " · incomplete delegation evidence"
    entries = []
    for i in range(max(len(left), len(right))):
        change = (
            "unpaired"
            if i >= min(len(left), len(right))
            else "unchanged"
            if json.dumps(before[i], sort_keys=True)
            == json.dumps(after[i], sort_keys=True)
            else "changed"
        )
        entries.append(
            (f"Turn {i + 1} · {change}", describe(left, i), describe(right, i))
        )
    code = (
        1
        if any(issues for _, issues in right)
        else 2
        if gap1 or gap2 or not left or len(left) != len(right)
        else 0
    )
    return code, summary, entries


def render(verdict, summary, entries):
    digest = b64encode(sha256(STYLE.encode()).digest()).decode()
    cards = "".join(
        f"<details open><summary>{escape(title)}</summary><p>Before · {escape(a)}</p><p>After · {escape(b)}</p></details>"
        for title, a, b in entries
    )
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'">
<title>{verdict} · Trajectory comparison</title><style>{STYLE}</style>
<header><small>TOOL POLICY / CANDIDATE</small><h1 class="{verdict}">{verdict}</h1>
<p class="stats">{escape(summary)}</p></header>
<main>{cards}</main>
<footer>Numbers identify tool and operation pairs across both captures. Changed turns include argument edits.
Only known tools contribute to cost. Check permissions and committed effects separately.</footer></html>"""


def run(args, read_lines, parse_object):
    try:
        if sum(str(x) == "-" for x in (args.before, args.after, args.policy)) > 1:
            raise ValueError
        policy = parse_object("\n".join(read_lines(args.policy)), 1)

        def read(path):
            return [parse_object(line, n) for n, line in enumerate(read_lines(path), 1)]

        code, summary, entries = compare(read(args.before), read(args.after), policy)
    except (ValueError, OSError, RecursionError, OverflowError):
        print("INCONCLUSIVE | check policy, turn order and trace shape")
        return 2
    status = ("PASS", "HOLD", "INCONCLUSIVE")
    print(summary)
    for title, a, b in entries:
        print(title, "| before", a, "| after", b)
    if args.html:
        try:
            publish(args.html, render(status[code], summary, entries))
        except OSError:
            print("HTML write failed | choose a new writable file")
            code = code or 2
    print(status[code])
    return code
