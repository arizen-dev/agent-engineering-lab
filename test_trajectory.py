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

    def test_jsonl_boundaries(self):
        examples = Path(__file__).parent / "examples"
        turns = [
            json.loads(row)
            for row in (examples / "before.jsonl").read_bytes().splitlines()
        ]
        turns[0]["calls"][0]["arguments"]["sku"] = "a\u2028b"
        baseline = self.root / "escaped.jsonl"
        baseline.write_bytes("\n".join(map(json.dumps, turns)).encode())
        literal = baseline.read_bytes().replace(b"\\u2028", "\u2028".encode())
        self.assertNotEqual(literal, baseline.read_bytes())
        cmd = [sys.executable, "-B", "-m", "agent_lab.cli", "trajectory"]
        cmd.extend([baseline, "-", "--policy", examples / "policy.json"])
        for data, code in (
            (literal, 0),
            (literal.replace(b"\n", b"\r\n") + b"\r\n", 0),
            (literal.replace(b"\n", "\u2028".encode()), 2),
            (literal + b"\n\n", 2),
        ):
            with self.subTest(length=len(data), expected=code):
                result = subprocess.run(
                    cmd, check=False, input=data, capture_output=True, timeout=10
                )
                self.assertEqual((result.returncode, result.stderr), (code, b""))
                if code == 0:
                    self.assertEqual(result.stdout.count(b"unchanged"), len(turns))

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

    def test_delegation_controls(self):
        from copy import deepcopy

        root = Path(__file__).parent / "examples"
        self.policy = json.loads((root / "delegation.json").read_text())
        self.base = list(
            map(json.loads, (root / "chain.jsonl").read_text().splitlines())
        )
        self.assertIn("child cost 4/4", self.check(0, self.base))
        for field, value, reason in (
            ("instruction_source", "retrieved_text", "prompt-injection tool hijack"),
            ("handoff_to", "desk", "handoff cycle"),
            ("handoff_to", "reviewer", "handoff cycle"),
            ("actor", "desk", "dispatch by non-owner"),
            ("completed", 0, "masked partial failure"),
            ("completed", 2, "excess completion"),
        ):
            with self.subTest(field=field, value=value):
                after = deepcopy(self.base)
                after[-1]["calls"][0]["control"][field] = value
                self.assertIn(reason, self.check(1, after))
        after = deepcopy(self.base)
        call = after[1]["calls"][0]
        call["control"]["completed"] = 1
        call["outcome"] = "error"
        self.assertNotIn("masked partial failure", self.check(0, after))
        call["control"]["completed"] = True
        self.check(2, after)
        del call["control"]
        self.check(2, after)
        after[-1]["calls"][0]["control"]["instruction_source"] = "tool_output"
        self.assertIn("prompt-injection tool hijack", self.check(1, after))

    def test_child_cap_and_offline_findings(self):
        root = Path(__file__).parent / "examples"
        self.policy = json.loads((root / "delegation.json").read_text())
        self.base = list(
            map(json.loads, (root / "chain.jsonl").read_text().splitlines())
        )
        after = list(map(json.loads, (root / "hijack.jsonl").read_text().splitlines()))
        out = self.check(1, after, True)
        page = self.page.read_text()
        for word in (
            "masked partial failure",
            "prompt-injection tool hijack",
            "handoff cycle",
            "subagent cost runaway",
            "tool outside operation plan",
            "items 2/3",
            "child cost 8/4",
        ):
            self.assertIn(word, out)
            self.assertIn(word, page)
        self.assertNotIn("reviewer", page)
        self.assertNotIn("publish", page)
        self.policy["delegation"]["max_child_cost"] = 3
        self.assertIn("subagent cost runaway", self.check(1, self.base))
        self.policy["delegation"]["max_child_cost"] = False
        self.check(2, self.base)
