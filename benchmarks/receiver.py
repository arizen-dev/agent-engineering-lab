"""Record a local file measurement, lose the first reply and inspect the SQLite commits."""

import argparse
import hashlib
import json
import os
import sqlite3
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from agent_lab.closure import PROJECTION, seal


def measure(source):
    digest = hashlib.sha256()
    size = 0
    with source.open("rb") as stream:
        while block := stream.read(65536):
            digest.update(block)
            size += len(block)
    return digest.hexdigest(), size


def record(path, source, key, duplicate, lose_reply):
    revision, size = measure(source)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute(
            "SELECT receipt_id FROM measurements WHERE idempotency_key=? AND revision=?",
            (key, revision),
        ).fetchone()
        receipt = prior[0] if prior else uuid4().hex
        if not prior or duplicate:
            db.execute(
                "INSERT INTO measurements(tool,idempotency_key,revision,receipt_id,bytes) "
                "VALUES ('record-size',?,?,?,?)",
                (key, revision, receipt, size),
            )
    # Drop the reply only after SQLite has committed and closed.
    if lose_reply:
        raise TimeoutError("reply withheld after commit")
    return receipt


def initialize(source, directory):
    if not source.is_file():
        raise ValueError("expected a regular input file")
    key = hashlib.sha256(os.fsencode(source.resolve())).hexdigest()
    revision, size = measure(source)
    directory.mkdir(mode=0o700)
    path = directory / "receiver.sqlite"
    with closing(sqlite3.connect(path)) as db:
        db.execute("""CREATE TABLE measurements (
            effect_id INTEGER PRIMARY KEY, tool TEXT, idempotency_key TEXT,
            revision TEXT, receipt_id TEXT, bytes INTEGER)""")

    return path, key, revision, size


def export(directory, path, key, revision, size):
    # Export receiver facts without consulting either caller result.
    with (
        closing(sqlite3.connect(path)) as db,
        (directory / "history.jsonl").open("x", encoding="utf-8") as history,
    ):
        db.row_factory = sqlite3.Row
        for row in db.execute(PROJECTION):
            print(json.dumps(dict(row)), file=history)
        effects, receipts, matched = db.execute(
            "SELECT count(*), count(DISTINCT receipt_id), "
            "count(*) FILTER (WHERE idempotency_key=? AND revision=? AND bytes=?) "
            "FROM measurements",
            (key, revision, size),
        ).fetchone()
        print(
            f"SQL effects={effects} receipts={receipts} matching_input={matched} bytes={size}"
        )


def capture(
    source,
    directory,
    duplicate=False,
    revoked=False,
    *,
    close=False,
    lost_replies=1,
    max_attempts=2,
):
    if lost_replies < 1 or not 1 <= max_attempts <= 10:
        raise ValueError(
            "use at least one lost reply and a local cap of 1 to 10 attempts"
        )
    if (duplicate or revoked) and (lost_replies, max_attempts) != (1, 2):
        raise ValueError("run duplicate and withdrawal controls with the default retry")
    path, key, revision, size = initialize(source, directory)
    with (directory / "calls.jsonl").open("x", encoding="utf-8") as calls:
        for step in range(1, max_attempts + 1):
            at = datetime.now(UTC).isoformat()
            row = {
                "step": step,
                "tool": "record-size",
                "idempotency_key": key,
                "at": at,
                "grant_revoked_at": at if revoked and step == 2 else None,
                "revision": revision,
                "required_revision": revision,
            }
            try:
                row["receipt_id"] = record(
                    path, source, key, duplicate, step <= lost_replies
                )
                row["status"] = "ok"
            except TimeoutError:
                row.update(status="timeout", receipt_id=None)
            print(json.dumps(row), file=calls)
            if row["status"] == "ok":
                break

    if close:
        seal(path)
    export(directory, path, key, revision, size)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="stable nonsensitive local file")
    parser.add_argument("directory", type=Path, help="new directory, must not exist")
    parser.add_argument(
        "--duplicate", action="store_true", help="commit twice with the same receipt"
    )
    parser.add_argument(
        "--revoked", action="store_true", help="withdraw the grant at the retry"
    )
    parser.add_argument(
        "--lost-replies",
        type=int,
        default=1,
        help="first replies to withhold after commit",
    )
    parser.add_argument(
        "--max-attempts",
        type=int,
        default=2,
        help="stop after this many calls even without an acknowledgement (1-10)",
    )
    parser.add_argument("--close", action="store_true", help="end writes before export")
    args = parser.parse_args()
    try:
        capture(
            args.source,
            args.directory,
            args.duplicate,
            args.revoked,
            close=args.close,
            lost_replies=args.lost_replies,
            max_attempts=args.max_attempts,
        )
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.error(str(error))
