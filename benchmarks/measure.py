"""Time one local audit or one plain count, each in a fresh Linux process."""

import argparse
import json
import resource
import sys
import time
from pathlib import Path

from agent_lab.cli import audit, read_lines


def plain(trace, records):
    # Restricted to this producer's complete run of one read per operation.
    requests = []
    replies = []
    for line in trace:
        row = json.loads(line)
        if row.get("method") == "tools/call":
            requests.append(row["id"])
        elif row.get("result", {}).get("isError") is False:
            replies.append(row["id"])
    facts = [json.loads(line) for line in records]
    print(f"Requests {len(requests)} | replies {len(replies)} | records {len(facts)}")
    if (
        len(set(requests)) != 10_000
        or requests != replies
        or requests != [f["call_id"] for f in facts]
    ):
        return 2
    return int(
        any(
            len({f[key] for f in facts}) != 10_000
            for key in ("receipt_id", "idempotency_key")
        )
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("arm", choices=("plain", "audit"))
    cli.add_argument("directory", type=Path)
    args = cli.parse_args()
    if not sys.platform.startswith("linux"):
        cli.error("Linux required for RSS in KiB")
    start = time.perf_counter()
    calls = read_lines(args.directory / "calls.jsonl")
    evidence = read_lines(args.directory / "evidence.jsonl")
    if len(calls) != 20_000 or len(evidence) != 10_000:
        cli.error("expected a full capture from benchmarks/capture.py")
    code = (
        plain(calls, evidence)
        if args.arm == "plain"
        else audit(calls, 10_000, "mcp", evidence)
    )
    elapsed = time.perf_counter() - start
    print(
        f"{args.arm} {elapsed:.4f} s | peak {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss} KiB"
    )
    raise SystemExit(code)
