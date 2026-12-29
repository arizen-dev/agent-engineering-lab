import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from audit import compare
from lab import observe, purchase, trial


class AuditTests(unittest.TestCase):
    def test_missing_file_is_not_an_observed_empty_ledger(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            history = purchase(root, "two lost replies")
            intact = observe(root)
            for filename, key in (
                ("shop.sqlite", "requests"),
                ("shipping.sqlite", "shipments"),
            ):
                path = root / filename
                saved = path.rename(root / "away")
                observation = observe(root)
                self.assertIsNone(observation[key])
                self.assertFalse(path.exists())
                counts = compare({"trial": dict(observation, history=history)})
                # The audit measures purchases. Shipping is a separate effect.
                self.assertEqual(counts["missing"], int(key == "requests"))
                saved.rename(path)
                self.assertEqual(observe(root), intact)
                self.assertEqual(len(intact[key]), 1)
        self.assertEqual(compare({"refused": trial("changed")})["missing"], 0)

    def test_equal_totals_different_effects(self):
        clean = {case: trial(case) for case in ("direct", "journal")}
        other = {case: trial(case) for case in ("resend", "pending")}
        expected = {
            "total": 2,
            "accepted": 2,
            "duplicates": 0,
            "pending": 0,
            "unknown": 0,
            "missing": 0,
        }
        self.assertEqual(compare(clean), expected)
        self.assertEqual(compare(other), dict(expected, duplicates=1, pending=1))

        del clean["journal"]["requests"]
        self.assertEqual(compare(clean), dict(expected, accepted=1, missing=1))

    def test_only_literal_final_unknown_counts(self):
        rows = {case: trial(case) for case in ("stop", "two lost replies", "changed")}
        self.assertEqual(
            compare(rows),
            {
                "total": 3,
                "accepted": 2,
                "duplicates": 0,
                "pending": 0,
                "unknown": 1,
                "missing": 0,
            },
        )

    def test_missing_once_per_assignment_keeps_observed_evidence(self):
        rows = {
            "absent": None,
            "both": {},
            "stop": dict(trial("stop"), requests=None),
            "resend": dict(trial("resend"), history=[]),
        }
        self.assertEqual(
            compare(rows),
            {
                "total": 4,
                "accepted": 2,
                "duplicates": 1,
                "pending": 0,
                "unknown": 1,
                "missing": 4,
            },
        )


if __name__ == "__main__":
    unittest.main()
