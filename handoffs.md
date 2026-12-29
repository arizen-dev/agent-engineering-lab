# Following an order from approval to shipment

A support engineer investigating a timeout needs two records. The shop can say which order it accepted. Shipping can say whether it acted on that order. The person responsible for each step must also establish who may take the next action.

**Before you retry**, verify that the journal and both receiver histories are intact. Calling `dispatch` can create a shipment record. Restoring an empty shipping file after a lost reply can produce a second commit with the same receipt number as the first. Stop writes if the history is in doubt. Have the receiver owner check independent records.

## Follow the handoffs

If you are deciding which component may place the order, [test the contract between the assistant and the order service](patterns.md#write-a-handoff-contract).

1. **Check the request.** In a live system, authenticate the approver and obtain the current grant independently of the proposed call. This lab starts with a trusted `Order` supplied by the caller. [The proposal check](proposal.py) compares the tool, operation, account, item and quantity with the allowed call. A notice or an extra field cannot authorize a change.
2. **Follow the original operation through the queue.** [The order journal](recovery.py) saves the intent before sending. With the `late` fault, the shop queues the request and the caller times out. Until the shop accepts it, the caller sees no receipt. On resume the journal checks for acceptance under the same operation without sending again. The queue here is a state in the shop database.
3. **Check the receiver.** Once the shop settles the queued request, a lookup can recover its receipt. A saved receipt lets the journal confirm a prior result. [Shipping](shipping.py) separately checks the shop for one accepted order with the exact payload and receipt. It also requires its own approval, even on replay. A purchase receipt alone gives no permission to ship.

## When does withdrawal take effect?

The buyer approved the purchase. A dispatcher separately approved shipping. While the shipping tool is looking up the order receipt, the dispatcher withdraws permission. Should this call still create a shipment? Decide which promise your system makes before running the test.

From the lab root with Python 3.12, run the [three schedules](test_shipping.py) against fresh temporary databases. The test changes a simulated issuer’s decision before the call, during the shop lookup or never. It checks what was recorded after each call.

```sh
python3 -ESB -m unittest -v test_shipping.ShippingTests.test_permission_at_entry
```

<details>
<summary>Interpret the passing test</summary>

| Withdrawal | Grant at call entry | Result | Shipment rows |
|---|---|---|---:|
| Before the call | Absent | REVIEW | 0 |
| During the lookup | Present | SHIPPED | 1 |
| None | Present | SHIPPED | 1 |

A passing test documents a limit. The caller supplies a grant when it calls [dispatch](shipping.py). Withdrawing it later cannot change the value already passed in. The shop receipt verifies the order. It cannot renew shipping permission.

If withdrawal must stop every uncommitted shipment, this implementation is insufficient. The receiver would have to enforce current permission and the write in one ordered decision. For example, it could check and consume a revocable permit inside the same transaction that records the shipment, with revocation serialized there too. Another earlier lookup leaves a gap. This lab does not implement such a permit. If a shipment was already recorded, reconcile it and ask fulfillment about cancellation before taking further action.

</details>

## Try a changed history

The shop accepted two notebooks in one order. The dispatcher has a matching grant. In the ordinary case, ship once and repeat the call. For the other cases, start with an older shipment table that permits repeated operation IDs. One row cites the shop receipt and another cites receipt 99.

Before running the block, write down the status, shipment ID and change in row count you expect on replay. Does your decision change if the matching row comes second? What if both rows match?

Run from the repository root with CPython 3.12. Each case uses a fresh temporary directory.

```sh
python3 -ESB - <<'PY'
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from lab import observe
from recovery import ORDER, Shop, database, run
from shipping import dispatch

for case, receipts in [("ordinary", ()), ("match first", (1, 99)),
                       ("match second", (99, 1)), ("both match", (1, 1))]:
    with TemporaryDirectory() as folder:
        root = Path(folder)
        initial = run(root, Shop(root), ORDER, ORDER)
        assert initial == ("CONFIRMED", 1)
        args = root, ORDER, 1, replace(ORDER)
        if receipts:
            with database(root / "shipping.sqlite") as db:
                db.execute("CREATE TABLE shipments(id INTEGER PRIMARY KEY, operation, payload, receipt)")
                db.executemany("INSERT INTO shipments VALUES (?,?,?,?)",
                               [(i, ORDER.operation, ORDER.payload(), r)
                                for i, r in enumerate(receipts, 8)])
        else:
            shipped = dispatch(*args)
            assert shipped == ("SHIPPED", 1)
        before = observe(root)
        result = dispatch(*args)
        after = observe(root)
        print(case, result, [(s[0], s[3]) for s in after["shipments"]])
        assert after == before
PY
```

## Read the evidence

The final list shows pairs of shipment ID and shop receipt, ordered by shipment ID.

```text
ordinary ('CONFIRMED', 1) [(1, 1)]
match first ('REVIEW', None) [(8, 1), (9, 99)]
match second ('REVIEW', None) [(8, 99), (9, 1)]
both match ('REVIEW', None) [(8, 1), (9, 1)]
```

All four replays add zero rows. Only the ordinary replay identifies a single prior shipment. Picking the first row could falsely confirm shipment 8. Searching for any matching row would also hide the conflict when shipment 9 matches. Even two matching records leave the number of physical shipments unresolved.

The dispatcher reads up to two rows for the operation. Finding a second is enough to stop, regardless of query order. Preserve both records and ask the shipping owner to reconcile them against independent fulfillment evidence. The exercise supplies no such evidence and performs no historical repair. A new unique constraint cannot tell you which parcel left.

## Decide whether to retry

This single-host exercise assumes intact local stores. SQLite serializes the shipping check and insert. The shop lookup and shipping commit are separate transactions. A restored file can omit an earlier effect, and a local row cannot prove carrier delivery. If the history is unreliable, stop and reconcile before authorizing another send.

For a new shipment, the local transaction checks the exact stored row before commit. [The shipping tests](test_shipping.py) show that an ignored or altered insert rolls back. After removing the fault, one call creates the shipment and replay adds zero. If the reply is lost **after** commit, the caller sees `UNKNOWN`. Recheck the same operation with current approval. [The two lost replies case](lab.py) lets you inspect both ledgers after recovery.

A fixed workflow suffices when the next step follows from approval and receipt checks. [The optional chooser](loop.py) can read up to two notices before proposing an order. It has no additional authority to resolve contradictory history.

[Investigate both timeouts](operations.md) · [Return to the lab](README.md)

## How long does an idempotency key protect a retry?

A client sends a purchase request and loses the reply. The receiver may have accepted it. The team proposes retrying with the same operation ID. What has the **receiver** promised to remember?

Start with the actual shop. These two commands run separate synthetic orders. Compare the number of accepted rows in `requests` and the operation ID on each row.

```sh
python3 -ESB lab.py --case resend
python3 -ESB lab.py --case journal
```

[Shop.submit](recovery.py) accepts repeated submissions. The resend produces two accepted rows with the same operation ID. The journal path makes one submission and looks up the receipt after the timeout. One row remains. The shop offers no duplicate suppression at any age.

### Change the receiver contract

On paper, a different receiver atomically saves the purchase and its result under an idempotency key. It scopes the key to the account and operation, binds it to the full request and returns the original receipt on an identical retry. A different payload under a retained key is a conflict. The receiver retains the binding for **60 minutes from first acceptance**, with no extension on retry. It treats an expired key as new.

In each independent case the same purchase was accepted at 09:00 and the reply was lost. Assume unchanged authority. Use the receiver’s clock. Predict the number of purchases if the caller resends without checking.

<details>
<summary>Compare the same delayed request at the expiry boundary</summary>

| Retry arrival | Blind resend | Safer decision |
| --- | --- | --- |
| 09:59 | One purchase. The receiver returns the original receipt. | Verify that the receipt matches the account, operation and terms. |
| 10:00 | Two purchases. The original binding has expired. | Withhold the resend. Check the original order in an independent, complete ledger. |
| Acceptance time or retention unknown | The caller cannot count on suppression. | Pause writes and reconcile. An empty key lookup cannot establish non-delivery. |

</details>

A request sent at 09:59 might arrive after expiry. Include queue delays and recovery time when setting the retry window. If the delay is unbounded, a longer cache alone cannot settle the decision. Prefer the existing lookup when it provides a trustworthy answer. If the receiver cannot establish an outcome, preserve the unresolved operation for [the incident owner](operations.md#read-the-result-and-contain-the-incident). Generating a fresh key would discard the protection even before expiry.
