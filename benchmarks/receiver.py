"""Record a local file measurement, lose the first reply and inspect the SQLite commits."""

import argparse
import hashlib
import json
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4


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
        for row in db.execute(
            "SELECT CAST(effect_id AS TEXT) AS effect_id,tool,idempotency_key,"
            "revision,receipt_id FROM measurements ORDER BY effect_id"
        ):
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


def capture(source, directory, duplicate=False, revoked=False):
    path, key, revision, size = initialize(source, directory)
    with (directory / "calls.jsonl").open("x", encoding="utf-8") as calls:
        for step in (1, 2):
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
                row["receipt_id"] = record(path, source, key, duplicate, step == 1)
                row["status"] = "ok"
            except TimeoutError:
                row.update(status="timeout", receipt_id=None)
            print(json.dumps(row), file=calls)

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
    args = parser.parse_args()
    try:
        capture(args.source, args.directory, args.duplicate, args.revoked)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.error(str(error))
