import unittest
from threading import Barrier
from unittest.mock import Mock, call

from investigation import run

SCOPE = ("checkout", 7, 3)
HIGH = (SCOPE, 5, 100)
LOW = (SCOPE, 4, 100)
BOTH = ("metrics", "deployment")


class InvestigationTests(unittest.TestCase):
    def test_conditional_requires_valid_high_metrics(self):
        for metrics, decision in (
            (LOW, "BELOW"),
            (None, "ABSTAIN"),
            ((SCOPE, True, 1), "ABSTAIN"),
            ((("checkout", 7, 2), 5, 100), "ABSTAIN"),
        ):
            read = Mock(return_value=metrics)
            self.assertEqual(
                run("conditional", SCOPE, read, 2), (decision, ("metrics",))
            )
            read.assert_called_once_with("metrics", SCOPE)

    def test_threshold_and_failed_deployment(self):
        for evidence, decision in (
            ((SCOPE, True), "CHECK_RELEASE"),
            ((SCOPE, False), "CHECK_SERVICE"),
            (OSError(), "ABSTAIN"),
            ((("other", 7, 3), True), "ABSTAIN"),
        ):
            read = Mock(side_effect=[HIGH, evidence])
            self.assertEqual(run("conditional", SCOPE, read, 3), (decision, BOTH))
            self.assertEqual(read.call_args_list, [call(tool, SCOPE) for tool in BOTH])

    def test_parallel_matches_conditional_on_high(self):
        def read(tool, scope):
            return {"metrics": HIGH, "deployment": (scope, True)}[tool]

        self.assertEqual(run("parallel", SCOPE, read, 2), ("CHECK_RELEASE", BOTH))

    def test_parallel_overlaps_and_charges_both_even_on_failure(self):
        for metrics, decision in ((LOW, "BELOW"), (HIGH, "ABSTAIN"), (None, "ABSTAIN")):
            barrier = Barrier(2, timeout=3)
            seen = []

            def read(tool, scope, seen=seen, barrier=barrier, metrics=metrics):
                seen.append((tool, scope))
                barrier.wait()
                if tool == "deployment" or metrics is None:
                    raise OSError
                return metrics

            self.assertEqual(run("parallel", SCOPE, read, 3), (decision, BOTH))
            self.assertCountEqual(seen, [(tool, SCOPE) for tool in BOTH])

    def test_small_budgets_and_failed_metrics(self):
        for route in ("parallel", "conditional"):
            read = Mock()
            self.assertEqual(run(route, SCOPE, read, 0), ("ABSTAIN", ()))
            read.assert_not_called()
            for metrics, decision in (
                (HIGH, "ABSTAIN"),
                (LOW, "BELOW"),
                (OSError(), "ABSTAIN"),
            ):
                read = Mock(side_effect=[metrics])
                self.assertEqual(run(route, SCOPE, read, 1), (decision, ("metrics",)))
                read.assert_called_once_with("metrics", SCOPE)

    def test_invalid_before_reads(self):
        read = Mock()
        for budget in (True, 1.0, -1):
            with self.assertRaises(ValueError):
                run("parallel", SCOPE, read, budget)
        with self.assertRaises(ValueError):
            run("other", SCOPE, read, 2)
        with self.assertRaises(ValueError):
            run("conditional", (" ", 7, 3), read, 0)
        read.assert_not_called()
