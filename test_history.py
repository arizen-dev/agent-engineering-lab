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

from benchmarks import receiver

ROOT = Path(__file__).resolve().parent


class HistoryTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)

    def capture(self, *flags, name="run", closed=True):
        run = self.root / name
        source = ROOT / "recovery.py"
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                ROOT / "benchmarks/receiver.py",
                source,
                run,
                *flags,
                *(["--close"] if closed else []),
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        self.db = run / "receiver.sqlite"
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

    def audit(self, code, *extra, history=True, boundary=True):
        args = ["audit", self.calls, "--budget", "2", *extra]
        if history:
            args.extend(["--history", self.history])
            if boundary:
                args.extend(["--receiver", self.db])
        result = subprocess.run(
            [sys.executable, "-B", "-m", "agent_lab.cli", *args],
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
        self.assertIn("history differs from closed receiver", self.audit(2))
        self.capture(name="restored")
        self.audit(0)

    def test_old_export_cannot_clear_a_late_write(self):
        self.capture(closed=False)
        self.audit(2, boundary=False)
        self.assertIn("receiver closure unavailable", self.audit(2))
        effect = self.effects[0]
        receipt = receiver.record(
            self.db, ROOT / "recovery.py", effect["idempotency_key"], True, False
        )
        self.assertEqual(receipt, effect["receipt_id"])
        self.audit(2)
        receiver.seal(self.db)
        self.assertIn("history differs", self.audit(2))
        with closing(sqlite3.connect(self.db)) as db:
            db.row_factory = sqlite3.Row
            rows = [dict(row) for row in db.execute(receiver.PROJECTION)]
        self.assertEqual(len(rows), 2)
        self.save(self.history, *rows)
        self.audit(1, boundary=False)
        self.audit(1)

    def test_closed_receiver_rejects_late_mutations(self):
        self.capture()
        self.audit(2, boundary=False)
        with closing(sqlite3.connect(self.db)) as db:
            for sql in (
                "INSERT INTO measurements(bytes) VALUES (9)",
                "UPDATE measurements SET bytes=0",
                "DELETE FROM measurements",
            ):
                with (
                    self.assertRaisesRegex(sqlite3.IntegrityError, "receiver closed"),
                    db,
                ):
                    db.execute(sql)
        self.audit(0)
        self.db.unlink()
        self.audit(2)
        self.assertFalse(self.db.exists())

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

    def test_cross_key_ids_outside_the_trace_do_not_inflate_counts(self):
        self.capture()
        self.save(self.calls, self.attempts[0])
        row = self.effects[0]
        extra = dict(row, idempotency_key="other", receipt_id="second", effect_id="2")
        for field, reason in (
            ("receipt_id", "receiver receipt reused"),
            ("effect_id", "conflicting receiver effect binding"),
        ):
            collision = dict(extra, **{field: row[field]})
            for rows in ((row, collision), (collision, row)):
                with self.subTest(field=field, first=rows[0]["idempotency_key"]):
                    self.save(self.history, *rows)
                    result = self.audit(1)
                    self.assertIn(reason, result)
                    self.assertIn("Receiver operations 1/1 | distinct effects 1", result)
        for other in (extra, dict(row, tool="other"), dict(row, idempotency_key=[])):
            self.save(self.history, row, other)
            self.assertIn("unmatched receiver history", self.audit(2))
        invalid = dict(extra, receipt_id=[], effect_id=[])
        self.save(self.history, row, invalid, dict(invalid, idempotency_key="third"))
        self.audit(2)

    def test_empty_export_requires_matching_closed_evidence(self):
        self.capture(closed=False)
        self.save(self.history)
        self.save(self.calls, self.attempts[0])
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM measurements")
        self.assertNotIn("no recorded effect", self.audit(2))
        receiver.seal(self.db)
        self.assertIn("no recorded effect", self.audit(2))
        self.save(self.calls, self.attempts[1])
        self.assertIn("unverified caller receipt", self.audit(2))
        self.save(self.history, self.effects[0])
        self.assertIn("history differs", self.audit(2))
        self.history.unlink()
        self.assertNotIn("no recorded effect", self.audit(2))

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
        self.capture(closed=False)
        other = dict(
            self.attempts[0],
            step=2,
            idempotency_key="other",
            revision="0",
            required_revision="0",
        )
        self.save(self.calls, self.attempts[0], other)
        effect = self.effects[0]
        second = dict(
            effect,
            idempotency_key="other",
            revision="0",
            effect_id="2",
            receipt_id="second",
        )
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(
                "INSERT INTO measurements(tool,idempotency_key,revision,receipt_id) VALUES (:tool,:idempotency_key,:revision,:receipt_id)",
                second,
            )
        receiver.seal(self.db)
        self.save(self.history, second, effect)
        self.audit(0)
        self.save(self.history, dict(second, revision=0), effect)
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
