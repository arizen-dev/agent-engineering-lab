import json
import unittest

from lab import CASES, trial


class Comparison(unittest.TestCase):
    def test_orders_reopened_from_shop(self):
        expected = {
            "direct": ("CONFIRMED", ["accepted"]),
            "stop": ("UNKNOWN", ["accepted"]),
            "resend": ("RESENT", ["accepted", "accepted"]),
            "journal": ("CONFIRMED", ["accepted"]),
            "pending": ("BLOCKED", ["queued"]),
            "rejected": ("BLOCKED", ["failed", "accepted"]),
            "expired": ("BLOCKED", ["failed"]),
            "changed": ("REVIEW", []),
            "no shipping grant": ("REVIEW", ["accepted"]),
            "two lost replies": ("CONFIRMED", ["accepted"]),
        }
        self.assertEqual(list(CASES), list(expected))
        for case, (state, ledger) in expected.items():
            with self.subTest(case=case):
                row = trial(case)
                self.assertEqual(row["history"][-1], state)
                self.assertEqual([r[3] for r in row["requests"]], ledger)
                if case != "two lost replies":
                    self.assertEqual(row["shipments"], [])

    def test_separate_shipment_matches_the_order_after_both_timeouts(self):
        row = trial("two lost replies")
        self.assertEqual(row["history"], ["UNKNOWN", "CONFIRMED"] * 2)
        ((receipt, key, payload, _),) = row["requests"]
        self.assertEqual(row["shipments"], [(1, key, payload, receipt)])
        self.assertEqual(json.loads(payload)["quantity"], 2)

    def test_replacement_and_retry_have_different_outcomes(self):
        row = trial("rejected")
        self.assertEqual(
            row["history"], ["UNKNOWN", "REJECTED", "COMMITTED", "BLOCKED"]
        )
        self.assertEqual(
            [(r[1], json.loads(r[2])["cents"]) for r in row["requests"]],
            [("A", 4000), ("B", 4500)],
        )
