"""Read one alert with a bounded tool budget. Charges follow plan order."""

from concurrent.futures import ThreadPoolExecutor

import triage


def run(route, scope, read, budget):
    if type(route) is not str or route not in ("conditional", "parallel"):
        raise ValueError("invalid route")
    if type(budget) is not int or budget < 0:
        raise ValueError("invalid budget")
    if not triage.valid_scope(scope):
        raise ValueError("invalid scope")
    if not budget:
        return "ABSTAIN", ()

    def observe(tool):
        try:
            return read(tool, scope)
        except OSError:
            return None

    tools = ("metrics", "deployment")
    if route == "parallel" and budget >= 2:
        with ThreadPoolExecutor(max_workers=2) as pool:
            metrics, deployment = pool.map(observe, tools)
    else:
        metrics = observe("metrics")
        if budget >= 2 and triage.needs_deployment(scope, metrics):
            deployment = observe("deployment")
        else:
            deployment = None
            tools = ("metrics",)
    return triage.decide(scope, metrics, deployment), tools
