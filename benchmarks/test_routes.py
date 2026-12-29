"""Direct read and decision checks against local SQLite receiver captures."""

import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

if __package__:
    from . import receiver, routes
else:
    import receiver
    import routes

ROOT = Path(__file__).resolve().parents[1]


class RouteTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.revoked = self.root / "revoked"
        self.clean = self.root / "clean"
        with redirect_stdout(None):
            receiver.capture(
                ROOT / "recovery.py", self.revoked, revoked=True, close=True
            )
            receiver.capture(ROOT / "recovery.py", self.clean, close=True)

    def test_cli_caps_and_intact_inputs(self):
        def snapshot():
            return {p: p.read_bytes() for p in self.root.glob("*/*")}

        before = snapshot()
        output = subprocess.check_output(
            [
                sys.executable,
                "-ESB",
                ROOT / "benchmarks/routes.py",
                self.revoked,
                self.clean,
            ],
            timeout=10,
        )
        self.assertEqual(snapshot(), before)
        four, six = json.loads(output)
        self.assertEqual([four["cap"], six["cap"]], [4, 6])
        self.assertEqual(four["disagreements"], ["clean"])
        self.assertEqual(six["disagreements"], [])
        for row, route, reads, clean in (
            (four, "fixed", 4, "INCONCLUSIVE"),
            (four, "conditional", 4, "PASS"),
            (six, "fixed", 6, "PASS"),
            (six, "conditional", 4, "PASS"),
        ):
            result = row[route]
            self.assertEqual(result["decisions"], {"revoked": "HOLD", "clean": clean})
            self.assertEqual(result["reads"], reads)
            self.assertEqual(result["unresolved"], int(clean == "INCONCLUSIVE"))
            self.assertEqual(result["late_reads"], 0)

    def test_only_proven_hold_skips_history(self):
        with patch.object(routes, "read_lines", wraps=routes.read_lines) as read:
            routes.run(
                [("first", self.revoked), ("second", self.clean)], True, 4, 1000000
            )
        self.assertEqual(
            [call.args[0] for call in read.call_args_list],
            [
                self.revoked / "calls.jsonl",
                self.clean / "calls.jsonl",
                self.clean / "history.jsonl",
            ],
        )
        for directory in (self.clean, self.revoked):
            (directory / "history.jsonl").unlink()
        # Even a complete caller receipt cannot substitute for receiver history.
        calls = self.clean / "calls.jsonl"
        calls.write_text(calls.read_text().splitlines()[1] + "\n")
        self.assertEqual(routes.verdict(routes.read_lines(calls)), "PASS")
        for row in routes.compare(self.revoked, self.clean, 1000000):
            for route in ("fixed", "conditional"):
                self.assertEqual(
                    row[route]["decisions"],
                    {"revoked": "HOLD", "clean": "INCONCLUSIVE"},
                )

    def test_shared_deadline_and_late_history(self):
        original = routes.read_lines

        def clock():
            return now

        def delayed(path):
            nonlocal now
            lines = original(path)
            if path.name == "history.jsonl":
                now += 1001
            return lines

        for directory, expected in (
            (self.clean, "INCONCLUSIVE"),
            (self.revoked, "HOLD"),
        ):
            now = 0
            with patch.object(routes, "read_lines", delayed):
                result = routes.run(
                    [("first", directory), ("next", self.clean)],
                    False,
                    4,
                    1,
                    clock,
                )
            self.assertEqual(
                result["decisions"], {"first": expected, "next": "INCONCLUSIVE"}
            )
            self.assertEqual((result["reads"], result["late_reads"]), (2, 1))
