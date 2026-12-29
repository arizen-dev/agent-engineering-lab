"""Compare read budgets on two receiver captures, revoked first and clean second."""

import argparse
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path
from time import monotonic_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from agent_lab.cli import audit, read_lines
from agent_lab.closure import closed_rows


def verdict(calls, history=None, closed=None):
    if not calls:
        return "INCONCLUSIVE"
    try:
        with redirect_stdout(None):
            # Each receiver capture has its own two dispatches. Reads share a separate cap.
            code = audit(calls, 2, history=history, closed=closed)
    except ValueError:
        return "INCONCLUSIVE"
    return ("PASS", "HOLD", "INCONCLUSIVE")[code]


def run(tasks, conditional, cap, deadline_us, clock=monotonic_ns):
    start = clock()
    end = start + deadline_us * 1000
    reads = late = 0
    decisions = {}

    def read(path):
        nonlocal reads, late
        if reads >= cap or clock() >= end:
            return None
        reads += 1
        try:
            lines = (
                closed_rows(path)
                if path.name == "receiver.sqlite"
                else read_lines(path)
            )
        except (OSError, ValueError):
            lines = None
        if clock() > end:
            late += 1
            return None
        return lines

    for name, directory in tasks:
        calls = read(directory / "calls.jsonl")
        decision = verdict(calls)
        if not (conditional and decision == "HOLD"):
            history = read(directory / "history.jsonl")
            closed = read(directory / "receiver.sqlite")
            checked = verdict(calls, history, closed) if history else "INCONCLUSIVE"
            if decision != "HOLD":
                decision = checked
        if decision == "PASS" and clock() > end:
            decision = "INCONCLUSIVE"
        decisions[name] = decision

    return {
        "decisions": decisions,
        "reads": reads,
        "unresolved": list(decisions.values()).count("INCONCLUSIVE"),
        "late_reads": late,
        "elapsed_us": (clock() - start) // 1000,
    }


def compare(revoked, clean, deadline_us):
    tasks = (("revoked", revoked), ("clean", clean))
    rows = []
    for cap in (4, 6):
        fixed = run(tasks, False, cap, deadline_us)
        conditional = run(tasks, True, cap, deadline_us)
        rows.append(
            {
                "cap": cap,
                "deadline_us": deadline_us,
                "fixed": fixed,
                "conditional": conditional,
                "disagreements": [
                    name
                    for name, _ in tasks
                    if fixed["decisions"][name] != conditional["decisions"][name]
                ],
            }
        )
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revoked", type=Path)
    parser.add_argument("clean", type=Path)
    parser.add_argument("--deadline-us", type=int, default=1_000_000)
    args = parser.parse_args()
    if args.deadline_us < 0:
        parser.error("deadline must be nonnegative")
    print(json.dumps(compare(args.revoked, args.clean, args.deadline_us), indent=2))
