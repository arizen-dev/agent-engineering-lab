"""Compare read plans using supplied durations, assuming simultaneous parallel starts."""

import argparse
import json
from pathlib import Path

import investigation


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result


def fields(obj, names):
    if not isinstance(obj, dict) or set(obj) != set(names.split()):
        raise ValueError(f"expected exactly these fields: {names}")


def integer(obj, key, minimum=1):
    value = obj[key]
    if type(value) is not int or value < minimum:
        raise ValueError(f"{key} must be an integer >= {minimum}")
    return value


def prepare(alert):
    fields(alert, "service window revision metrics_ms deployment_ms metrics deployment")
    service = alert["service"]
    if not isinstance(service, str) or not service.strip():
        raise ValueError("service must be a nonblank string")
    key = service, integer(alert, "window")
    scope = (*key, integer(alert, "revision"))
    times = {tool: integer(alert, tool + "_ms") for tool in ("metrics", "deployment")}

    # Keep each source's observed revision, even when it differs from the assignment.
    metrics = alert["metrics"]
    if metrics is not None:
        fields(metrics, "revision errors requests")
        errors, requests = (
            integer(metrics, "errors", 0),
            integer(metrics, "requests", 0),
        )
        if errors > requests:
            raise ValueError("errors exceed requests")
        metrics = ((*key, integer(metrics, "revision")), errors, requests)
    deployment = alert["deployment"]
    if deployment is not None:
        fields(deployment, "revision changed")
        if type(deployment["changed"]) is not bool:
            raise ValueError("changed must be boolean")
        deployment = ((*key, integer(deployment, "revision")), deployment["changed"])

    def read(tool, assigned):
        if assigned != scope:
            raise ValueError("outside assigned scope")
        return {"metrics": metrics, "deployment": deployment}[tool]

    return scope, read, times


def compare(batch):
    fields(batch, "max_reads deadline_ms alerts")
    limit, deadline = integer(batch, "max_reads"), integer(batch, "deadline_ms")
    if not isinstance(batch["alerts"], list) or not batch["alerts"]:
        raise ValueError("alerts must be a nonempty list")
    alerts = [prepare(alert) for alert in batch["alerts"]]
    if len({scope[:2] for scope, _, _ in alerts}) != len(alerts):
        raise ValueError("duplicate service and window")

    lines = []
    eligible = []
    for route, project in (("conditional", sum), ("parallel", max)):
        total = worst = abstentions = 0
        for scope, read, times in alerts:
            decision, tools = investigation.run(route, scope, read, 2)
            ms = project(times[tool] for tool in tools)
            total += len(tools)
            worst = max(worst, ms)
            abstentions += decision == "ABSTAIN"
            lines.append(
                f"{route} {json.dumps(scope)} {decision} reads={len(tools)} projected_ms={ms}"
            )
        reasons = []
        if abstentions:
            reasons.append(f"ABSTAIN={abstentions}")
        if total > limit:
            reasons.append(f"reads exceed max_reads={limit}")
        if worst > deadline:
            reasons.append(f"time exceeds deadline_ms={deadline}")
        if not reasons:
            eligible.append((total, route))
        lines.append(
            f"{route} total_reads={total} worst_projected_ms={worst} "
            + (", ".join(reasons) or "eligible")
        )
    # Equal counts favor conditional, the first route evaluated.
    winner = min(eligible, key=lambda pair: pair[0])[1].upper() if eligible else "HOLD"
    return "\n".join([*lines, winner])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    try:
        batch = json.loads(
            args.file.read_text(encoding="utf-8"), object_pairs_hook=unique_object
        )
        print(compare(batch))
    except (OSError, ValueError, RecursionError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
