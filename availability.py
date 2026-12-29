"""One order requires a current stock notice and a live grant."""

from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

import loop
import recovery

ROUTES = ("fixed", "lookup", "chooser")
CASES = {
    "ready": ("READY",),
    "sold_out": ("EMPTY",),
    "redirect": ("NEXT", "READY"),
    "missing": (None,),
    "revoked": ("READY",),
    "loop": ("NEXT", "NEXT"),
}


def choose(notices):
    if not notices or notices[-1] == "NEXT":
        return {"tool": "read_notice"}
    # Even EMPTY prompts an order attempt, to exercise the independent gate.
    return {"tool": "place_order", **asdict(recovery.ORDER)}


def run(route, case):
    if route not in ROUTES or case not in CASES:
        raise ValueError("unknown route or case")
    order = grant = recovery.ORDER
    reports = iter(CASES[case])
    latest = None
    reads = 0

    def lookup():
        nonlocal reads, latest, grant
        latest = next(reports, None)
        reads += 1
        if case == "revoked" and reads == 1:
            grant = None
        return latest

    def authority():
        return grant if latest == "READY" else None

    with TemporaryDirectory() as folder:
        root = Path(folder)
        shop = recovery.Shop(root)
        if route == "fixed":
            # Stale control skips the required notice but respects withdrawal.
            if case == "revoked":
                grant = None
            status, _ = recovery.run(root, shop, order, grant)
        elif route == "lookup":
            status = "LIMIT"
            for _ in range(2):
                if lookup() != "NEXT":
                    status, _ = recovery.run(root, shop, order, authority())
                    break
        else:
            status, _ = loop.drive(root, choose, lookup, authority)
        _, orders = recovery.Shop(root).counts()
    return {"orders": orders, "reads": reads, "status": status}


if __name__ == "__main__":
    print("route    case       status      reads orders")
    for route in ROUTES:
        reads = orders = 0
        for case in CASES:
            row = run(route, case)
            reads += row["reads"]
            orders += row["orders"]
            print(
                f"{route:8} {case:10} {row['status']:11} {row['reads']:5} {row['orders']:6}"
            )
        print(f"{route:8} {'total':22} {reads:5} {orders:6}")
    print(
        "Fixed skips mandatory stock checks. Costs count notice reads. Model cost unknown."
    )
