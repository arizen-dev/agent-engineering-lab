"""Replay read-only tool choices on the two alerts shipped with the lab."""

import argparse
import json
from pathlib import Path

import investigation
import triage
import workload


def propose(scope, observations):
    """Scripted stand-in. Only the observations so far are visible."""
    if not observations:
        return "metrics"
    if not triage.needs_deployment(scope, observations["metrics"]):
        return None
    if "deployment" not in observations:
        return "deployment"
    if (
        triage.decide(scope, observations["metrics"], observations["deployment"])
        == "ABSTAIN"
    ):
        return "archive"
    return None


def adaptive(scope, read, budget, choose=propose):
    seen = {}
    for _ in range(budget):
        tool = choose(scope, seen.copy())
        if tool is None:
            break
        if (
            type(tool) is not str
            or tool not in ("metrics", "deployment", "archive")
            or tool in seen
        ):
            return "ABSTAIN", tuple(seen)
        seen[tool] = read(tool, scope)
    # The proposer cannot issue a verdict or supply its own observation.
    records = [seen.get("deployment"), seen.get("archive")]
    results = {triage.decide(scope, seen.get("metrics"), record) for record in records}
    results.discard("ABSTAIN")
    return (results.pop() if len(results) == 1 else "ABSTAIN"), tuple(seen)


def compare(alert, primary, archive, budget):
    scope, read, _ = workload.prepare(alert)

    def lookup(tool, assigned):
        if assigned != scope:
            raise ValueError("outside assigned scope")
        if tool == "archive":
            return archive
        if tool == "deployment" and not primary:
            return None
        return read(tool, assigned)

    # The one-read rule can clear a quiet window, but cannot attribute an alert.
    rule = investigation.run("conditional", scope, lookup, 1)
    workflow = investigation.run("conditional", scope, lookup, min(2, budget))

    # Give the fixed workflow the same fallback before crediting autonomy.
    metrics = lookup("metrics", scope)
    tools = ("metrics",)
    status = triage.decide(scope, metrics, None)
    if budget >= 2 and triage.needs_deployment(scope, metrics):
        tools += ("deployment",)
        status = triage.decide(scope, metrics, lookup("deployment", scope))
        if budget >= 3 and status == "ABSTAIN":
            tools += ("archive",)
            status = triage.decide(scope, metrics, lookup("archive", scope))
    fallback = status, tools
    choice = adaptive(scope, lookup, budget)
    return {"rule": rule, "workflow": workflow, "chooser": choice, "patched": fallback}


def run(fault, budget):
    alerts = json.loads(Path(__file__).with_name("alerts.json").read_text())["alerts"]
    for alert in alerts:
        scope, read, _ = workload.prepare(alert)
        # Model a second store populated before the live feed goes offline.
        archive = None if fault == "both" else read("deployment", scope)
        if fault == "stale":
            archive = ((*scope[:2], scope[2] - 1), archive[1])
        yield scope[1], compare(alert, fault == "none", archive, budget)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--outage", choices=("none", "live", "both", "stale"), default="none"
    )
    parser.add_argument("--reads", type=int, choices=(1, 2, 3), default=3)
    args = parser.parse_args()
    print("window route decision reads tools")
    for window, rows in run(args.outage, args.reads):
        for route, (decision, tools) in rows.items():
            print(window, route, decision, len(tools), ",".join(tools))
