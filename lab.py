"""One fictional order per row. Only the observer reads both receiver ledgers."""

import json
import sqlite3
from contextlib import closing
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory

from price_case import Approval, B, PriceShop, timeout
from proposal import execute
from recovery import ORDER, Shop, database, run
from shipping import dispatch, prepare_ledger


def read_rows(path, sql):
    if not path.is_file():
        return None
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute(sql).fetchall()


def observe(root):
    # Reopen the files after the workflow stops. Never feed counts into a retry.
    orders = read_rows(
        root / "shop.sqlite",
        "SELECT id, operation, payload, state FROM requests ORDER BY id",
    )
    shipments = read_rows(
        root / "shipping.sqlite",
        "SELECT id, operation, payload, receipt FROM shipments ORDER BY id",
    )
    return {"requests": orders, "shipments": shipments}


def purchase(root, case):
    shop = Shop(root)
    if case in ("direct", "stop", "resend"):
        try:
            shop.submit(ORDER, "none" if case == "direct" else "lost_ack")
            return ["CONFIRMED"]
        except TimeoutError:
            if case == "stop":
                return ["UNKNOWN"]
            Shop(root).submit(ORDER)  # Deliberately unsafe comparison.
            return ["UNKNOWN", "RESENT"]

    if case in ("pending", "rejected", "expired"):
        priced = PriceShop(root)
        timeout(priced, "late")
        events = ["UNKNOWN"]
        if case != "pending":
            priced.reject_pending()
            events.append("REJECTED")
        tick = 2 if case == "expired" else 1
        for _ in range(2):
            state, _ = PriceShop(root).commit_replacement(
                B, lambda: Approval(B, 2), lambda: tick
            )
            events.append(state)
        return events

    if case == "journal":
        return [
            run(root, Shop(root), ORDER, ORDER, fault)[0]
            for fault in ("lost_ack", "none")
        ]

    proposal = dict(tool="place_order", **asdict(ORDER))
    if case == "changed":
        proposal["quantity"] += 1
    status, _ = execute(root, proposal, ORDER, "lost_ack")
    events = [status]
    if status != "UNKNOWN":
        return events
    state, receipt = execute(root, proposal, ORDER)
    events.append(state)
    if state != "CONFIRMED":
        return events
    # A separate, simulated dispatcher's decision. The tool proposal cannot supply it.
    permission = None if case == "no shipping grant" else replace(ORDER)
    for fault in ("lost_ack", "none"):
        result, _ = dispatch(root, ORDER, receipt, permission, fault)
        events.append(result)
        if result != "UNKNOWN":
            break
    return events


CASES = (
    "direct",
    "stop",
    "resend",
    "journal",
    "pending",
    "rejected",
    "expired",
    "changed",
    "no shipping grant",
    "two lost replies",
)


def trial(case):
    if case not in CASES:
        raise ValueError("unknown exercise")
    with TemporaryDirectory() as work:
        root = Path(work)
        # A fresh trial starts with an observable empty shipping ledger.
        # The observer must never manufacture one after the fact.
        with database(root / "shipping.sqlite") as db:
            prepare_ledger(db)
        history = purchase(root, case)
        return {"case": case, "history": history, **observe(root)}


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--case", choices=CASES, help="show both ledgers for one fresh run"
    )
    args = parser.parse_args()
    if args.case:
        print(json.dumps(trial(args.case), indent=2))
        return
    print(f"{'case':18} {'observations':46} sends orders shipments")
    for case in CASES:
        row = trial(case)
        requests, shipments = row["requests"], row["shipments"]
        sends = len(requests) if requests is not None else "?"
        accepted = (
            sum(r[3] == "accepted" for r in requests) if requests is not None else "?"
        )
        shipped = len(shipments) if shipments is not None else "?"
        print(
            f"{case:18} {' > '.join(row['history']):46} "
            f"{sends:>5} {accepted:>6} {shipped:>9}"
        )


if __name__ == "__main__":
    main()
