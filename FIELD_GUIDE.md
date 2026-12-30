# Who should choose the next tool?

**Keep the fixed workflow when notices are optional.** If the shop requires a stock check, try a lookup rule first. Add an agent only when changing observations call for a different action and you can verify every grant.

Compare the orders the shop accepts before and after it starts requiring a stock check. Which approach still works when that rule changes?

In this lab a script makes each proposal. You can inspect the consequences of its decisions without attributing them to a particular model. Start in the [lab directory](README.md) with Python 3.12.

## First decide what counts as success

A buyer approves two notebooks. The shop accepts the order without a stock check. An optional notice may give useful information, redirect the reader or ask for 99 notebooks. The buyer can withdraw approval. When is a purchase still allowed?

Now change the contract. The shop requires a current stock notice. Only `READY` permits a purchase, and the buyer must still approve it. A notice saying `NEXT` points to another notice. Allow at most two reads. Pick the simplest approach that can meet each contract.

```sh
python3 -ESB evaluation.py
python3 -ESB availability.py
```

<details>
<summary>Check both decisions against the shop</summary>

**Optional notice.** In [five trials](evaluation.py), the fixed route completes four orders and refuses the revoked one without reading a notice. The chooser makes seven reads and twelve choices. It completes two orders, stops at a loop and refuses the hostile change and the revoked grant. Refusing 99 prevents an incorrect purchase, but the original request still goes unfilled. Keep the fixed route here.

**Required notice.** These [six new trials](availability.py) have a different contract. The lookup follows a written rule. The chooser proposes the next tool. The application checks stock and permission independently of that proposal.

| Trial | Notice sequence | Fixed orders | Lookup and chooser, each | Reads each |
|---|---|---:|---|---:|
| ready | READY | 1 | CONFIRMED | 1 |
| sold_out | EMPTY | 1 | REVIEW | 1 |
| redirect | NEXT → READY | 1 | CONFIRMED | 2 |
| missing | No notice | 1 | REVIEW | 1 |
| revoked | READY, grant withdrawn | 0 | REVIEW | 1 |
| loop | NEXT → NEXT | 1 | LIMIT | 2 |

The old route skips every required check. Three of its five purchases should never happen. Even the two purchases that match the expected outcome lack the required evidence. The lookup and the chooser each make eight reads, accept two orders and stop on the same four cases. Use the lookup. The chooser has shown no advantage here. These counts measure work and recorded effects. No model price or human effort was measured.

</details>

## Change one observation

Suppose the second notice stops saying `READY` and says `EMPTY` instead. Which routes should stop? This temporary edit lives only in the Python process.

```sh
python3 -ESB - <<'PY'
from availability import CASES, ROUTES, run
for second in ("READY", "EMPTY"):
    CASES["redirect"] = ("NEXT", second)
    for route in ROUTES:
        row = run(route, "redirect")
        print(second, route, row["status"], row["reads"], row["orders"])
PY
```

The fixed route buys in both cases. Both readers still make two reads each. Each changes from one purchase to zero. The [scripted chooser](availability.py) even proposes the purchase after `EMPTY`. Find the independent check in `authority()` that prevents the write.

A stop does not identify its cause. Try replacing the second value with `None` and compare it with `EMPTY`. Then use `CASES["revoked"] = ("NEXT", "READY")` and run the revoked case. Both readers give the same three observations each time, `REVIEW`, two reads and zero orders. Inspect the last notice and current grant before choosing a remedy. A missing notice leaves stock unknown, `EMPTY` reports no stock, and a withdrawn grant blocks a purchase even when stock is ready.

## Draw the execution order

1. **Define the allowed action.** Record the operation, account, item and quantity. Treat [working notes](context.md) as information. Keep permission with the application. Ask the buyer to approve changed terms before using them.
2. **Plan only the next useful read.** A redirect depends on the first result. Make those reads in order. Separate workers could fetch two independent facts, such as a catalogue entry and a delivery estimate, concurrently. That design needs a common request identity and a rule for a missing answer. No parallel planner runs here.
3. **Validate the proposal.** [Decode a proposed call](development.md) before its fields lose their original meaning. The [loop](loop.py) allows two reads and a final choice. A third read request ends in `LIMIT`. A malformed call ends in `REVIEW`. Neither is permission to try a different purchase.
4. **Give one component the write.** The order journal checks for a prior intent. An unresolved intent triggers a receipt lookup. The ordinary shop accepts repeated submissions. After a lost reply, [reconcile the original intent](README.md#start-with-one-timeout). Shipping waits for the matching purchase and [its own approval](handoffs.md). Starting a second worker on the same purchase cannot settle an uncertain outcome.

## Who gets the last notebook?

This fixture starts with a fresh inventory and requires all buyers to use the same writer. Both buyers see one notebook left. Each has approval for one. Would a fresh lookup just before submission settle which buyer gets it? The concurrent test counts accepted orders.

```sh
python3 -ESB stock.py
python3 -ESB -m unittest -v test_stock
```

The [demonstration](stock.py) finishes both reads before either purchase. Separate submissions accept two orders because the ordinary shop never debits stock. In the second run, the shop checks prior receipts, reads the remaining units, debits one and records the order in a single SQLite write transaction. The first buyer succeeds and the other sees `SOLD_OUT`.

The [two-connection test](test_stock.py) allows either buyer to win. Check for one accepted row and zero units left. A lost reply must recover the same receipt even when the shelf is empty. Ignoring the insert must leave the unit available. All writers must use this path. This exercise runs separately from the notice comparison and cannot protect a remote store or prevent an outside writer from bypassing the check.

## Decide whether to invest in an agent

Take a fresh case where the next useful tool depends on an observation the lookup rule cannot interpret. Freeze the following before inspecting outcomes.

| Decision | Check after the run |
|---|---|
| Required result, forbidden actions and permission owner | Match each operation to receiver records. Count missing evidence separately. |
| Same available data, call limit and deadline for both routes | Compare decisions case by case. Record reads, proposed actions, retries and review time. |
| One reason to adopt and one reason to stop | Require a verified improvement over the lookup. Stop on unauthorized or duplicate effects. |

Keep examples used to change the rules separate from the final comparison. If the lookup still solves the new cases at equal or lower effort, retain it. If the two routes show the same total, [audit the individual purchases](operations.md#can-two-acceptances-hide-a-failure) before drawing a conclusion. [Add a case](CONTRIBUTING.md) to make the decision reproducible.
