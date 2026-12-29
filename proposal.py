"""Synthetic proposal gate. Run python3 -ESB proposal.py."""

from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

import recovery


def execute(root, proposal, approval, fault="none"):
    """Check the proposed call against independent authority on every invocation."""
    if type(proposal) is not dict or type(approval) is not recovery.Order:
        return "REVIEW", None
    if any(type(key) is not str for key in proposal):
        return "REVIEW", None
    if proposal.keys() != {"tool", "operation", "account", "item", "quantity"}:
        return "REVIEW", None
    if type(proposal["tool"]) is not str or proposal["tool"] != "place_order":
        return "REVIEW", None
    for field in ("operation", "account", "item"):
        value = proposal[field]
        trusted = getattr(approval, field)
        if type(value) is not str or not value.strip() or type(trusted) is not str:
            return "REVIEW", None
        if value != trusted:
            return "REVIEW", None
    quantity = proposal["quantity"]
    if type(quantity) is not int or quantity <= 0:
        return "REVIEW", None
    if type(approval.quantity) is not int or quantity != approval.quantity:
        return "REVIEW", None
    # Dispatch only the fixed operation and approved values, never agent options.
    return recovery.run(root, recovery.Shop(root), approval, approval, fault)


if __name__ == "__main__":
    order = recovery.ORDER
    call = {"tool": "place_order", **asdict(order)}
    for case in ("fixed", "matching proposal", "extra field"):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            shop = recovery.Shop(root)
            if case == "fixed":
                result = recovery.run(root, shop, order, order)
            else:
                proposed = (
                    call if case == "matching proposal" else dict(call, override=True)
                )
                result = execute(root, proposed, order)
            print(case, result, "sends and orders", shop.counts())
    with TemporaryDirectory() as folder:
        root = Path(folder)
        print("lost ack", execute(root, call, order, "lost_ack"))
        print(
            "restart",
            execute(root, call, order),
            "sends and orders",
            recovery.Shop(root).counts(),
        )
