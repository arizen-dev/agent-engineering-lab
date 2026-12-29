import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from recovery import ORDER, Shop, database, run
from shipping import dispatch


class ShippingTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "shipping.sqlite"

    def rows(self):
        with database(self.path) as db:
            return db.execute("SELECT * FROM shipments ORDER BY id").fetchall()

    def test_permission_at_entry(self):
        lookup = Shop.receipts
        for timing in ("before", "during", "never"):
            with self.subTest(timing=timing), TemporaryDirectory() as work:
                root = Path(work)
                receipt = Shop(root).submit(ORDER)
                issuer = {"grant": None if timing == "before" else ORDER}

                def read_receipt(shop, operation, timing=timing, issuer=issuer):
                    rows = lookup(shop, operation)
                    if timing == "during":
                        issuer["grant"] = None
                    return rows

                with patch.object(Shop, "receipts", read_receipt):
                    result = dispatch(root, ORDER, receipt, issuer["grant"])
                self.assertEqual(issuer["grant"] is None, timing != "never")
                if timing == "before":
                    self.assertEqual(result, ("REVIEW", None))
                    self.assertFalse((root / "shipping.sqlite").exists())
                else:
                    self.assertEqual(result, ("SHIPPED", 1))
                    with database(root / "shipping.sqlite") as db:
                        self.assertEqual(
                            db.execute(
                                "SELECT operation,payload,receipt FROM shipments"
                            ).fetchall(),
                            [(ORDER.operation, ORDER.payload(), receipt)],
                        )

    def test_exact_receipt_and_replay(self):
        shop = Shop(self.root)
        shop.submit(replace(ORDER, operation="another"))
        status, receipt = run(self.root, shop, ORDER, ORDER)
        self.assertEqual((status, receipt), ("CONFIRMED", 2))
        self.assertEqual(dispatch(self.root, ORDER, receipt, ORDER), ("SHIPPED", 1))
        self.assertEqual(dispatch(self.root, ORDER, receipt, ORDER), ("CONFIRMED", 1))
        self.assertEqual(self.rows(), [(1, ORDER.operation, ORDER.payload(), 2)])
        self.assertEqual(shop.counts(), (2, 2))

    def test_lost_ack_and_rechecked_authority(self):
        receipt = Shop(self.root).submit(ORDER)
        args = self.root, ORDER, receipt
        self.assertEqual(dispatch(*args, ORDER, "lost_ack"), ("UNKNOWN", None))
        expected = [(1, ORDER.operation, ORDER.payload(), receipt)]
        self.assertEqual(self.rows(), expected)
        for approval in (None, replace(ORDER, account="other")):
            self.assertEqual(dispatch(*args, approval), ("REVIEW", None))
        for _ in range(2):
            self.assertEqual(dispatch(*args, ORDER), ("CONFIRMED", 1))
        self.assertEqual(self.rows(), expected)

    def test_missing_and_unsettled(self):
        self.assertEqual(dispatch(self.root, ORDER, 1, ORDER), ("UNKNOWN", None))
        self.assertFalse((self.root / "shop.sqlite").exists())
        shop = Shop(self.root)
        with self.assertRaises(TimeoutError):
            shop.submit(ORDER, "late")
        self.assertEqual(dispatch(self.root, ORDER, 1, ORDER), ("UNKNOWN", None))
        shop.settle(ORDER.operation)
        self.assertEqual(dispatch(self.root, ORDER, None, ORDER), ("UNKNOWN", None))
        self.assertFalse(self.path.exists())

    def test_refusals_create_no_shipment_store(self):
        shop = Shop(self.root)
        receipt = shop.submit(ORDER)
        changed = replace(ORDER, quantity=3)
        for args in (
            (ORDER, receipt, None),
            (ORDER, receipt, changed),
            (changed, receipt, changed),
            (ORDER, 2, ORDER),
            (ORDER, True, ORDER),
            (ORDER, 1.0, ORDER),
        ):
            with self.subTest(args=args):
                self.assertEqual(dispatch(self.root, *args), ("REVIEW", None))
        shop.submit(ORDER)
        self.assertEqual(dispatch(self.root, ORDER, receipt, ORDER), ("REVIEW", None))
        self.assertFalse(self.path.exists())
        self.assertEqual(shop.counts(), (2, 2))

    def test_duplicate_matching_history_is_preserved(self):
        receipt = Shop(self.root).submit(ORDER)
        rows = [(i, ORDER.operation, ORDER.payload(), receipt) for i in (8, 9)]
        with database(self.path) as db:
            # Existing table without the current unique operation constraint.
            db.execute(
                "CREATE TABLE shipments(id INTEGER PRIMARY KEY, operation, payload, receipt)"
            )
            db.executemany("INSERT INTO shipments VALUES (?,?,?,?)", rows)
        self.assertEqual(dispatch(self.root, ORDER, receipt, ORDER), ("REVIEW", None))
        self.assertEqual(self.rows(), rows)

    def test_ignored_insert(self):
        self.check_insert("BEFORE", "SELECT RAISE(IGNORE)")

    def test_substituted_insert(self):
        self.check_insert("AFTER", "UPDATE shipments SET receipt=99 WHERE id=NEW.id")

    def check_insert(self, timing, action):
        shop = Shop(self.root)
        other = replace(ORDER, operation="other")
        self.assertEqual(
            dispatch(self.root, other, shop.submit(other), other), ("SHIPPED", 1)
        )
        args = self.root, ORDER, shop.submit(ORDER), ORDER
        before = self.rows()
        with database(self.path) as db:
            db.execute(f"""CREATE TRIGGER distort {timing} INSERT ON shipments
                           BEGIN {action}; END""")
        self.assertEqual(dispatch(*args), ("REVIEW", None))
        self.assertEqual(self.rows(), before)
        with database(self.path) as db:
            db.execute("DROP TRIGGER distort")
        self.assertEqual(dispatch(*args), ("SHIPPED", 2))
        self.assertEqual(dispatch(*args), ("CONFIRMED", 2))
        self.assertEqual(
            self.rows(), before + [(2, ORDER.operation, ORDER.payload(), 2)]
        )

    def test_conflicting_shipment_is_preserved(self):
        receipt = Shop(self.root).submit(ORDER)
        args = self.root, ORDER, receipt, ORDER
        self.assertEqual(dispatch(*args), ("SHIPPED", 1))
        for field, value in (("receipt", 9), ("payload", "different")):
            with database(self.path) as db:
                db.execute(
                    "UPDATE shipments SET receipt=?,payload=?",
                    (receipt, ORDER.payload()),
                )
                db.execute(f"UPDATE shipments SET {field}=?", (value,))
            before = self.rows()
            self.assertEqual(dispatch(*args), ("REVIEW", None))
            self.assertEqual(self.rows(), before)


if __name__ == "__main__":
    unittest.main()
