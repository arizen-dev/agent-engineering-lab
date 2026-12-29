"""Check one timed-out write and one replacement lookup. Never dispatch either."""

from datetime import timedelta

from .cli import instant, parse_object, read_lines, reconcile, revision, token
from .closure import closed_rows

WRITE, LOOKUP = "record-size", "lookup-receipt"


def amount(value):
    return type(value) is int and value >= 0


def check_handoff(directory, approval_path, tariff_path, calls_path=None):
    holds, gaps = {}, {}

    def lines(path, name):
        try:
            return read_lines(path)
        except (OSError, ValueError):
            gaps[f"unavailable {name}"] = None
            return []

    def document(path, name):
        try:
            return parse_object("\n".join(lines(path, name)), 1)
        except ValueError:
            gaps[f"invalid or missing {name}"] = None
            return {}

    approval = document(approval_path, "approval")
    tariff = document(tariff_path, "tariff")
    history = lines(directory / "history.jsonl", "receiver history")
    calls = []
    for step, line in enumerate(
        lines(calls_path or directory / "calls.jsonl", "calls"), 1
    ):
        try:
            calls.append(parse_object(line, step))
        except ValueError:
            gaps["invalid attempt"] = step
            calls.append({})

    if len(calls) < 2:
        gaps["need timeout and replacement lookup"] = None
    elif len(calls) > 2:
        holds["unexpected additional attempt"] = 3

    elapsed_ns = cost = priced = 0
    start = None
    for step, row in enumerate(calls, 1):
        if type(row.get("step")) is not int:
            gaps["missing step"] = step
        elif row["step"] != step:
            holds["attempt out of sequence"] = step
        tool = row.get("tool")
        duration, charged = row.get("elapsed_ns"), row.get("cost")
        if amount(duration):
            elapsed_ns += duration
        else:
            gaps["missing elapsed_ns"] = step
        if amount(charged):
            cost += charged
        else:
            gaps["missing cost"] = step
        if not token(tool):
            gaps["unknown tool"] = step
            continue
        if tool != (WRITE if step == 1 else LOOKUP):
            holds["expected write then reconciliation, no replay"] = step
        if tool not in (WRITE, LOOKUP):
            continue
        price = tariff.get(tool)
        if not amount(price):
            gaps["missing tariff rate"] = step
        else:
            priced += price
            if amount(charged) and charged != price:
                holds["charge differs from tariff"] = step
        print(
            f"step {step} {tool} | elapsed_ns={duration if amount(duration) else 'unknown'} "
            f"cost={charged if amount(charged) else 'unknown'}"
        )

        for field, valid in (("idempotency_key", token), ("revision", revision)):
            if not valid(row.get(field)) or not valid(approval.get(field)):
                gaps[f"missing {field} scope"] = step
            elif row[field] != approval[field]:
                holds[f"approval {field} mismatch"] = step
        grant = approval.get(tool)
        if not isinstance(grant, dict):
            gaps["missing scoped grant"] = step
            grant = {}
        if grant.get("approved") is False:
            holds["approval denied"] = step
        elif grant.get("approved") is not True:
            gaps["approval unknown"] = step
        if not token(row.get("worker")) or not token(grant.get("worker")):
            gaps["missing worker"] = step
        elif row["worker"] != grant["worker"]:
            holds["wrong worker"] = step
        try:
            at = instant(row.get("at"))
        except ValueError:
            gaps["missing grant timing"] = step
            continue
        if step == 1:
            start = at
        elif (
            start is not None
            and amount(calls[0].get("elapsed_ns"))
            and (at - start) // timedelta(microseconds=1) * 1000
            < calls[0]["elapsed_ns"]
        ):
            holds["lookup before timeout"] = step

        # Either boundary can exclude this call even if the other is unknown.
        try:
            revoked = grant["revoked_at"]
            if revoked is not None and at >= instant(revoked):
                holds["grant revoked"] = step
        except (ValueError, KeyError):
            gaps["missing grant timing"] = step
        try:
            if at < instant(grant["valid_from"]):
                holds["grant not yet active"] = step
        except (ValueError, KeyError):
            gaps["missing grant timing"] = step

    # Round up once, after summing. The limit is a whole number of microseconds.
    for field, value, source in (
        ("calls", len(calls), None),
        ("cost", cost, "cost"),
        ("elapsed_us", (elapsed_ns + 999) // 1000, "elapsed_ns"),
    ):
        limit = tariff.get("max_" + field)
        if not amount(limit):
            gaps[f"missing {field} budget"] = None
        elif value > limit or (field == "cost" and priced > limit):
            holds[f"{field} budget exceeded"] = None
        total = (
            value
            if source is None or all(amount(r.get(source)) for r in calls)
            else "unknown"
        )
        print(f"{field}={total}/{limit if amount(limit) else 'unknown'}")

    first = calls[0] if calls else {}
    second = calls[1] if len(calls) >= 2 else {}
    if first.get("status") != "timeout" or second.get("status") != "ok":
        gaps["expected timeout and successful lookup"] = None
    if token(first.get("worker")) and first["worker"] == second.get("worker"):
        holds["no replacement worker"] = 2
    if first.get("receipt_id") is not None or first.get("effect_id") is not None:
        holds["unexpected result on lost reply"] = 1

    key, rev = first.get("idempotency_key"), first.get("revision")
    for field, valid in (("idempotency_key", token), ("revision", revision)):
        if (
            valid(first.get(field))
            and valid(second.get(field))
            and first[field] != second[field]
        ):
            holds[f"lookup {field} mismatch"] = 2
    if token(key):
        op = WRITE, key
        receipts = {}
        effects = reconcile(
            history,
            {op: (1, rev)},
            receipts,
            {},
            holds,
            gaps,
            closed_rows(directory / "receiver.sqlite"),
        )
        for field, expected in (
            ("effect_id", effects.get(op)),
            ("receipt_id", receipts.get(op)),
        ):
            if not token(second.get(field)):
                gaps[f"missing lookup {field}"] = 2
            elif expected is not None and second[field] != expected:
                holds[f"lookup {field} mismatch"] = 2
    else:
        gaps["missing original operation"] = 1
    for issues, label in ((holds, "HOLD"), (gaps, "INCONCLUSIVE")):
        for reason, step in issues.items():
            where = f"step {step}" if step else "handoff"
            print(f"{label} | {where} | {reason}")
    code = 1 if holds else 2 if gaps else 0
    print(("CONFIRMED", "HOLD", "INCONCLUSIVE")[code])
    return code
