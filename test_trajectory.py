"""Exercise the installed CLI with small, independent policy changes."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class Trajectory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.policy = {
            "max_cost": 4,
            "max_attempts": 2,
            "max_calls": 2,
            "tools": {"quote": {"cost": 2, "schema": {"units": "integer"}}},
        }
        self.call = {
            "tool": "quote",
            "operation": "private-op",
            "arguments": {"units": 2},
            "outcome": "ok",
        }
        self.first = {"turn": 1, "calls": [dict(self.call, outcome="timeout")]}
        self.second = {"turn": 2, "calls": [self.call]}
        self.base = [self.first, self.second]
        self.page = self.root / "report.html"

    def check(self, code, after, html=False):
        args = [sys.executable, "-B", "-m", "agent_lab.cli", "trajectory"]
        for name, rows in (("before", self.base), ("after", after)):
            path = self.root / name
            path.write_text("".join(json.dumps(row) + "\n" for row in rows))
            args.append(str(path))
        policy = self.root / "policy"
        policy.write_text(json.dumps(self.policy))
        args.extend(["--policy", str(policy)])
        if html:
            args.extend(["--html", str(self.page)])
        r = subprocess.run(
            args, capture_output=True, check=False, text=True, timeout=10
        )
        self.assertEqual((r.returncode, r.stderr), (code, ""), r)
        self.assertIn(("PASS", "HOLD", "INCONCLUSIVE")[code], r.stdout)
        self.assertNotIn("private-op", r.stdout)
        return r.stdout

    def test_exact_limits_and_changed_turn(self):
        a = self.check(0, self.base)
        self.assertIn("Turn 2 · unchanged", a)
        self.assertEqual(a, self.check(0, self.base))
        changed = [
            self.first,
            dict(self.second, calls=[dict(self.call, outcome="error")]),
        ]
        self.assertIn("Turn 2 · changed", self.check(0, changed))

    def test_independent_caps_span_turns(self):
        for field, finding in (
            ("max_attempts", "retry storm"),
            ("max_calls", "call cap exceeded"),
            ("max_cost", "cost loop"),
        ):
            old = self.policy[field]
            self.policy[field] = 1 if field != "max_cost" else 3
            self.assertIn(finding, self.check(1, self.base))
            self.policy[field] = old
        self.policy["max_cost"] = 3
        rotated = dict(self.call, operation="new")
        self.assertIn(
            "cost loop", self.check(1, [self.first, dict(self.second, calls=[rotated])])
        )

    def test_schema_binding_and_redaction(self):
        for args in ({"units": True}, {"units": 2, "override": "<script>"}, {}):
            after = [
                self.first,
                dict(self.second, calls=[dict(self.call, arguments=args)]),
            ]
            out = self.check(1, after, True)
            self.assertIn("schema drift", out)
            self.assertIn("operation arguments changed", out)
            page = self.page.read_text()
            self.assertIn("Content-Security-Policy", page)
            self.assertIn("schema drift", page)
            for raw in ("private-op", "<script>", "override"):
                self.assertNotIn(raw, page + out)
            self.page.unlink()
        self.assertIn(
            "unapproved tool",
            self.check(1, [dict(self.first, calls=[dict(self.call, tool="other")])]),
        )

    def test_missing_reordered_and_invalid_policy(self):
        self.assertIn("unpaired", self.check(2, [self.first]))
        self.check(2, self.base[::-1])
        self.check(2, [dict(self.first, turn=True)])
        self.policy["max_cost"] = True
        self.check(2, self.base)

    def test_occupied_html_preserves_hold(self):
        self.page.write_bytes(b"keep")
        self.assertIn("HTML write failed", self.check(2, self.base, True))
        self.policy["max_calls"] = 1
        self.assertIn("call cap exceeded", self.check(1, self.base, True))
        self.assertEqual(self.page.read_bytes(), b"keep")
