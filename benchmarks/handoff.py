"""One real file measurement and a replacement worker's read-only receipt lookup."""

import argparse
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter_ns
from uuid import uuid4

from receiver import export, initialize, record, seal


def lookup(path, key, revision):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute(
            "SELECT effect_id,receipt_id FROM measurements "
            "WHERE tool='record-size' AND idempotency_key=? AND revision=? LIMIT 2",
            (key, revision),
        ).fetchall()
    if len(rows) == 1:
        return str(rows[0][0]), rows[0][1]
    return None, None


def capture(source, directory):
    path, key, revision, size = initialize(source, directory)
    scope = {"idempotency_key": key, "revision": revision}
    workers = {"record-size": uuid4().hex, "lookup-receipt": uuid4().hex}
    # Declare the exercise policy before any dispatch, separately from the trace.
    approval = {**scope}
    for tool, worker in workers.items():
        approval[tool] = {
            "worker": worker,
            "approved": True,
            "valid_from": datetime.now(UTC).isoformat(),
            "revoked_at": None,
        }
    tariff = {
        "record-size": 3,
        "lookup-receipt": 1,
        "max_cost": 4,
        "max_calls": 2,
        "max_elapsed_us": 1000000,
    }
    for name, data in (("approval", approval), ("tariff", tariff)):
        (directory / f"{name}.json").write_text(
            json.dumps(data, indent=2) + "\n", encoding="utf-8"
        )

    with (directory / "calls.jsonl").open("x", encoding="utf-8") as calls:
        for step, (tool, worker) in enumerate(workers.items(), 1):
            at = datetime.now(UTC).isoformat()
            start = perf_counter_ns()
            if tool == "record-size":
                try:
                    record(path, source, key, duplicate=False, lose_reply=True)
                except TimeoutError:
                    status, effect, receipt = "timeout", None, None
                else:
                    raise RuntimeError("expected a lost reply")
            else:
                effect, receipt = lookup(path, key, revision)
                status = "ok" if effect else "unknown"
            elapsed = perf_counter_ns() - start
            row = {
                **scope,
                "step": step,
                "tool": tool,
                "worker": worker,
                "at": at,
                "status": status,
                "effect_id": effect,
                "receipt_id": receipt,
                "elapsed_ns": elapsed,
                "cost": tariff[tool],
            }
            print(json.dumps(row), file=calls, flush=True)
    seal(path)
    export(directory, path, key, revision, size)


def inject(directory):
    """Corrupt only the replacement's exported receipt. Retain the original for recovery."""
    original = (directory / "calls.jsonl").read_text().splitlines()
    lookup_row = json.loads(original[1])
    for name, receipt in (("conflict", "another-shipment"), ("missing", None)):
        with (directory / f"{name}.jsonl").open("x") as stream:
            print(original[0], file=stream)
            print(json.dumps({**lookup_row, "receipt_id": receipt}), file=stream)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--inject",
        action="store_true",
        help="also save conflicting and missing lookup exports",
    )
    args = parser.parse_args()
    try:
        capture(args.source, args.directory)
        if args.inject:
            inject(args.directory)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.error(str(error))
