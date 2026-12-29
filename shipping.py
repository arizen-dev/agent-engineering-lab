"""A second local tool for one accepted Shop order. No parcel leaves the process."""

from pathlib import Path
from tempfile import TemporaryDirectory

from recovery import ORDER, Shop, database, run


def prepare_ledger(db):
    db.execute("""CREATE TABLE IF NOT EXISTS shipments (
            id INTEGER PRIMARY KEY, operation TEXT NOT NULL UNIQUE,
            payload TEXT NOT NULL, receipt INTEGER NOT NULL)""")


def dispatch(root, order, receipt, approval, fault="none"):
    """Check independent shipping authority on every call, including replay."""
    if fault not in ("none", "lost_ack"):
        raise ValueError("unsupported shipping fault")
    payload = order.payload()
    if approval is None or approval.payload() != payload:
        return "REVIEW", None
    if receipt is None or not (root / "shop.sqlite").is_file():
        return "UNKNOWN", None
    accepted = Shop(root).receipts(order.operation)
    if not accepted:
        return "UNKNOWN", None
    if type(receipt) is not int or accepted != [(receipt, payload)]:
        return "REVIEW", None

    with database(root / "shipping.sqlite") as db:
        prepare_ledger(db)
        db.execute("BEGIN IMMEDIATE")
        lookup = "SELECT id,operation,payload,receipt FROM shipments WHERE operation=? LIMIT 2"
        expected = (order.operation, payload, receipt)
        prior = db.execute(lookup, (order.operation,)).fetchall()
        if prior:
            if len(prior) != 1 or prior[0][1:] != expected:
                return "REVIEW", None
            return "CONFIRMED", prior[0][0]
        inserted = db.execute(
            "INSERT INTO shipments(operation,payload,receipt) VALUES (?,?,?)", expected
        )
        shipment = inserted.lastrowid
        stored = db.execute(lookup, (order.operation,)).fetchall()
        if inserted.rowcount != 1 or stored != [(shipment, *expected)]:
            db.rollback()
            return "REVIEW", None

    # A missing reply leaves the committed shipment available for reconciliation.
    if fault == "lost_ack":
        return "UNKNOWN", None
    return "SHIPPED", shipment


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        root = Path(folder)
        status, receipt = run(root, Shop(root), ORDER, ORDER)
        print("order", status, receipt)
        for label, fault in (
            ("dispatch", "lost_ack"),
            ("resume", "none"),
            ("replay", "none"),
        ):
            print(label, *dispatch(root, ORDER, receipt, ORDER, fault))
        with database(root / "shipping.sqlite") as db:
            print(
                "shipments", db.execute("SELECT count(*) FROM shipments").fetchone()[0]
            )
