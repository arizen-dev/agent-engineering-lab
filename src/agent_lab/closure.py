"""Closing boundary for a dedicated local receiver under trusted schema ownership."""

import json
import sqlite3
from collections import Counter
from contextlib import closing

PROJECTION = (
    "SELECT CAST(effect_id AS TEXT) AS effect_id,tool,idempotency_key,"
    "revision,receipt_id FROM measurements ORDER BY effect_id"
)
FENCES = {
    f"CREATE TRIGGER closed_{verb} BEFORE {verb} ON measurements "
    "BEGIN SELECT RAISE(ABORT,'receiver closed'); END"
    for verb in ("INSERT", "UPDATE", "DELETE")
}


def seal(path):
    """Receiver owner ends the run, serialized with any in-flight writer."""
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        for statement in FENCES:
            db.execute(statement)


def closed_rows(path):
    """Check fences and read effects in one read-only transaction."""
    if path is None:
        return None
    try:
        uri = path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=0)) as db:
            db.execute("BEGIN")
            triggers = db.execute(
                "SELECT sql FROM sqlite_schema WHERE type='trigger' AND tbl_name='measurements'"
            )
            if not FENCES.issubset(row[0] for row in triggers):
                return None
            db.row_factory = sqlite3.Row
            return Counter(
                json.dumps(dict(row), sort_keys=True) for row in db.execute(PROJECTION)
            )
    except (OSError, sqlite3.Error, TypeError):
        return None
