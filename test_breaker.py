"""Use the on-disk receiver and a separate connection for every observation."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from benchmarks import breaker


class BreakerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "run"
        self.file = Path(tmp.name) / "source.py"
        self.original = Path(__file__).read_bytes()
        self.file.write_bytes(self.original)
        self.request = breaker.start(self.file, self.root)

    def call(self, **kwargs):
        return breaker.attempt(self.root, self.file, self.request, True, **kwargs)

    def test_lost_reply_reopens_same_receipt_and_limit_survives(self):
        self.assertEqual(self.call(lose_reply=True), ("TIMEOUT", None))
        with closing(breaker.connect(self.root)) as db:
            (receipt,) = db.execute("SELECT receipt_id FROM measurements").fetchone()
        self.assertEqual(self.call(), ("CONFIRMED", receipt))
        self.assertEqual(self.call(), ("LIMIT", None))
        self.assertEqual(breaker.observe(self.root), {"attempts": 2, "writes": 1})

    def test_repeated_loss_stops_without_a_third_read(self):
        with patch.object(
            breaker.receiver, "measure", wraps=breaker.receiver.measure
        ) as measure:
            self.assertEqual(
                breaker.drive(self.root, self.file, self.request, lambda: True, True),
                ["TIMEOUT", "TIMEOUT", "LIMIT"],
            )
            self.assertEqual(measure.call_count, 2)
        self.assertEqual(breaker.observe(self.root)["writes"], 1)

    def test_refusal_precedes_read_and_receipt(self):
        self.call(lose_reply=True)
        with patch.object(breaker.receiver, "measure", side_effect=AssertionError):
            for request, grant in [
                (self.request, False),
                (self.request, 1),
                (dict(self.request, granted=True), True),
                (dict(self.request, revision="other"), True),
            ]:
                self.assertEqual(
                    breaker.attempt(self.root, self.file, request, grant),
                    ("REFUSED", None),
                )
        self.assertEqual(breaker.observe(self.root), {"attempts": 1, "writes": 1})

    def test_drift_missing_and_rollback(self):
        self.file.write_bytes(b"!" + self.original[1:])
        self.assertEqual(self.call(), ("CHANGED", None))
        self.file.unlink()
        self.assertEqual(self.call(), ("UNKNOWN", None))
        self.file.write_bytes(self.original)
        with closing(breaker.connect(self.root)) as db:
            db.execute(
                "CREATE TRIGGER reject BEFORE INSERT ON measurements BEGIN SELECT RAISE(ABORT,'offline'); END"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.call()
        self.assertEqual(breaker.observe(self.root), {"attempts": 0, "writes": 0})
        with closing(breaker.connect(self.root)) as db:
            db.execute("DROP TRIGGER reject")
        self.assertEqual(self.call()[0], "CONFIRMED")

    def test_skipped_debit_cannot_write_or_return_a_receipt(self):
        def skip_debit():
            with closing(breaker.connect(self.root)) as db:
                db.execute(
                    "CREATE TRIGGER skip_debit BEFORE UPDATE OF used ON budget "
                    "BEGIN SELECT RAISE(IGNORE); END"
                )
                with self.assertRaisesRegex(ValueError, "budget"):
                    self.call()
                db.execute("DROP TRIGGER skip_debit")

        skip_debit()
        self.assertEqual(breaker.observe(self.root), {"attempts": 0, "writes": 0})
        self.assertEqual(self.call(lose_reply=True), ("TIMEOUT", None))
        skip_debit()
        self.assertEqual(breaker.observe(self.root), {"attempts": 1, "writes": 1})
        self.assertEqual(self.call()[0], "CONFIRMED")
        self.assertEqual(self.call(), ("LIMIT", None))
        self.assertEqual(breaker.observe(self.root), {"attempts": 2, "writes": 1})
