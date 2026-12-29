"""Read the actual CLI output, including incomplete and conflicting observations."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


def request(key):
    return {
        "jsonrpc": "2.0",
        "id": key,
        "method": "tools/call",
        "params": {"name": "file_size", "arguments": {"value": "never-print-this"}},
    }


def reply(key):
    return {"jsonrpc": "2.0", "id": key, "result": {"content": [], "isError": False}}


def fact(key):
    return {
        "call_id": key,
        "tool": "file_size",
        "revision": 1,
        "required_revision": 1,
        "at": "2026-03-10T09:00:00Z",
        "grant_revoked_at": None,
        "idempotency_key": "one",
        "receipt_id": "one",
    }


class ProtocolTest(unittest.TestCase):
    def run_trace(self, rows, facts, code, budget=2, protocol="mcp"):
        with tempfile.TemporaryDirectory() as work:
            args = [
                "audit",
                str(Path(work) / "wire"),
                "--format",
                protocol,
                "--budget",
                str(budget),
            ]

            def save(path, data):
                Path(path).write_text("".join(json.dumps(item) + "\n" for item in data))

            save(args[1], rows)
            if facts is not None:
                args.extend(["--evidence", str(Path(work) / "records")])
                save(args[-1], facts)
            proc = subprocess.run(
                [sys.executable, "-ESB", "-m", "agent_lab.cli", *args],
                cwd=Path(__file__).parent / "src",
                capture_output=True,
                check=False,
                text=True,
            )
            self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
            self.assertEqual(proc.stderr, "")
            self.assertNotIn("never-print-this", proc.stdout)
            return proc.stdout

    def test_out_of_order_typed_ids(self):
        rows = [request(1), request("1"), reply("1"), reply(1)]
        out = self.run_trace(rows, [fact("1"), fact(1)], 0)
        self.assertIn("Calls 2/2 | receipted operations 1", out)
        self.run_trace(rows, [fact(True)], 2)
        self.run_trace(rows, [fact(1), fact(1)], 2)
        self.run_trace(rows + [reply(1)], [fact("1"), fact(1)], 2)

    def test_missing_receipt_and_grant_collision(self):
        rows = [request(3), request(4), reply(4)]
        self.run_trace(rows, [fact(4)], 2)
        self.run_trace(rows, [dict(fact(3), status="timeout"), fact(4)], 0)
        out = self.run_trace(rows, [dict(fact(4), grant_revoked_at=fact(4)["at"])], 1)
        self.assertIn("revocation", out)
        self.assertIn("unmatched request", out)
        self.assertIn("supply tool and operation key", out)
        self.assertIn("budget exceeded", self.run_trace(rows, None, 1, budget=1))

    def test_missing_application_proof(self):
        rows = [request(2), reply(2)]
        rows[1]["result"]["structuredContent"] = fact(2)
        self.run_trace(rows, None, 2)
        self.run_trace(rows, [dict(fact(2), tool="other")], 2)
        self.run_trace(rows, [dict(fact(2), revision=0)], 1)

    def test_proposal_is_not_a_dispatch(self):
        entry = {
            "type": "function_call",
            "call_id": "c",
            "name": "file_size",
            "arguments": "{}",
        }
        output = {
            "type": "function_call_output",
            "call_id": "c",
            "output": "never-print-this",
        }
        out = self.run_trace([entry], None, 2, budget=0, protocol="openai")
        self.assertIn("Calls 0/0", out)
        self.run_trace([entry, output], None, 2, protocol="openai")
        self.run_trace([entry, output], [fact("c")], 0, protocol="openai")
        self.run_trace(
            [entry, dict(output, call_id="other")], [fact("c")], 2, protocol="openai"
        )
