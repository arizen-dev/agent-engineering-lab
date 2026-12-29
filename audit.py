"""Observe orders in independent lab trials. Each assigned trial is one intent."""

from lab import trial


def compare(cases):
    """Count available evidence even when the other observation is missing."""
    accepted = duplicates = pending = unknown = missing = 0
    for row in cases.values():
        requests = row.get("requests") if row is not None else None
        history = row.get("history") if row is not None else None
        # An observed empty ledger is possible when a proposal was refused.
        missing += requests is None or not history
        if history:
            unknown += history[-1] == "UNKNOWN"
        if requests is not None:
            orders = sum(state == "accepted" for _, _, _, state in requests)
            accepted += orders
            duplicates += orders > 1
            pending += sum(state == "queued" for _, _, _, state in requests)
    return {
        "total": len(cases),
        "accepted": accepted,
        "duplicates": duplicates,
        "pending": pending,
        "unknown": unknown,
        "missing": missing,
    }


if __name__ == "__main__":
    clean = {name: trial(name) for name in ("direct", "journal")}
    other = {name: trial(name) for name in ("resend", "pending")}
    print("direct + journal", compare(clean))
    print("resend + pending", compare(other))
    print(
        "missing journal ledger",
        compare({**clean, "journal": dict(clean["journal"], requests=None)}),
    )
