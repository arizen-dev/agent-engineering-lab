"""One synthetic price change. Run python3 -ESB price_case.py."""

from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory

from recovery import Order, Shop, database


@dataclass(frozen=True)
class Purchase(Order):
    cents: int


@dataclass(frozen=True)
class Approval:
    terms: Purchase
    expires: int  # exclusive synthetic clock tick


A = Purchase("A", "demo-shopper", "notebook", 1, 4000)
B = replace(A, operation="B", cents=4500)
OLD = Approval(A, 1)


def lookup(shop):
    """Receipt reads have independent permission even after OLD expires."""
    receipts = shop.receipts(A.operation)
    if not receipts:
        return "UNRESOLVED", None
    if len(receipts) != 1 or receipts[0][1] != A.payload():
        return "REVIEW", None
    return "SETTLED", receipts[0]


class PriceShop(Shop):
    def reject_pending(self):
        """Simulate a definitive receiver rejection. Only queued A can transition."""
        with database(self.path) as db:
            db.execute(
                "UPDATE requests SET state='failed' WHERE operation=? "
                "AND payload=? AND state='queued'",
                (A.operation, A.payload()),
            )

    def commit_replacement(self, order, current_approval, clock):
        # Serialize terminal-state proof, duplicate prevention and the new write.
        with database(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            original = db.execute(
                "SELECT payload,state FROM requests WHERE operation=?", (A.operation,)
            ).fetchall()
            if original != [(A.payload(), "failed")]:
                return "BLOCKED", None
            if (
                order.payload() != B.payload()
                or db.execute(
                    "SELECT 1 FROM requests WHERE operation=?", (B.operation,)
                ).fetchone()
            ):
                return "BLOCKED", None
            approval = current_approval()
            if (
                approval is None
                or approval.terms.payload() != B.payload()
                or clock() >= approval.expires
            ):
                return "BLOCKED", None
            receipt = db.execute(
                "INSERT INTO requests(operation,payload,state) VALUES (?,?,'accepted')",
                (B.operation, B.payload()),
            ).lastrowid
        return "COMMITTED", receipt


def timeout(shop, fault):
    # A was authorized at tick 0. Recovery starts at tick 1.
    try:
        shop.submit(OLD.terms, fault)
    except TimeoutError:
        return
    raise AssertionError("expected timeout")


def demonstrate(fault):
    with TemporaryDirectory() as folder:
        shop = PriceShop(Path(folder))
        timeout(shop, fault)
        print("A at $40, write approval expired:", lookup(shop))
        print(
            "Attempt B while A may have settled:",
            shop.commit_replacement(B, lambda: Approval(B, 2), lambda: 1),
        )
        if fault == "late":
            shop.reject_pending()
            print(
                "A rejected, B approval expired at commit:",
                shop.commit_replacement(B, lambda: Approval(B, 2), lambda: 2),
            )
            print(
                "A rejected, B freshly approved at $45:",
                shop.commit_replacement(B, lambda: Approval(B, 4), lambda: 3),
            )
        print("Submissions, accepted:", shop.counts())


if __name__ == "__main__":
    demonstrate("lost_ack")
    demonstrate("late")
