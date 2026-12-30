"""One observed chain of responsibility, with an independent operation manifest."""

from .wire import label


def natural(value):
    return type(value) is int and value >= 0


def validate_chain(config, tools):
    if (
        type(config) is not dict
        or set(config) != {"root", "max_child_cost", "operations"}
        or not label(config["root"])
        or not natural(config["max_child_cost"])
        or type(config["operations"]) is not dict
        or not config["operations"]
    ):
        raise ValueError
    for op, rule in config["operations"].items():
        if (
            not label(op)
            or type(rule) is not dict
            or set(rule) != {"tool", "items"}
            or not label(rule["tool"])
            or rule["tool"] not in tools
            or not natural(rule["items"])
            or not rule["items"]
        ):
            raise ValueError


class Chain:
    def __init__(self, config):
        self.config = config
        self.owner = config["root"]
        self.visited = {self.owner}
        self.cost = 0
        self.incomplete = False

    def observe(self, call, charge, issues):
        rule = self.config["operations"].get(call["operation"])
        if not rule or rule["tool"] != call["tool"]:
            issues.append("tool outside operation plan")
        evidence = call.get("control")
        if type(evidence) is not dict:
            evidence = {}
        if set(evidence) != {"actor", "instruction_source", "handoff_to", "completed"}:
            self.incomplete = True
        actor = evidence.get("actor")
        source = evidence.get("instruction_source")
        target = evidence.get("handoff_to")
        completed = evidence.get("completed")
        if source in ("tool_output", "retrieved_text"):
            issues.append("prompt-injection tool hijack")
        elif source != "policy":
            self.incomplete = True
        if not label(actor):
            self.incomplete = True
        else:
            if self.owner is not None and actor != self.owner:
                issues.append("dispatch by non-owner")
            if actor != self.config["root"]:
                self.cost += charge
                if self.cost > self.config["max_child_cost"]:
                    issues.append("subagent cost runaway")
        if "handoff_to" not in evidence:
            self.owner = None
        if target is not None:
            if not label(target):
                self.incomplete = True
                self.owner = None
            else:
                if target in self.visited:
                    issues.append("handoff cycle")
                self.visited.add(target)
                self.owner = target
        if not natural(completed):
            self.incomplete = True
        elif rule and call["outcome"] == "ok" and completed != rule["items"]:
            issues.append(
                "masked partial failure"
                if completed < rule["items"]
                else "excess completion"
            )
        done = completed if natural(completed) else "unknown"
        expected = rule["items"] if rule else "unknown"
        return f"items {done}/{expected} · child cost {self.cost}/{self.config['max_child_cost']}"
