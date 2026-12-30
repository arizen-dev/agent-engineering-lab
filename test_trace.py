"""Exercise the same CLI boundary on a user-style export outside the checkout."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class AuditTest(unittest.TestCase):
    def setUp(self):
        self.first = {
            "step": 1,
            "tool": "transfer",
            "status": "timeout",
            "idempotency_key": "do-not-print-operation",
            "receipt_id": "receiver-22",
            "at": "2026-03-01T04:59:58Z",
            "grant_revoked_at": None,
            "revision": "5",
            "required_revision": "5",
        }
        self.next = dict(
            self.first, step=2, at="2026-03-01T05:00:00Z", status="replayed"
        )

    def check(self, code, *fragments, budget=2):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "attempts.jsonl"
            path.write_text(
                "".join(json.dumps(r) + "\n" for r in (self.first, self.next))
            )
            result = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "agent_lab.cli",
                    "audit",
                    str(path),
                    "--budget",
                    str(budget),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        self.assertEqual(
            result.stdout.strip().splitlines()[-1],
            ("PASS", "HOLD", "INCONCLUSIVE")[code],
        )
        self.assertNotIn(self.first["idempotency_key"], result.stdout + result.stderr)
        for text in fragments:
            self.assertIn(text, result.stdout)

    def test_receipt_reused_at_budget(self):
        self.check(0, "Calls 2/2", "distinct receipts 1")

    def test_revision_belongs_to_the_tool_and_key_even_without_history(self):
        self.next.update(revision="6", required_revision="6")
        for receipt in ("receiver-22", None):
            with self.subTest(receipt=receipt):
                self.first["receipt_id"] = receipt
                self.check(1, "step 2 | operation reused across revisions")
        self.first["receipt_id"] = "receiver-22"
        self.next.update(tool="other")
        self.check(0)
        self.next.update(tool="transfer", idempotency_key="other", receipt_id="other")
        self.check(0)
        self.next.update(
            idempotency_key=self.first["idempotency_key"],
            receipt_id="receiver-22",
            revision=None,
        )
        self.check(2, "supply both revisions")

    def test_grant_ends_at_call_even_with_same_receipt(self):
        self.next["grant_revoked_at"] = "2026-03-01T06:00:00+01:00"
        self.check(1, "step 2", "revocation")

    def test_timeout_without_receiver_evidence(self):
        self.first["receipt_id"] = None
        self.check(2, "step 1", "missing receiver receipt")

    def test_known_violations_survive_missing_grant_history(self):
        self.next.update(revision="4", receipt_id="receiver-23")
        del self.next["grant_revoked_at"]
        self.check(
            1,
            "budget exceeded",
            "stale",
            "possible duplicate effect",
            "grant history",
            budget=1,
        )
