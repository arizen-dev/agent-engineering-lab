import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

from recovery import Shop, database
from stock import BUYERS, buy, demo, seed

A, B = BUYERS


class StockTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        seed(self.root)
        self.shop = Shop(self.root)

    def state(self):
        with database(self.shop.path) as db:
            units = db.execute(
                "SELECT units FROM stock WHERE item='notebook'"
            ).fetchone()[0]
            return units, db.execute(
                "SELECT operation,payload,state FROM requests"
            ).fetchall()

    def test_separate_reads_oversell(self):
        self.assertEqual(
            demo(self.root, False), ([1, 1], ["CONFIRMED", "CONFIRMED"], 2)
        )

    def test_competing_buyers(self):
        ready = Barrier(2)
        connections = []

        @contextmanager
        def together(path):
            with database(path) as db:
                connections.append(db)
                self.assertEqual(db.execute("SELECT units FROM stock").fetchone(), (1,))
                ready.wait(timeout=3)
                yield db

        with patch("stock.database", together), ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(buy, self.root, order, order) for order in BUYERS]
            results = [job.result(timeout=8) for job in jobs]
        self.assertIsNot(connections[0], connections[1])
        self.assertCountEqual(results, [("CONFIRMED", 1), ("SOLD_OUT", None)])
        winner = BUYERS[results.index(("CONFIRMED", 1))]
        self.assertEqual(
            self.state(), (0, [(winner.operation, winner.payload(), "accepted")])
        )
        self.assertEqual(self.shop.receipts(winner.operation), [(1, winner.payload())])

    def test_unknown_then_confirm_without_restock(self):
        self.assertEqual(buy(self.root, A, A, "lost_ack"), ("UNKNOWN", None))
        seed(self.root)
        before = self.state()
        self.assertEqual(before, (0, [(A.operation, A.payload(), "accepted")]))
        self.assertEqual(buy(self.root, B, B), ("SOLD_OUT", None))
        self.assertEqual(buy(self.root, A, A), ("CONFIRMED", 1))
        changed = replace(A, account=B.account)
        self.assertEqual(buy(self.root, changed, changed), ("REVIEW", None))
        self.assertEqual(buy(self.root, A, None), ("REVIEW", None))
        self.assertEqual(self.state(), before)

    def test_strict_quantity_and_approval(self):
        for quantity in (True, False, 1.0, "1", 0, -1, None):
            invalid = replace(A, quantity=quantity)
            self.assertEqual(buy(self.root, invalid, invalid), ("REVIEW", None))
        for approval in (None, B, replace(A, quantity=True), replace(A, quantity=1.0)):
            self.assertEqual(buy(self.root, A, approval), ("REVIEW", None))
        pair = replace(A, quantity=2)
        self.assertEqual(buy(self.root, pair, pair), ("SOLD_OUT", None))
        self.assertEqual(self.state(), (1, []))

    def test_rollback_after_decrement(self):
        with database(self.shop.path) as db:
            db.execute("""CREATE TRIGGER suppress BEFORE INSERT ON requests
                          BEGIN SELECT RAISE(IGNORE); END""")
        self.assertEqual(buy(self.root, A, A), ("REVIEW", None))
        self.assertEqual(self.state(), (1, []))
        with database(self.shop.path) as db:
            db.execute("DROP TRIGGER suppress")
        self.assertEqual(buy(self.root, B, B), ("CONFIRMED", 1))
        self.assertEqual(self.state(), (0, [(B.operation, B.payload(), "accepted")]))


if __name__ == "__main__":
    unittest.main()
