"""Read the actual CLI output, including incomplete and conflicting observations."""

import json
import shutil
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
    def run_trace(self, rows, facts, code, budget=2, protocol="mcp", html=False):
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
            page = Path(work) / "report.html"
            if html == "occupied":
                page.write_bytes(b"existing\x00report")
            if html:
                args.extend(["--html", str(page)])
            limit = ["prlimit", "--fsize=512", "--"] if html == "capped" else []
            proc = subprocess.run(
                [*limit, sys.executable, "-B", "-m", "agent_lab.cli", *args],
                capture_output=True,
                check=False,
                text=True,
            )
            self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
            self.assertEqual(proc.stderr, "")
            self.assertNotIn("never-print-this", proc.stdout)
            if html == "occupied":
                self.assertEqual(page.read_bytes(), b"existing\x00report")
                self.assertIn("HTML write failed", proc.stdout)
            elif html == "capped":
                self.assertFalse(page.exists())
                self.assertIn("HTML write failed", proc.stdout)
            elif html:
                self.page = page.read_text()
                self.assertIn(("PASS", "HOLD", "INCONCLUSIVE")[code], self.page)
                self.assertEqual(page.stat().st_mode & 0o077, 0)
                for marker in ("never-print-this", "<script", "onerror=", "PRIVATE"):
                    self.assertNotIn(marker, self.page)
            return proc.stdout

    @unittest.skipUnless(shutil.which("prlimit"), "requires prlimit")
    def test_interrupted_report(self):
        self.run_trace([request(1), reply(1)], [fact(1)], 2, html="capped")

    def test_occupied_report_keeps_known_violation(self):
        rows = [request(1), reply(1)]
        for budget, code in ((0, 1), (1, 2)):
            out = self.run_trace(rows, [fact(1)], code, budget=budget, html="occupied")
            self.assertEqual(out.splitlines()[-1], ("HOLD", "INCONCLUSIVE")[code - 1])
            if code == 1:
                self.assertIn("tool budget exceeded", out)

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

    def test_function_spans(self):
        span = {
            "object": "trace.span",
            "trace_id": "trace_x",
            "id": "span_1",
            "started_at": fact("x")["at"],
            "ended_at": "2026-03-10T09:00:01Z",
            "span_data": {
                "type": "function",
                "name": "file_size",
                "input": "never-print-this",
                "output": "<script>PRIVATE</script>",
            },
            "error": None,
        }
        records = [fact("span_1")]
        self.run_trace([span], records, 0, protocol="agents", html=True)
        self.run_trace([span], None, 2, protocol="agents", html=True)
        self.run_trace([dict(span, ended_at=None)], records, 2, protocol="agents")
        self.run_trace(
            [dict(span, error={"message": "PRIVATE"})],
            records,
            0,
            protocol="agents",
            html=True,
        )
        self.assertIn("Operation 1 · error", self.page)
        for bad in (
            span,
            dict(span, id="s2", trace_id="other"),
            dict(span, id="s2", started_at="2025-01-01T00:00:00Z"),
            dict(span, id="s2", span_data={"type": "generation"}),
        ):
            self.run_trace([span, bad], records, 2, protocol="agents")
        self.run_trace([span], records, 1, budget=0, protocol="agents", html=True)
        self.assertIn("tool budget exceeded", self.page)

    def test_graph_correlates_interleaved_tools(self):
        start = {
            "event": "on_tool_start",
            "run_id": "a",
            "name": "file_size",
            "data": {"input": "never-print-this"},
        }
        end = dict(
            start,
            event="on_tool_end",
            data={"output": {"content": "<img onerror=PRIVATE>"}},
        )
        rows = [start, dict(start, run_id="b"), dict(end, run_id="b"), end]
        facts = [fact("b"), fact("a")]
        self.run_trace(rows, facts, 0, protocol="langgraph", html=True)
        self.run_trace(rows[:-1], facts, 2, protocol="langgraph", html=True)
        self.assertIn("unmatched request", self.page)
        for bad in (
            dict(end, name="other"),
            dict(end, run_id="c"),
            start,
            dict(end, data={}),
            dict(end, event="on_chain_end"),
        ):
            self.run_trace([start, bad], [fact("a")], 2, protocol="langgraph")
        self.run_trace(
            rows,
            [dict(r, grant_revoked_at=r["at"]) for r in facts],
            1,
            protocol="langgraph",
            html=True,
        )
        self.assertEqual(self.page.count("call at or after grant revocation"), 2)
        self.assertIn('href="#s0"', self.page)

    def test_mixed_findings_count_one_entry_and_preserve_both_reasons(self):
        rows = [request(1), reply(1)]
        record = fact(1)
        self.run_trace(rows, [record], 0, html=True)
        self.assertIn("Entries with findings 0/1", self.page)
        self.assertNotIn('id="filter"', self.page)
        record["grant_revoked_at"] = record["at"]
        del record["required_revision"]
        self.run_trace(rows, [record], 1, html=True)
        self.assertIn("Entries with findings 1/1", self.page)
        self.assertIn("HOLD · call at or after grant revocation", self.page)
        self.assertIn("INCONCLUSIVE · supply both revisions", self.page)
        self.assertNotIn('id="filter"', self.page)

    def test_replay_preserves_only_local_operation_aliases(self):
        records = [
            dict(fact(str(i)), idempotency_key="PRIVATE", receipt_id="never-print-this")
            for i in range(2)
        ]
        self.run_trace(
            [request("0"), reply("0"), request("1"), reply("1")],
            records,
            1,
            budget=1,
            html=True,
        )
        self.assertEqual(self.page.count("Operation 1 · ok"), 2)
        self.assertIn("Content-Security-Policy", self.page)
        self.assertIn('href="#s1"', self.page)
        self.assertIn('type="checkbox"', self.page)
        self.assertIn("Entries with findings 1/2", self.page)
        self.assertIn('aria-controls="steps"', self.page)
