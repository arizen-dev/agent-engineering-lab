"""Route a fictional alert using read-only evidence. Run python3 -ESB incident.py."""

import argparse

from investigation import run

SCOPE = ("checkout", 14, 3)
OLD = ("checkout", 14, 2)
CASES = {
    # The same two read tools are available to both plans.
    "quiet": ((SCOPE, 4, 100), (SCOPE, True)),
    "changed": ((SCOPE, 5, 100), (SCOPE, True)),
    "steady": ((SCOPE, 5, 100), (SCOPE, False)),
    "stale": ((SCOPE, 5, 100), (OLD, True)),
    "no_metrics": (None, (SCOPE, True)),
    "no_traffic": ((SCOPE, 0, 0), (SCOPE, False)),
}


def investigate(case, route, budget):
    metrics, deployment = CASES[case]

    def read(tool, scope):
        if scope != SCOPE:
            raise ValueError("outside assigned scope")
        if tool == "metrics":
            return metrics
        if tool == "deployment":
            return deployment
        raise ValueError("unknown tool")

    return run(route, SCOPE, read, budget)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--case", choices=CASES, help="inspect one pair of input records"
    )
    parser.add_argument(
        "--budget",
        type=int,
        choices=(0, 1, 2),
        default=2,
        help="maximum reads per investigation, shared by its workers",
    )
    args = parser.parse_args()
    cases = [args.case] if args.case else CASES
    if args.case:
        print("Assigned scope", SCOPE)
        print("Fixture inputs (observer only)", CASES[args.case])
    print("case        plan         decision       reads   charged tools")
    for route in ("conditional", "parallel"):
        total = 0
        for case in cases:
            decision, calls = investigate(case, route, args.budget)
            total += len(calls)
            print(
                f"{case:11} {route:12} {decision:14} {len(calls):5}   {', '.join(calls) or '-'}"
            )
        print(route, "total reads", total)


if __name__ == "__main__":
    main()
