"""One notebook, two buyers. Only the local shop owns the stock decision."""

from pathlib import Path
from tempfile import TemporaryDirectory

from recovery import Order, Shop, database

BUYERS = (Order("a", "alice", "notebook", 1), Order("b", "bob", "notebook", 1))


def seed(root):
    """Initialize a fresh shop once. Reopening must never replenish sold stock."""
    with database(Shop(root).path) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS stock (
            item TEXT PRIMARY KEY, units INTEGER NOT NULL CHECK(units >= 0))""")
        db.execute("INSERT OR IGNORE INTO stock VALUES ('notebook', 1)")


def buy(root, order, approval, fault="none"):
    if fault not in ("none", "lost_ack"):
        raise ValueError("unsupported fault")
    if (
        type(order) is not Order
        or type(approval) is not Order
        or type(order.quantity) is not int
        or order.quantity <= 0
        or any(
            type(s) is not str or not s.strip()
            for s in (order.operation, order.account, order.item)
        )
        or approval.payload() != order.payload()
    ):
        return "REVIEW", None

    with database(root / "shop.sqlite") as db:
        db.execute("BEGIN IMMEDIATE")
        lookup = "SELECT id,payload,state FROM requests WHERE operation=? LIMIT 2"
        key = (order.operation,)
        payload = order.payload()
        prior = db.execute(lookup, key).fetchall()
        if prior:
            if len(prior) == 1 and prior[0][1:] == (payload, "accepted"):
                return "CONFIRMED", prior[0][0]
            return "REVIEW", None

        item = (order.item,)
        row = db.execute("SELECT units FROM stock WHERE item=?", item).fetchone()
        if row is None or row[0] < order.quantity:
            return "SOLD_OUT", None
        remaining = row[0] - order.quantity
        updated = db.execute(
            "UPDATE stock SET units=? WHERE item=?", (remaining, order.item)
        )
        inserted = db.execute(
            "INSERT INTO requests(operation,payload,state) VALUES (?,?,'accepted')",
            (order.operation, payload),
        )
        receipt = inserted.lastrowid
        if (
            updated.rowcount != 1
            or inserted.rowcount != 1
            or db.execute(lookup, key).fetchall() != [(receipt, payload, "accepted")]
            or db.execute("SELECT units FROM stock WHERE item=?", item).fetchone()
            != (remaining,)
        ):
            db.rollback()
            return "REVIEW", None

    return ("UNKNOWN", None) if fault == "lost_ack" else ("CONFIRMED", receipt)


def demo(root, atomic):
    seed(root)
    shop = Shop(root)
    seen = []
    for order in BUYERS:
        with database(shop.path) as db:
            seen.append(
                db.execute(
                    "SELECT units FROM stock WHERE item=?", (order.item,)
                ).fetchone()[0]
            )
    # Both reads finish before either buyer submits. Shop.submit alone has no stock gate.
    outcomes = []
    for order, units in zip(BUYERS, seen):
        if units >= order.quantity:
            if atomic:
                outcomes.append(buy(root, order, order)[0])
            else:
                shop.submit(order)
                outcomes.append("CONFIRMED")
    return seen, outcomes, shop.counts()[1]


if __name__ == "__main__":
    for atomic in (False, True):
        with TemporaryDirectory() as folder:
            seen, outcomes, accepted = demo(Path(folder), atomic)
            print(
                "atomic" if atomic else "separate",
                "seen",
                seen,
                outcomes,
                "accepted",
                accepted,
            )
