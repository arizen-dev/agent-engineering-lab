import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from price_case import OLD, A, Approval, B, PriceShop, lookup, timeout


class PriceCase(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.shop = PriceShop(Path(folder.name))
        self.fresh = Approval(B, 3)

    def commit(self, order=B, tick=2):
        return self.shop.commit_replacement(order, lambda: self.fresh, lambda: tick)

    def test_expired_write_authority_still_allows_exact_receipt(self):
        timeout(self.shop, "lost_ack")
        self.shop.reject_pending()
        self.assertEqual(lookup(self.shop), ("SETTLED", (1, A.payload())))
        self.assertEqual(self.commit(), ("BLOCKED", None))
        self.assertEqual(self.shop.counts(), (1, 1))

    def test_absence_is_not_failure_and_a_can_settle_late(self):
        timeout(self.shop, "late")
        self.assertEqual(lookup(self.shop), ("UNRESOLVED", None))
        self.assertEqual(self.commit(), ("BLOCKED", None))
        self.assertEqual(self.shop.counts(), (1, 0))
        self.shop.settle("A")
        self.assertEqual(lookup(self.shop), ("SETTLED", (1, A.payload())))
        self.assertEqual(self.shop.counts(), (1, 1))

    def test_blind_replacement_can_double_the_purchase(self):
        timeout(self.shop, "late")
        self.shop.submit(B)  # Deliberately bypass the guard.
        self.shop.settle("A")
        self.assertEqual(self.shop.counts(), (2, 2))
        self.assertEqual(self.shop.receipts("A"), [(1, A.payload())])
        self.assertEqual(self.shop.receipts("B"), [(2, B.payload())])

    def test_wrong_price_receipt_needs_review(self):
        self.shop.submit(replace(A, cents=4500))
        self.assertEqual(lookup(self.shop), ("REVIEW", None))

    def test_only_exact_fresh_b_after_final_failure_once(self):
        timeout(self.shop, "late")
        self.shop.reject_pending()
        self.shop.settle("A")
        for wrong in (A, replace(A, cents=4500), replace(B, cents=4000)):
            self.fresh = Approval(wrong, 3)
            self.assertEqual(self.commit(wrong), ("BLOCKED", None))
        for approval in (
            None,
            OLD,
            Approval(replace(B, cents=4000), 3),
            Approval(replace(B, account="other"), 3),
            Approval(B, 2),
        ):
            self.fresh = approval
            self.assertEqual(self.commit(), ("BLOCKED", None))
        self.assertEqual(self.shop.counts(), (1, 0))
        self.fresh = Approval(B, 3)
        self.assertEqual(self.commit(), ("COMMITTED", 2))
        self.assertEqual(self.commit(), ("BLOCKED", None))
        self.assertEqual(self.shop.receipts("B"), [(2, B.payload())])
        self.assertEqual(self.shop.counts(), (2, 1))
