"""Read-only alert routing. A matching deployment suggests a check, not a cause."""


def valid_scope(scope):
    """Require an exact (service, window, revision) tuple."""
    return (
        type(scope) is tuple
        and len(scope) == 3
        and type(scope[0]) is str
        and bool(scope[0].strip())
        and all(type(n) is int and n > 0 for n in scope[1:])
    )


def _high(scope, metrics):
    if not valid_scope(scope) or type(metrics) is not tuple or len(metrics) != 3:
        return None
    observed, errors, requests = metrics
    if not valid_scope(observed) or observed != scope:
        return None
    if type(errors) is not int or type(requests) is not int:
        return None
    if requests <= 0 or not 0 <= errors <= requests:
        return None
    return 20 * errors >= requests


def needs_deployment(scope, metrics):
    return _high(scope, metrics) is True


def decide(scope, metrics, deployment):
    high = _high(scope, metrics)
    if high is None:
        return "ABSTAIN"
    if not high:
        return "BELOW"
    if type(deployment) is not tuple or len(deployment) != 2:
        return "ABSTAIN"
    observed, changed = deployment
    if not valid_scope(observed) or observed != scope or type(changed) is not bool:
        return "ABSTAIN"
    return "CHECK_RELEASE" if changed else "CHECK_SERVICE"
