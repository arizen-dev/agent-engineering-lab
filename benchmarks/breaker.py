"""One real file, a restart-safe two-attempt cap and a local SQLite receiver."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

if __package__:
    from . import receiver
else:
    import receiver


def start(source, directory):
    path, key, revision, _ = receiver.initialize(source, directory)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE UNIQUE INDEX one_write ON measurements(idempotency_key)")
        db.execute(
            "CREATE TABLE budget (operation TEXT PRIMARY KEY, digest TEXT, used INTEGER)"
        )
        db.execute("INSERT INTO budget VALUES (?, ?, 0)", (key, revision))
    return {"operation": key, "revision": revision}


def connect(directory):
    # A missing store must not silently give the caller a fresh budget.
    uri = (directory / "receiver.sqlite").resolve().as_uri() + "?mode=rw"
    return sqlite3.connect(uri, uri=True)


def attempt(directory, source, request, granted, *, lose_reply=False):
    """The host supplies the file and current grant. The tool cannot select either."""
    if granted is not True:
        return "REFUSED", None
    with closing(connect(directory)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        key, digest, used = db.execute("SELECT * FROM budget").fetchone()
        if request != {"operation": key, "revision": digest}:
            return "REFUSED", None
        if used >= 2:
            return "LIMIT", None
        try:
            revision, size = receiver.measure(source)
        except OSError:
            return "UNKNOWN", None
        if revision != digest:
            return "CHANGED", None
        db.execute("UPDATE budget SET used=used+1 WHERE operation=?", (key,))
        db.execute(
            "INSERT INTO measurements(tool,idempotency_key,revision,receipt_id,bytes) "
            "VALUES ('record-size',?,?,?,?) ON CONFLICT(idempotency_key) DO NOTHING",
            (key, digest, uuid4().hex, size),
        )
        row = db.execute(
            "SELECT receipt_id FROM measurements JOIN budget "
            "ON operation=idempotency_key AND digest=revision "
            "WHERE operation=? AND digest=? AND used=? "
            "AND tool='record-size' AND bytes=?",
            (key, digest, used + 1, size),
        ).fetchone()
        if not row or not row[0]:
            raise ValueError("receiver record or budget does not match the attempt")
    # The counter and effect have both committed, even when the reply is lost.
    return ("TIMEOUT", None) if lose_reply else ("CONFIRMED", row[0])


def observe(directory):
    with closing(connect(directory)) as db:
        used = db.execute("SELECT used FROM budget").fetchone()[0]
        effects = db.execute("SELECT count(*) FROM measurements").fetchone()[0]
    return {"attempts": used, "writes": effects}


def drive(directory, source, request, authority, lose):
    """An always-retrying caller. Only an unobserved reply permits another try."""
    outcomes = []
    while True:
        status, _ = attempt(directory, source, request, authority(), lose_reply=lose)
        outcomes.append(status)
        if status != "TIMEOUT":
            return outcomes


def run(source, root):
    root.mkdir(mode=0o700)
    for case in ("recover", "endless", "withdrawn"):
        folder = root / case
        request = start(source, folder)
        first, _ = attempt(folder, source, request, True, lose_reply=True)
        rest = drive(
            folder,
            source,
            request,
            lambda case=case: case != "withdrawn",
            case == "endless",
        )
        print(json.dumps({"case": case, "outcomes": [first, *rest], **observe(folder)}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    run(args.source, args.directory)
