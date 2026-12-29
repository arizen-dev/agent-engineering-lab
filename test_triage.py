import unittest

from triage import decide, needs_deployment, valid_scope

SCOPE = ("catalog", 1, 2)
HIGH = (SCOPE, 1, 20)


class TriageTests(unittest.TestCase):
    def test_same_service_and_window_stale_revision(self):
        stale = (("catalog", 1, 1), True)
        self.assertEqual(stale[0][:2], SCOPE[:2])
        self.assertEqual(decide(SCOPE, HIGH, stale), "ABSTAIN")
        self.assertEqual(decide(SCOPE, HIGH, (SCOPE, True)), "CHECK_RELEASE")
        self.assertEqual(decide(SCOPE, HIGH, (SCOPE, False)), "CHECK_SERVICE")

    def test_exact_threshold_and_optional_deployment(self):
        for errors, requests in ((0, 1), (1, 21), (10**20, 20 * 10**20 + 1)):
            metrics = (SCOPE, errors, requests)
            self.assertIs(needs_deployment(SCOPE, metrics), False)
            for record in (None, (), (SCOPE, True), (SCOPE, 1)):
                self.assertEqual(decide(SCOPE, metrics, record), "BELOW")
        for metrics in (HIGH, (SCOPE, 1, 19), (SCOPE, 5, 5)):
            self.assertIs(needs_deployment(SCOPE, metrics), True)
            self.assertEqual(decide(SCOPE, metrics, None), "ABSTAIN")
            self.assertEqual(decide(SCOPE, metrics, (SCOPE, True)), "CHECK_RELEASE")

    def test_strict_scope_on_each_input(self):
        self.assertIs(valid_scope(SCOPE), True)
        for bad in (
            None,
            list(SCOPE),
            (),
            SCOPE[:2],
            SCOPE + (3,),
            ("  ", 1, 2),
            (1, 1, 2),
            ("catalog", True, 2),
            ("catalog", 1, 2.0),
            ("catalog", 0, 2),
            ("catalog", 1, -1),
        ):
            with self.subTest(scope=bad):
                self.assertIs(valid_scope(bad), False)
                self.assertIs(needs_deployment(bad, HIGH), False)
                self.assertEqual(decide(bad, (bad, 0, 1), None), "ABSTAIN")
                self.assertEqual(decide(SCOPE, (bad, 0, 1), None), "ABSTAIN")
                self.assertEqual(decide(SCOPE, HIGH, (bad, True)), "ABSTAIN")

    def test_other_valid_scopes_cannot_supply_evidence(self):
        for other in (("other", 1, 2), ("catalog", 2, 2), ("catalog", 1, 1)):
            metrics = (other, 1, 20)
            self.assertIs(needs_deployment(SCOPE, metrics), False)
            self.assertEqual(decide(SCOPE, metrics, (SCOPE, True)), "ABSTAIN")
            self.assertEqual(decide(SCOPE, HIGH, (other, False)), "ABSTAIN")

    def test_strict_metrics(self):
        for bad in (
            None,
            list(HIGH),
            (),
            HIGH[:2],
            HIGH + (1,),
            (SCOPE, True, 20),
            (SCOPE, 1, True),
            (SCOPE, 1.0, 20),
            (SCOPE, 1, 20.0),
            (SCOPE, -1, 1),
            (SCOPE, 2, 1),
            (SCOPE, 0, 0),
        ):
            with self.subTest(metrics=bad):
                self.assertIs(needs_deployment(SCOPE, bad), False)
                self.assertEqual(decide(SCOPE, bad, (SCOPE, True)), "ABSTAIN")

    def test_strict_deployment(self):
        for bad in (
            None,
            [SCOPE, True],
            (),
            (SCOPE,),
            (SCOPE, True, 1),
            (SCOPE, 0),
            (SCOPE, 1),
            (SCOPE, None),
            (SCOPE, "False"),
        ):
            with self.subTest(deployment=bad):
                self.assertEqual(decide(SCOPE, HIGH, bad), "ABSTAIN")


if __name__ == "__main__":
    unittest.main()
