"""Read one ordered trace. A receipt is trusted receiver evidence, never permission to act."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from .closure import closed_rows
from .wire import instant, project
from .wire import label as token

LIMIT = 8 * 1024 * 1024


def unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def reject_constant(_):
    raise ValueError("nonfinite JSON value")


def revision(value):
    return token(value) or (type(value) is int and value >= 0)


def parse_object(line, line_no):
    try:
        row = json.loads(
            line, object_pairs_hook=unique_object, parse_constant=reject_constant
        )
    except (ValueError, RecursionError):
        raise ValueError(
            f"line {line_no}: expected a single JSON object with unique keys"
        ) from None
    if type(row) is not dict:
        raise ValueError(f"line {line_no}: expected a JSON object")
    return row


def objects(lines):
    for line_no, line in enumerate(lines, 1):
        yield parse_object(line, line_no)


def reconcile(lines, operations, receipts, owners, holds, unknown, closed=None):
    """Count receiver writes by their own IDs, independently of acknowledgments."""
    exported = Counter()
    effects = {}
    effect_owners = {}
    matched_effects = set()
    for line_no, line in enumerate(lines, 1):
        try:
            row = parse_object(line, line_no)
        except ValueError:
            unknown.setdefault("malformed receiver history", None)
            continue
        exported[json.dumps(row, sort_keys=True)] += 1
        if row.keys() - {
            "tool",
            "idempotency_key",
            "revision",
            "effect_id",
            "receipt_id",
        }:
            unknown.setdefault("unexpected receiver fields", None)
        tool, key = row.get("tool"), row.get("idempotency_key")
        if not token(tool) or not token(key):
            unknown.setdefault("unmatched receiver history", None)
            continue
        operation = tool, key
        step, actual = operations.get(operation, (None, None))
        observed, effect, receipt = (
            row.get("revision"),
            row.get("effect_id"),
            row.get("receipt_id"),
        )
        # A valid ID can contradict a binding even outside the trace's coverage.
        if token(receipt) and owners.setdefault((tool, receipt), key) != key:
            holds.setdefault("receiver receipt reused across operation keys", step)
        if token(effect) and effect_owners.setdefault((tool, effect), key) != key:
            holds.setdefault("conflicting receiver effect binding", step)
        if step is None:
            unknown.setdefault("unmatched receiver history", None)
            continue
        if not revision(observed):
            unknown.setdefault("missing receiver revision", step)
        elif revision(actual) and observed != actual:
            holds.setdefault("receiver revision conflicts with attempt", step)
        if not token(receipt):
            unknown.setdefault("missing receiver receipt", step)
        elif receipts.setdefault(operation, receipt) != receipt:
            holds.setdefault("conflicting receipt for receiver operation", step)
        if not token(effect):
            unknown.setdefault("missing receiver effect ID", step)
            continue
        if (tool, effect) in matched_effects and effect_owners[tool, effect] == key:
            unknown.setdefault("repeated receiver effect ID", step)
        matched_effects.add((tool, effect))
        if effects.setdefault(operation, effect) != effect:
            holds.setdefault("multiple receiver effects for one operation", step)

    if closed is None:
        unknown.setdefault("receiver closure unavailable", None)
    elif exported != closed:
        unknown.setdefault("history differs from closed receiver", None)
    empty = not lines and closed is not None and not closed and not unknown
    for operation, (step, _) in operations.items():
        if operation not in effects:
            reason = "missing receiver history for operation"
            if empty:
                reason = "closed receiver has no recorded effect"
                if operation in receipts:
                    reason += " | unverified caller receipt"
                reason += " | no retry authorized"
            unknown.setdefault(reason, step)
    print(
        f"Receiver operations {len(effects)}/{len(operations)} | distinct effects {len(matched_effects)}"
    )
    print("History check requires a complete receiver export and a closed receiver.")
    return effects


def audit(
    lines, budget, protocol="native", evidence=(), history=None, closed=None, html=None
):
    operations = {}
    receipts = {}
    owners = {}
    from .replay import Findings, Replay

    replay = Replay() if html else None
    holds = Findings(replay, "HOLD")
    unknown = Findings(replay, "INCONCLUSIVE")
    previous = attempts = 0
    rows = objects(lines)
    if protocol != "native":
        rows = project(rows, protocol, objects(evidence), unknown)
    for line_no, row in enumerate(rows, 1):
        step = row.get("step")
        if type(step) is not int or step <= previous:
            raise ValueError(
                f"line {line_no}: steps must be increasing positive integers"
            )
        previous = step
        attempts += 1
        if replay:
            replay.observe(step, row)
        if attempts > budget:
            holds.setdefault("tool budget exceeded", step)

        # A known violation survives an unrelated gap in this or another step.
        try:
            at = instant(row.get("at"))
            revoked = row["grant_revoked_at"]
            if revoked is not None and at >= instant(revoked):
                holds.setdefault("call at or after grant revocation", step)
        except (ValueError, KeyError):
            unknown.setdefault("check call time and grant history", step)
        actual, expected = row.get("revision"), row.get("required_revision")
        if not revision(actual) or not revision(expected):
            unknown.setdefault("supply both revisions", step)
        elif actual != expected:
            holds.setdefault("stale or different revision", step)
        if row.get("status") not in ("timeout", "ok", "success", "replayed", "error"):
            unknown.setdefault("supply a recognized status", step)

        tool, key, receipt = (
            row.get("tool"),
            row.get("idempotency_key"),
            row.get("receipt_id"),
        )
        if not token(tool) or not token(key):
            unknown.setdefault("supply tool and operation key", step)
            continue
        _, first_revision = operations.setdefault((tool, key), (step, actual))
        if not revision(first_revision):
            operations[tool, key] = step, actual
        elif revision(actual) and first_revision != actual:
            holds.setdefault("operation reused across revisions", step)
        if history is not None and receipt is None:
            # The independent ledger can settle the operation after a lost reply.
            continue
        if not token(receipt):
            # A later success alone cannot establish what the lost attempt did.
            unknown.setdefault(
                "reconcile missing receiver receipt before retrying", step
            )
            continue
        if receipts.setdefault((tool, key), receipt) != receipt:
            holds.setdefault(
                "distinct receipts for one operation (possible duplicate effect)", step
            )
        if owners.setdefault((tool, receipt), key) != key:
            holds.setdefault("receipt reused across operation keys", step)
    if not attempts and not unknown:
        raise ValueError("empty trace")
    if history is not None:
        reconcile(
            history, operations, receipts.copy(), owners.copy(), holds, unknown, closed
        )
    status = 1 if holds else 2 if unknown else 0
    if replay:
        try:
            replay.write(html, status, budget, protocol, history is not None)
        except OSError:
            print("HTML write failed | choose a new writable file")
            if status == 0:
                status = 2
    print(
        f"Calls {attempts}/{budget} | receipted operations {len(receipts)} | distinct receipts {len(owners)}"
    )
    for issues, label in ((holds, "HOLD"), (unknown, "INCONCLUSIVE")):
        for reason, step in issues.items():
            where = f"step {step}" if step is not None else "history"
            print(f"{label} | {where} | {reason}")
    print(("PASS", "HOLD", "INCONCLUSIVE")[status])
    return status


def read_lines(path):
    if str(path) == "-":
        raw = sys.stdin.buffer.read(LIMIT + 1)
    else:
        with path.open("rb") as stream:
            raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("input exceeds 8 MiB")
    # Split bytes first. A Unicode line separator can be part of a JSON string.
    return [line.decode("utf-8") for line in raw.splitlines()]


def main():
    parser = argparse.ArgumentParser(
        prog="agent-lab", description="Audit a local tool-call trace offline."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    trajectory = sub.add_parser(
        "trajectory", help="compare two ordered conversations against a tool policy"
    )
    trajectory.add_argument("before", type=Path)
    trajectory.add_argument("after", type=Path)
    trajectory.add_argument("--policy", type=Path, required=True)
    trajectory.add_argument("--html", type=Path, help="new offline trajectory report")
    check = sub.add_parser(
        "audit", help="check a JSONL trace against a shared attempt budget"
    )
    check.add_argument("--html", type=Path, help="new offline failure replay file")
    check.add_argument("trace", type=Path, help="JSONL records, or - for stdin")
    check.add_argument(
        "--budget", type=int, required=True, help="maximum calls, including retries"
    )
    check.add_argument(
        "--format",
        choices=("native", "mcp", "openai", "agents", "langgraph"),
        default="native",
    )
    check.add_argument(
        "--evidence",
        type=Path,
        help="trusted JSONL by call_id and tool for protocol traces",
    )
    check.add_argument(
        "--history",
        type=Path,
        help="independent receiver JSONL, one row per committed effect",
    )
    check.add_argument(
        "--receiver", type=Path, help="trusted closed SQLite receiver for --history"
    )
    handoff = sub.add_parser(
        "handoff", help="check a replacement worker's receipt lookup"
    )
    handoff.add_argument("directory", type=Path)
    handoff.add_argument(
        "--calls", type=Path, help="alternate call export for the same closed run"
    )
    handoff.add_argument("--approval", type=Path, required=True)
    handoff.add_argument("--tariff", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "trajectory":
        from .trajectory import run

        return run(args, read_lines, parse_object)
    if args.command == "handoff":
        from .handoff import check_handoff

        return check_handoff(args.directory, args.approval, args.tariff, args.calls)
    if args.receiver and not args.history:
        parser.error("--receiver requires --history")
    if args.evidence and args.format == "native":
        parser.error("--evidence requires a protocol format")
    if sum(str(p) == "-" for p in (args.trace, args.evidence, args.history)) > 1:
        parser.error("only one input may use stdin")
    if args.budget < 0:
        parser.error("--budget must be nonnegative")
    try:
        lines = read_lines(args.trace)
        evidence = ()
        if args.evidence:
            try:
                evidence = read_lines(args.evidence)
            except (OSError, ValueError):
                print("INCONCLUSIVE | application evidence unavailable")
        history = closed = None
        if args.history:
            try:
                history = read_lines(args.history)
                closed = closed_rows(args.receiver)
            except (OSError, ValueError):
                print("INCONCLUSIVE | receiver history unavailable")
                history = []
        return audit(
            lines,
            args.budget,
            args.format,
            evidence,
            history,
            closed,
            args.html,
        )
    except (OSError, UnicodeError):
        print("INCONCLUSIVE | check trace access and UTF-8 encoding")
    except ValueError as exc:
        print("INCONCLUSIVE |", exc)
    return 2


if __name__ == "__main__":
    sys.exit(main())
