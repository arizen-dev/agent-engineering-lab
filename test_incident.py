import unittest

from incident import CASES, investigate


class IncidentComparison(unittest.TestCase):
    def test_matched_cases_at_each_budget(self):
        full = {
            "quiet": "BELOW",
            "changed": "CHECK_RELEASE",
            "steady": "CHECK_SERVICE",
            "stale": "ABSTAIN",
            "no_metrics": "ABSTAIN",
            "no_traffic": "ABSTAIN",
        }
        self.assertEqual(full.keys(), CASES.keys())
        for route in ("conditional", "parallel"):
            for budget in (0, 1, 2):
                count = 0
                for case, decision in full.items():
                    with self.subTest(case=case, route=route, budget=budget):
                        result, reads = investigate(case, route, budget)
                        if budget == 0 or (budget == 1 and case != "quiet"):
                            decision = "ABSTAIN"
                        self.assertEqual(result, decision)
                        expected = ["metrics"] if budget else []
                        if budget == 2 and (
                            route == "parallel"
                            or case in ("changed", "steady", "stale")
                        ):
                            expected.append("deployment")
                        self.assertEqual(reads, tuple(expected))
                        count += len(reads)
                self.assertEqual(
                    count, (0, 6, 9 if route == "conditional" else 12)[budget]
                )
