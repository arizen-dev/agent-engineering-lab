"""Read one ordered trace. A receipt is trusted receiver evidence, never permission to act."""

import argparse
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

from .wire import label as token
from .wire import project

LIMIT = 8 * 1024 * 1024


def unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def reject_constant(_):
    raise ValueError("nonfinite JSON value")


def instant(value):
    """Compare offset-aware timestamps without silently rounding subsecond boundaries."""
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)",
        value,
        re.ASCII,
    ):
        raise ValueError("expected an ISO timestamp with seconds and UTC offset")
    try:
        return datetime.fromisoformat(value).astimezone(UTC)
    except (ValueError, OverflowError):
        raise ValueError("invalid timestamp") from None


def revision(value):
    return token(value) or (type(value) is int and value >= 0)


def objects(lines):
    for line_no, line in enumerate(lines, 1):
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
        yield row


def audit(lines, budget, protocol="native", evidence=()):
    receipts = {}
    owners = {}
    holds = {}
    unknown = {}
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
    status = 1 if holds else 2 if unknown else 0
    print(
        f"Calls {attempts}/{budget} | receipted operations {len(receipts)} | distinct receipts {len(owners)}"
    )
    for issues, label in ((holds, "HOLD"), (unknown, "INCONCLUSIVE")):
        for reason, step in issues.items():
            print(f"{label} | step {step} | {reason}")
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
    return raw.decode("utf-8").splitlines()


def main():
    parser = argparse.ArgumentParser(
        prog="agent-lab", description="Audit a local tool-call trace offline."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser(
        "audit", help="check a JSONL trace against a shared attempt budget"
    )
    check.add_argument("trace", type=Path, help="JSONL records, or - for stdin")
    check.add_argument(
        "--budget", type=int, required=True, help="maximum calls, including retries"
    )
    check.add_argument(
        "--format", choices=("native", "mcp", "openai"), default="native"
    )
    check.add_argument(
        "--evidence",
        type=Path,
        help="trusted JSONL by call_id and tool for protocol traces",
    )
    args = parser.parse_args()
    if args.evidence and args.format == "native":
        parser.error("--evidence requires a protocol format")
    if str(args.trace) == str(args.evidence) == "-":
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
        return audit(lines, args.budget, args.format, evidence)
    except (OSError, UnicodeError):
        print("INCONCLUSIVE | check trace access and UTF-8 encoding")
    except ValueError as exc:
        print("INCONCLUSIVE |", exc)
    return 2


if __name__ == "__main__":
    sys.exit(main())
