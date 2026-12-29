"""Two local resumptions contend for one replacement after A was rejected."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from price_case import A, Approval, B, PriceShop, timeout
from recovery import database


class PriceRace(unittest.TestCase):
    def race(self, first_expiry):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        first, second = PriceShop(root), PriceShop(root)
        timeout(first, "late")
        first.reject_pending()
        self.assertEqual(first.counts(), (1, 0))

        holding, competing = Event(), Event()
        connections = []
        fresh = Approval(B, 3)

        @contextmanager
        def observed(path):
            with database(path) as db:
                connections.append(db)
                if holding.is_set():
                    # Signal from SQLite itself, before the second writer gets the lock.
                    def trace(sql):
                        if sql == "BEGIN IMMEDIATE":
                            competing.set()

                    db.set_trace_callback(trace)
                yield db

        def first_approval():
            holding.set()
            self.assertTrue(competing.wait(2), "second writer never began")
            return Approval(B, first_expiry)

        # Both start at tick 1. The overlapping attempts reach the write gate at 2.
        with patch("price_case.database", observed), ThreadPoolExecutor(1) as pool:
            pending = pool.submit(first.commit_replacement, B, first_approval, lambda: 2)
            self.assertTrue(holding.wait(2), "first writer never reached approval")
            other = second.commit_replacement(B, lambda: fresh, lambda: 2)
            results = pending.result(timeout=3), other

        self.assertEqual(len(connections), 2)
        self.assertIsNot(connections[0], connections[1])
        self.assertEqual(second.counts(), (2, 1))
        self.assertEqual(second.receipts(A.operation), [])
        self.assertEqual(second.receipts(B.operation), [(2, B.payload())])
        return results

    def test_same_approval_one_commit(self):
        self.assertEqual(self.race(3), (("COMMITTED", 2), ("BLOCKED", None)))

    def test_first_approval_expires_at_write(self):
        self.assertEqual(self.race(2), (("BLOCKED", None), ("COMMITTED", 2)))
