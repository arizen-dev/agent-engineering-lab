import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from workload import compare


def alert(window, errors=5):
    return {
        "service": "tiles",
        "window": window,
        "revision": 3,
        "metrics_ms": 60,
        "deployment_ms": 45,
        "metrics": {"revision": 3, "errors": errors, "requests": 100},
        "deployment": {"revision": 3, "changed": True},
    }


def batch(limit=4, deadline=105):
    return {
        "max_reads": limit,
        "deadline_ms": deadline,
        "alerts": [alert(1, 4), alert(2)],
    }


class WorkloadTests(unittest.TestCase):
    def test_labels_guide(self):
        data = json.loads(Path(__file__).with_name("alerts.json").read_text())
        self.assertEqual(compare(data).splitlines()[-1], "CONDITIONAL")
        data["deadline_ms"] = 104
        self.assertEqual(compare(data).splitlines()[-1], "PARALLEL")
        data["max_reads"] = 3
        self.assertEqual(compare(data).splitlines()[-1], "HOLD")

    def test_deadlines_and_read_limits(self):
        for limit, deadline, winner in (
            (4, 105, "CONDITIONAL"),
            (4, 104, "PARALLEL"),
            (4, 60, "PARALLEL"),
            (3, 104, "HOLD"),
            (4, 59, "HOLD"),
            (3, 105, "CONDITIONAL"),
        ):
            with self.subTest(limit=limit, deadline=deadline):
                lines = compare(batch(limit, deadline)).splitlines()
                self.assertEqual(lines[-1], winner)
                self.assertIn(
                    "conditional total_reads=3 worst_projected_ms=105", lines[2]
                )
                self.assertIn("parallel total_reads=4 worst_projected_ms=60", lines[5])

    def test_three_alert_hand_count(self):
        # 1/21 below, 1/20 at threshold, 2/20 above. Conditional 1+2+2, parallel 2+2+2.
        alerts = [
            {
                "service": name,
                "window": 8,
                "revision": 1,
                "metrics_ms": 7,
                "deployment_ms": 11,
                "metrics": {"revision": 1, "errors": errors, "requests": requests},
                "deployment": None
                if changed is None
                else {"revision": 1, "changed": changed},
            }
            for name, errors, requests, changed in (
                ("catalog", 1, 21, None),
                ("search", 1, 20, False),
                ("media", 2, 20, True),
            )
        ]
        lines = compare(
            {"alerts": alerts, "max_reads": 6, "deadline_ms": 11}
        ).splitlines()
        for start in (0, 4):
            self.assertEqual(
                [line.split()[-3] for line in lines[start : start + 3]],
                ["BELOW", "CHECK_SERVICE", "CHECK_RELEASE"],
            )
        self.assertIn("total_reads=5 worst_projected_ms=18", lines[3])
        self.assertIn("total_reads=6 worst_projected_ms=11 eligible", lines[7])
        self.assertEqual(lines[-1], "PARALLEL")

    def test_new_mix_and_tie(self):
        # Both high. Sum 12+30 and 60+45, parallel max 30 and 60.
        data = batch()
        data["alerts"][0] = dict(
            alert(1),
            metrics_ms=12,
            deployment_ms=30,
            deployment={"revision": 3, "changed": False},
        )
        lines = compare(data).splitlines()
        self.assertIn("CHECK_SERVICE reads=2 projected_ms=42", lines[0])
        self.assertIn("CHECK_SERVICE reads=2 projected_ms=30", lines[3])
        self.assertEqual(lines[-1], "CONDITIONAL")
        # A long unnecessary read can disqualify parallel alone.
        data["alerts"][0].update(
            metrics={"revision": 3, "errors": 0, "requests": 1},
            deployment_ms=106,
            deployment=None,
        )
        lines = compare(data).splitlines()
        self.assertIn("BELOW reads=1 projected_ms=12", lines[0])
        self.assertIn("BELOW reads=2 projected_ms=106", lines[3])
        self.assertIn("deadline_ms=105", lines[5])
        self.assertEqual(lines[-1], "CONDITIONAL")

    def test_missing_stale_and_no_traffic(self):
        for change in (
            {"metrics": None},
            {"metrics": {"revision": 2, "errors": 0, "requests": 100}},
            {"metrics": {"revision": 3, "errors": 0, "requests": 0}},
            {"deployment": None},
            {"deployment": {"revision": 2, "changed": True}},
        ):
            data = batch()
            data["alerts"][1].update(change)
            lines = compare(data).splitlines()
            self.assertIn("ABSTAIN", lines[1])
            self.assertIn("ABSTAIN reads=2", lines[4])
            self.assertEqual(lines[-1], "HOLD")

    def test_malformed_even_when_unused(self):
        for change in (
            {"window": True},
            {"service": " "},
            {"metrics_ms": 0},
            {"revision": 3.0},
            {"deployment_ms": None},
            {"extra": 1},
            {"deployment": {"revision": 3, "changed": 1}},
            {"metrics": {"revision": 3, "errors": 1, "requests": 0}},
            {"metrics": {"revision": 3, "errors": False, "requests": 1}},
            {"window": 2, "revision": 4},
        ):
            data = batch()
            data["alerts"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                compare(data)

    def test_cli(self):
        raw = json.dumps(batch(1, 60))
        with TemporaryDirectory() as folder:
            path = Path(folder) / "alerts.json"
            for text in (
                raw,
                raw.replace('"changed": true', '"changed": false, "changed": true'),
                "{",
                json.dumps(dict(batch(), alerts=[])),
                json.dumps(batch(True)),
            ):
                path.write_text(text, encoding="utf-8")
                result = subprocess.run(
                    [
                        sys.executable,
                        "-ESB",
                        str(Path(__file__).with_name("workload.py")),
                        str(path),
                    ],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                if text == raw:
                    self.assertEqual(result.returncode, 0)
                    self.assertEqual(result.stdout.splitlines()[-1], "HOLD")
                    self.assertEqual(result.stdout.count("max_reads=1"), 2)
                    self.assertEqual(result.stdout.count("CHECK_RELEASE"), 2)
                else:
                    self.assertEqual(result.returncode, 2)
                    self.assertFalse(result.stdout)
                    self.assertIn("error:", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
