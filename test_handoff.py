"""Reopen real local measurements and change one handoff observation at a time."""

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class HandoffTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.run_dir = Path(work.name) / "run"
        subprocess.run(
            [
                sys.executable,
                "-B",
                ROOT / "benchmarks/handoff.py",
                ROOT / "recovery.py",
                self.run_dir,
                "--inject",
            ],
            check=True,
            capture_output=True,
            timeout=10,
        )
        self.calls = self.run_dir / "calls.jsonl"
        self.history = self.run_dir / "history.jsonl"
        self.approval = self.run_dir / "approval.json"
        self.tariff = self.run_dir / "tariff.json"
        self.db = self.run_dir / "receiver.sqlite"
        self.rows = [json.loads(line) for line in self.calls.read_text().splitlines()]
        self.grants = json.loads(self.approval.read_text())
        self.prices = json.loads(self.tariff.read_text())

    def check_result(self, expected, *extra):
        before = self.db.read_bytes()
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "agent_lab.cli",
                "handoff",
                self.run_dir,
                "--approval",
                self.approval,
                "--tariff",
                self.tariff,
                *extra,
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(self.db.read_bytes(), before)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.splitlines()[-1],
            ("CONFIRMED", "HOLD", "INCONCLUSIVE")[expected],
        )
        self.assertNotIn(self.rows[0]["idempotency_key"], result.stdout)
        if expected == 0:
            self.assertIn("requires a complete receiver export", result.stdout)
        return result.stdout

    def save_calls(self):
        self.calls.write_text("".join(json.dumps(row) + "\n" for row in self.rows))

    def test_recover_original_after_bad_lookup_export(self):
        for name, code, issue in (
            ("conflict", 1, "lookup receipt_id mismatch"),
            ("missing", 2, "missing lookup receipt_id"),
        ):
            path = self.run_dir / f"{name}.jsonl"
            first, second = map(json.loads, path.read_text().splitlines())
            self.assertEqual(first, self.rows[0])
            self.assertNotEqual(second["receipt_id"], self.rows[1]["receipt_id"])
            second["receipt_id"] = self.rows[1]["receipt_id"]
            self.assertEqual(second, self.rows[1])
            self.assertIn(issue, self.check_result(code, "--calls", path))
        self.check_result(0)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(
                db.execute("SELECT receipt_id FROM measurements").fetchall(),
                [(self.rows[1]["receipt_id"],)],
            )

    def test_handoff_requires_all_write_fences(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DROP TRIGGER closed_UPDATE")
        self.assertIn("receiver closure unavailable", self.check_result(2))

    def test_receipt_control_and_shared_budget(self):
        write, read = self.rows
        self.assertEqual([write["status"], read["status"]], ["timeout", "ok"])
        self.assertNotEqual(write["worker"], read["worker"])
        self.assertIsNone(write["receipt_id"])
        with closing(
            sqlite3.connect(self.db.resolve().as_uri() + "?mode=ro", uri=True)
        ) as db:
            rows = db.execute(
                "SELECT CAST(effect_id AS TEXT),receipt_id,bytes FROM measurements "
                "WHERE tool=? AND idempotency_key=? AND revision=?",
                (write["tool"], write["idempotency_key"], write["revision"]),
            ).fetchall()
        self.assertEqual(
            rows,
            [
                (
                    read["effect_id"],
                    read["receipt_id"],
                    (ROOT / "recovery.py").stat().st_size,
                )
            ],
        )
        elapsed = (sum(row["elapsed_ns"] for row in self.rows) + 999) // 1000
        self.assertGreater(elapsed, 0)
        self.prices["max_elapsed_us"] = elapsed
        self.tariff.write_text(json.dumps(self.prices))
        out = self.check_result(0)
        self.assertIn("cost=4/4", out)
        self.assertIn(f"elapsed_us={elapsed}/{elapsed}", out)
        for key in ("max_calls", "max_cost", "max_elapsed_us"):
            self.tariff.write_text(
                json.dumps({**self.prices, key: self.prices[key] - 1})
            )
            self.assertIn("budget exceeded", self.check_result(1))
        self.tariff.write_text(json.dumps(self.prices))
        self.check_result(0)

    def test_submicrosecond_cost_of_the_last_lookup(self):
        used = sum(row["elapsed_ns"] for row in self.rows)
        limit_us = (used + 999) // 1000
        self.prices["max_elapsed_us"] = limit_us
        self.tariff.write_text(json.dumps(self.prices))
        self.rows[1]["elapsed_ns"] += limit_us * 1000 - used
        self.save_calls()
        self.check_result(0)
        self.rows[1]["elapsed_ns"] += 1
        self.save_calls()
        self.assertIn("elapsed_us budget exceeded", self.check_result(1))
        # A rounded observation cannot establish this boundary.
        self.rows[1]["elapsed_us"] = self.rows[1].pop("elapsed_ns") // 1000
        self.save_calls()
        self.assertIn("missing elapsed_ns", self.check_result(2))

    def test_wrong_grant_and_role(self):
        for field in ("revision", "idempotency_key"):
            self.approval.write_text(json.dumps({**self.grants, field: "other"}))
            self.check_result(1)
        grant = self.grants["lookup-receipt"]
        grant["approved"] = False
        self.approval.write_text(json.dumps(self.grants))
        self.assertIn("approval denied", self.check_result(1))
        grant["approved"] = True
        grant["worker"] = self.rows[0]["worker"]
        self.approval.write_text(json.dumps(self.grants))
        self.assertIn("wrong worker", self.check_result(1))
        self.approval.unlink()
        self.check_result(2)

    def test_revocation_boundary_survives_missing_history(self):
        lookup = self.grants["lookup-receipt"]
        at = datetime.fromisoformat(self.rows[1]["at"])
        lookup["revoked_at"] = (at + timedelta(microseconds=1)).isoformat()
        self.approval.write_text(json.dumps(self.grants))
        self.check_result(0)
        self.history.unlink()
        self.check_result(2)
        lookup["revoked_at"] = at.isoformat()
        self.approval.write_text(json.dumps(self.grants))
        self.assertIn("grant revoked", self.check_result(1))

    def test_each_grant_boundary_survives_a_gap_in_the_other(self):
        grant = self.grants["lookup-receipt"]
        at = datetime.fromisoformat(self.rows[1]["at"])
        future = (at + timedelta(microseconds=1)).isoformat()
        for absent, other, excluded, allowed, reason in (
            (
                "revoked_at",
                "valid_from",
                future,
                at.isoformat(),
                "grant not yet active",
            ),
            ("valid_from", "revoked_at", at.isoformat(), future, "grant revoked"),
        ):
            for invalid in (False, True):
                grant.pop(absent, None)
                if invalid:
                    grant[absent] = "unknown"
                for value, code in ((excluded, 1), (allowed, 2)):
                    with self.subTest(bound=absent, invalid=invalid, value=value):
                        grant[other] = value
                        self.approval.write_text(json.dumps(self.grants))
                        report = self.check_result(code)
                        self.assertIn("missing grant timing", report)
                        if code == 1:
                            self.assertIn(reason, report)
        grant.update(valid_from=at.isoformat(), revoked_at=None)
        self.approval.write_text(json.dumps(self.grants))
        self.check_result(0)

    def test_no_replay_or_early_takeover(self):
        at = self.rows[1]["at"]
        self.rows[1]["at"] = self.rows[0]["at"]
        self.save_calls()
        self.assertIn("before timeout", self.check_result(1))
        self.rows[1]["at"] = at
        self.rows[1]["tool"] = "record-size"
        self.save_calls()
        self.assertIn("no replay", self.check_result(1))

    def test_lost_reply_is_charged(self):
        self.rows[0]["cost"] = 0
        self.save_calls()
        self.assertIn("differs from tariff", self.check_result(1))
        self.rows[0]["cost"] = True
        self.save_calls()
        self.assertIn("cost=unknown", self.check_result(2))
        self.prices["max_cost"] = 3
        self.tariff.write_text(json.dumps(self.prices))
        self.check_result(1)

    def test_effect_identity_and_duplicate(self):
        original = self.history.read_text()
        effect = json.loads(original)
        self.history.write_text(
            original + json.dumps(dict(effect, effect_id="second")) + "\n"
        )
        self.assertIn("multiple receiver effects", self.check_result(1))
        for field in ("effect_id", "receipt_id"):
            self.history.write_text(json.dumps({**effect, field: "other"}))
            self.assertIn(f"lookup {field} mismatch", self.check_result(1))
        self.history.write_text(original)
        self.check_result(0)
