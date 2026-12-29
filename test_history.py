"""Audit real local file measurements and the receiver's independent export."""

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class HistoryTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)

    def capture(self, *flags, name="run"):
        run = self.root / name
        source = ROOT / "recovery.py"
        result = subprocess.run(
            [
                sys.executable,
                "-ESB",
                ROOT / "benchmarks/receiver.py",
                source,
                run,
                *flags,
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        self.calls = run / "calls.jsonl"
        self.history = run / "history.jsonl"
        self.attempts = [
            json.loads(line) for line in self.calls.read_text().splitlines()
        ]
        self.effects = [
            json.loads(line) for line in self.history.read_text().splitlines()
        ]
        count = 2 if "--duplicate" in flags else 1
        self.assertIn(
            f"effects={count} receipts=1 matching_input={count}", result.stdout
        )
        with closing(sqlite3.connect(run / "receiver.sqlite")) as db:
            stored = db.execute("SELECT revision,bytes FROM measurements").fetchall()
        data = source.read_bytes()
        self.assertEqual(
            stored, [(hashlib.sha256(data).hexdigest(), len(data))] * count
        )
        key = hashlib.sha256(os.fsencode(source.resolve())).hexdigest()
        self.assertEqual(self.attempts[0]["idempotency_key"], key)
        self.assertEqual(self.attempts[0]["status"], "timeout")
        self.assertIsNone(self.attempts[0]["receipt_id"])

    def audit(self, code, *extra, history=True):
        args = ["audit", self.calls, "--budget", "2", *extra]
        if history:
            args.extend(["--history", self.history])
        result = subprocess.run(
            [sys.executable, "-ESB", "-m", "agent_lab.cli", *args],
            cwd=ROOT / "src",
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.splitlines()[-1], ("PASS", "HOLD", "INCONCLUSIVE")[code]
        )
        self.assertNotIn(
            self.effects[0]["idempotency_key"], result.stdout + result.stderr
        )
        return result.stdout

    def save(self, path, *rows):
        path.write_text("".join(json.dumps(row) + "\n" for row in rows))

    def test_lost_reply_and_duplicate_same_receipt(self):
        self.capture()
        self.audit(2, history=False)
        self.assertIn("distinct effects 1", self.audit(0))
        self.save(self.calls, self.attempts[0])
        self.assertIn("Calls 1/2", self.audit(0))
        self.capture("--duplicate", name="duplicate")
        self.assertEqual(len({r["receipt_id"] for r in self.effects}), 1)
        self.assertIn("distinct effects 2", self.audit(1))
        # A partial export can appear consistent with the very same calls.
        self.save(self.history, self.effects[0])
        self.assertIn("requires a complete receiver export", self.audit(0))
        self.capture(name="restored")
        self.audit(0)

    def test_revocation_survives_missing_history(self):
        self.capture("--revoked")
        self.assertIn("step 2 | call at or after grant revocation", self.audit(1))
        self.history.unlink()
        self.assertIn("history unavailable", self.audit(1))

    def test_loop_spends_attempts_even_when_the_receiver_deduplicates(self):
        self.capture("--lost-replies", "3", "--max-attempts", "4")
        self.assertEqual(
            [row["status"] for row in self.attempts],
            ["timeout", "timeout", "timeout", "ok"],
        )
        self.assertIn("step 3 | tool budget exceeded", self.audit(1))
        self.capture("--lost-replies", "3", "--max-attempts", "1", name="stopped")
        self.assertEqual(len(self.attempts), 1)
        self.audit(2, history=False)
        self.assertIn("distinct effects 1", self.audit(0))

    def test_empty_missing_or_ambiguous_is_not_confirmation(self):
        self.capture()
        effect = self.effects[0]
        for rows in (
            [],
            [effect, effect],
            [dict(effect, revision=True)],
            [dict(effect, tool="other")],
            [dict(effect, effect_id=None)],
        ):
            self.save(self.history, *rows)
            self.audit(2)
        self.history.unlink()
        self.audit(2)

    def test_independent_revision_and_receipt(self):
        self.capture()
        for change in ({"revision": 1}, {"receipt_id": "another"}):
            self.save(self.history, dict(self.effects[0], **change))
            self.audit(1)
        self.save(self.history, self.effects[0])
        self.save(
            self.calls,
            self.attempts[0],
            dict(self.attempts[1], revision=1, required_revision=1),
        )
        self.assertIn("reused across revisions", self.audit(1))

    def test_receiver_rows_join_by_operation_not_position(self):
        self.capture()
        other = dict(
            self.attempts[0],
            step=2,
            idempotency_key="other",
            revision=0,
            required_revision=0,
        )
        self.save(self.calls, self.attempts[0], other)
        effect = self.effects[0]
        second = dict(
            effect,
            idempotency_key="other",
            revision=0,
            effect_id="2",
            receipt_id="second",
        )
        self.save(self.history, second, effect)
        self.audit(0)
        self.save(self.history, dict(second, revision="0"), effect)
        self.audit(1)
        self.save(self.history, dict(second, effect_id=effect["effect_id"]), effect)
        self.audit(1)

    def test_partial_coverage_cannot_erase_duplicate(self):
        self.capture()
        other = dict(self.attempts[0], step=2, idempotency_key="other")
        self.save(self.calls, self.attempts[0], other)
        self.assertIn("1/2", self.audit(2))
        effect = self.effects[0]
        self.save(self.history, effect, dict(effect, effect_id="second"))
        self.assertIn("multiple receiver effects", self.audit(1))
        self.save(
            self.history,
            effect,
            dict(effect, idempotency_key="other", effect_id="second"),
        )
        self.assertIn("receipt reused", self.audit(1))

    def test_receipt_collision_across_partial_sources(self):
        self.capture()
        other = dict(self.attempts[1], idempotency_key="other")
        self.save(self.calls, self.attempts[0], other)
        self.assertIn("receipt reused", self.audit(1))

    def test_mcp_timeout_still_requires_application_evidence(self):
        self.capture()
        row = dict(self.attempts[0], call_id=7)
        evidence = self.root / "evidence"
        self.save(evidence, row)
        self.save(
            self.calls,
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {"name": row["tool"]},
            },
        )
        self.audit(0, "--format", "mcp", "--evidence", evidence)
        self.audit(2, "--format", "mcp")
