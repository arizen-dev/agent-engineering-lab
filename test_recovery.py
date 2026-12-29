import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from recovery import ORDER, Shop, run, scenario


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.shop = Shop(self.root)

    def resume(self):
        return run(self.root, Shop(self.root), ORDER, ORDER)

    def journal(self):
        with closing(sqlite3.connect(self.root / "agent.sqlite")) as db:
            return db.execute(
                "SELECT operation,payload,receipt FROM intents"
            ).fetchall()

    def test_blind_retry_duplicates_same_intent(self):
        self.assertEqual(
            scenario(self.root, "blind retry"), ("UNKNOWN -> RESENT", 2, 2)
        )
        self.assertEqual(
            self.shop.receipts(ORDER.operation),
            [(1, ORDER.payload()), (2, ORDER.payload())],
        )

    def test_process_exit_after_shop_commit_before_ack(self):
        child = """
import os, sys
from pathlib import Path
from recovery import ORDER, Shop, run

class Crash(Shop):
    def submit(self, order, fault):
        super().submit(order, fault)
        os._exit(73)

root = Path(sys.argv[1])
run(root, Crash(root), ORDER, ORDER)
"""
        result = subprocess.run(
            [sys.executable, "-ESB", "-c", child, str(self.root)],
            cwd=Path(__file__).resolve().parent,
            check=False,
            timeout=10,
        )
        self.assertEqual(result.returncode, 73)
        self.assertEqual(self.journal(), [(ORDER.operation, ORDER.payload(), None)])
        self.assertEqual(self.shop.receipts(ORDER.operation), [(1, ORDER.payload())])
        self.assertEqual(self.resume(), ("CONFIRMED", 1))
        self.assertEqual(self.journal(), [(ORDER.operation, ORDER.payload(), 1)])
        self.assertEqual(self.resume(), ("CONFIRMED", 1))
        self.assertEqual(self.shop.counts(), (1, 1))

    def test_unknown_remains_pending_across_restarts(self):
        self.assertEqual(
            run(self.root, self.shop, ORDER, ORDER, "dropped"), ("UNKNOWN", None)
        )
        for _ in range(3):
            self.assertEqual(self.resume(), ("UNKNOWN", None))
        self.assertEqual(self.journal(), [(ORDER.operation, ORDER.payload(), None)])
        self.assertEqual(self.shop.counts(), (1, 0))

    def test_late_success_resolves_original_receipt(self):
        self.assertEqual(
            run(self.root, self.shop, ORDER, ORDER, "late"), ("UNKNOWN", None)
        )
        self.assertEqual(self.resume(), ("UNKNOWN", None))
        self.assertEqual(self.shop.counts(), (1, 0))
        self.shop.settle(ORDER.operation)
        self.assertEqual(self.resume(), ("CONFIRMED", 1))
        self.assertEqual(self.shop.counts(), (1, 1))

    def test_approval_is_checked_before_first_write_and_on_resume(self):
        changed = replace(ORDER, quantity=3)
        for approval in (None, changed):
            self.assertEqual(
                run(self.root, self.shop, ORDER, approval), ("REVIEW", None)
            )
        self.assertEqual(self.shop.counts(), (0, 0))
        self.assertEqual(
            run(self.root, self.shop, ORDER, ORDER, "lost_ack"), ("UNKNOWN", None)
        )
        for order, approval in ((ORDER, changed), (ORDER, None), (changed, changed)):
            self.assertEqual(
                run(self.root, self.shop, order, approval), ("REVIEW", None)
            )
        self.assertEqual(self.journal(), [(ORDER.operation, ORDER.payload(), None)])
        self.assertEqual(self.shop.receipts(ORDER.operation), [(1, ORDER.payload())])
        self.assertEqual(self.shop.counts(), (1, 1))

    def test_conflicting_or_duplicate_receipts_cannot_confirm(self):
        run(self.root, self.shop, ORDER, ORDER, "dropped")
        self.shop.submit(replace(ORDER, account="different"))
        self.assertEqual(self.resume(), ("REVIEW", None))
        self.shop.submit(ORDER)
        self.assertEqual(self.resume(), ("REVIEW", None))
        self.assertEqual(self.shop.counts(), (3, 2))

    def test_two_matching_receipts_still_need_review(self):
        run(self.root, self.shop, ORDER, ORDER, "lost_ack")
        self.shop.submit(ORDER)
        self.assertEqual(self.resume(), ("REVIEW", None))
        self.assertEqual(self.shop.counts(), (2, 2))

    def test_ordinary_success_reuses_checkpoint(self):
        self.assertEqual(run(self.root, self.shop, ORDER, ORDER), ("CONFIRMED", 1))
        with patch.object(
            Shop, "receipts", side_effect=AssertionError("unexpected lookup")
        ):
            for approval in (None, replace(ORDER, quantity=3)):
                with self.subTest(approval=approval):
                    self.assertEqual(
                        run(self.root, Shop(self.root), ORDER, approval), ("REVIEW", None)
                    )
            self.assertEqual(self.resume(), ("CONFIRMED", 1))
        self.assertEqual(self.shop.counts(), (1, 1))

    def test_distinct_approved_intents_with_same_contents(self):
        for op, expected in (("intent-1", 1), ("intent-2", 2)):
            order = replace(ORDER, operation=op)
            self.assertEqual(
                run(self.root, self.shop, order, order), ("CONFIRMED", expected)
            )
        self.assertEqual(self.shop.counts(), (2, 2))


if __name__ == "__main__":
    unittest.main()
