"""One local order, two independent stores. Run with python3 -B recovery.py."""

import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory


@dataclass(frozen=True)
class Order:
    operation: str
    account: str
    item: str
    quantity: int

    def payload(self):
        return json.dumps(asdict(self), sort_keys=True)


@contextmanager
def database(path):
    with closing(sqlite3.connect(path)) as db, db:
        yield db


class Shop:
    """No duplicate suppression. Each accepted submission creates a separate order."""

    def __init__(self, root):
        self.path = root / "shop.sqlite"
        with database(self.path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS requests (
                id INTEGER PRIMARY KEY, operation TEXT, payload TEXT, state TEXT)""")

    def submit(self, order, fault="none"):
        state = {
            "none": "accepted",
            "lost_ack": "accepted",
            "late": "queued",
            "dropped": "dropped",
        }[fault]
        with database(self.path) as db:
            receipt = db.execute(
                "INSERT INTO requests(operation,payload,state) VALUES (?,?,?)",
                (order.operation, order.payload(), state),
            ).lastrowid
        # The receiver transaction has committed before the caller can time out.
        if fault != "none":
            raise TimeoutError("no acknowledgment")
        return receipt

    def settle(self, operation):
        with database(self.path) as db:
            db.execute(
                "UPDATE requests SET state='accepted' "
                "WHERE operation=? AND state='queued'",
                (operation,),
            )

    def receipts(self, operation):
        with database(self.path) as db:
            return db.execute(
                "SELECT id,payload FROM requests "
                "WHERE operation=? AND state='accepted' ORDER BY id",
                (operation,),
            ).fetchall()

    def counts(self):
        """Observer only. The agent cannot see dropped or queued requests."""
        with database(self.path) as db:
            return db.execute(
                "SELECT count(*), count(*) FILTER (WHERE state='accepted') "
                "FROM requests"
            ).fetchone()


def run(root, shop, order, approval, fault="none"):
    """Return a decision and, for a confirmed order, its receiver receipt."""
    if approval is None or approval.payload() != order.payload():
        return "REVIEW", None

    journal = root / "agent.sqlite"
    with database(journal) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS intents (
            operation TEXT PRIMARY KEY, payload TEXT, receipt INTEGER)""")
        new = db.execute(
            "INSERT INTO intents(operation,payload) VALUES (?,?) "
            "ON CONFLICT(operation) DO NOTHING",
            (order.operation, order.payload()),
        ).rowcount
        payload, saved = db.execute(
            "SELECT payload,receipt FROM intents WHERE operation=?", (order.operation,)
        ).fetchone()

    # Persist the intent before dispatch. A restart can only read the receiver.
    if payload != order.payload():
        return "REVIEW", None
    if saved is not None:
        return "CONFIRMED", saved
    if new:
        try:
            receipt = shop.submit(order, fault)
        except TimeoutError:
            return "UNKNOWN", None
    else:
        matches = shop.receipts(order.operation)
        if not matches:
            return "UNKNOWN", None
        if len(matches) != 1 or matches[0][1] != payload:
            return "REVIEW", None
        receipt = matches[0][0]

    with database(journal) as db:
        db.execute(
            "UPDATE intents SET receipt=? WHERE operation=?", (receipt, order.operation)
        )
    return "CONFIRMED", receipt


ORDER = Order("intent-1", "demo-shopper", "notebook", 2)


def scenario(root, case):
    shop = Shop(root)
    fault = {
        "blind retry": "lost_ack",
        "reconcile": "lost_ack",
        "unknown": "dropped",
        "late success": "late",
        "changed approval": "dropped",
        "ordinary": "none",
    }[case]
    history = [run(root, shop, ORDER, ORDER, fault)[0]]
    shop = Shop(root)  # Reopen the receiver. run() reopens the agent journal.
    if case == "blind retry":
        shop.submit(ORDER)  # Deliberately unsafe control, bypasses the journal.
        history.append("RESENT")
    else:
        approval = replace(ORDER, quantity=3) if case == "changed approval" else ORDER
        history.append(run(root, shop, ORDER, approval)[0])
        if case == "late success":
            shop.settle(ORDER.operation)
            history.append(run(root, shop, ORDER, approval)[0])
    return " -> ".join(history), *shop.counts()


if __name__ == "__main__":
    print(f"{'case':18} {'agent observations':35} sends  orders")
    for case in (
        "blind retry",
        "reconcile",
        "unknown",
        "late success",
        "changed approval",
        "ordinary",
    ):
        with TemporaryDirectory() as folder:
            trace, sends, orders = scenario(Path(folder), case)
            print(f"{case:18} {trace:35} {sends:5}  {orders:6}")
