# When the order and shipping replies both go missing

The shop times out. A lookup later confirms the order. Shipping then times out on the same purchase. Support sees `UNKNOWN` again, and the customer wants to know whether a parcel is on its way.

## Incident exercise

You are on call. Decide which writes to pause, which records to request and what you can tell the customer now. A colleague suggests restoring yesterday’s build and resending the order. What could that change, and what would remain unresolved?

Compare three responses to a lost reply. One caller stops, one resends the order, and one checks both receivers after two lost replies. Predict which operations will have duplicate effects and which will end with the literal status `UNKNOWN`.

## Measure the local runs

Run from the source root with CPython 3.12. [Each trial](lab.py) creates fresh SQLite files and uses the same fictional operation ID. Count each **trial and operation together** once. The denominator is three attempted purchases, including the one whose caller stops. A duplicate means more than one accepted order or more than one shipment for that purchase. One order followed by one shipment is normal.

```sh
python3 -ESB - <<'PY'
from lab import trial
from recovery import ORDER

cases = ("stop", "resend", "two lost replies")
duplicates = ever_unknown = final_unknown = 0
for case in cases:
    row = trial(case)
    orders = sum(op == ORDER.operation and state == "accepted"
                 for _, op, _, state in row["requests"])
    shipments = sum(op == ORDER.operation for _, op, _, _ in row["shipments"])
    history = row["history"]
    duplicates += orders > 1 or shipments > 1
    ever_unknown += "UNKNOWN" in history
    final_unknown += history[-1] == "UNKNOWN"
    print(case, orders, shipments, history)
for label, count in (("duplicate", duplicates), ("ever unknown", ever_unknown),
                     ("final unknown", final_unknown)):
    print(label, count, "/", len(cases))
PY
```

## Read the result and contain the incident

All three callers saw uncertainty (3/3). Only `stop` ended in `UNKNOWN` (1/3), although the shop accepted one order. Only `resend` duplicated an effect (1/3), with two orders and no shipments. Its last status, `RESENT`, describes an attempt. A dashboard counting only final unknowns would miss that incident.

In `two lost replies`, the history is `UNKNOWN → CONFIRMED → UNKNOWN → CONFIRMED`. The observer finds one accepted order and one shipment record. The two unknowns belong to different steps of the same purchase. Only the lab observer sees both files. These deliberately selected cases give no estimate of production frequency.

For a live incident, use the following procedure with authorized receiver access. If the journal or either receiver has been restored from backup, establish continuity with independent records before trusting repeat lookups or allowing another write.

1. **Contain.** Pause automatic resends and further dispatch for the affected operation. Keep read-only reconciliation available. Only after verifying a single matching acceptance against the approved terms in intact shop records can you tell support, “The order is confirmed. We’re checking shipping.” Otherwise say, “We’re checking the order. Please don’t reorder.” Neither statement promises delivery. A timeout alone cannot distinguish a dropped request from a queued or accepted one.
2. **Reconcile.** Match the original operation and approved terms to the shop receipt. Ask shipping for every matching record and check the linked order receipt. One exact shipment settles the local record. For missing or contradictory history, preserve the evidence and escalate to the receiver owner. [Work through conflicting shipments](handoffs.md). A new send requires proof of non-delivery and current independent authority.
3. **Recover.** If the new build introduced blind retries, disable that path or restore the last verified build. Keep the original operation IDs and journals. A rollback cannot cancel a purchase or recall a parcel. The fulfillment owner must verify any cancellation or correction separately. Check an unaffected order and replay the failure without adding an effect before resuming.

## Decide whether to widen a rollout

These are production checks to arrange before exposure. The SQLite exercises supply neither production telemetry nor a live model.

- **Trace the handoff.** Link attempts by a scoped, opaque operation ID. Record the step, attempt time, build, policy and approval references, result and restricted receiver reference. Keep credentials, raw notices and customer payloads out of routine logs. Limit access and retention. Track the age of unresolved cases until reconciliation, including resends whose outcome is still open.
- **Compare like work.** Keep retries and variations of one incident in the same evaluation split. Develop on known failures and reserve unseen incidents for release review. Compare the fixed workflow and chooser on the same allowed tasks. [The scripted comparison](evaluation.py) counts reads, choices and orders. A correct refusal can lower the order count. Grade required actions and prohibited effects separately.
- **Price the result.** Add billed calls, retries, human investigation and corrections across all eligible operations. Divide by verified successful purchases, counting each once. Report missing bills and leave the ratio undefined if none succeeded. Scripted choices have no measured model price.
- **Limit exposure.** Start with a small cohort and retain the fixed workflow as a control. Agree on a reconciliation window, review capacity and cost ceiling in advance. Stop the affected path on a confirmed duplicate or unauthorized write. Hold expansion while outcomes or costs remain unresolved. Widen only after the window closes, the checks pass and staff can handle the remaining load.

## Can two acceptances hide a failure?

Each shift handled two separate purchase requests. Each buyer wanted one order. Both shifts report two accepted orders, and no caller ends with an `UNKNOWN` status. Can you close both shifts? Name the record you would ask the shop for.

From the lab directory, run the comparison below. Each trial uses fresh temporary databases. Compare `direct` and `journal` on the first shift with `resend` and `pending` on the second. Then suppose the shop’s record for `journal` is unavailable. What can you still confirm?

```sh
python3 -ESB audit.py
```

<details>
<summary>Compare the distribution before closing a shift</summary>

| Pair of trials | Recorded orders per trial | Trials with duplicates | Queued requests | Trials with missing evidence |
|---|---|---:|---:|---:|
| Direct, journal | 1 and 1 | 0 | 0 | 0 |
| Resend, pending | 2 and 0 | 1 | 1 | 0 |
| Direct, journal file unavailable | 1 and unknown | 0 observed | 0 observed | 1 |

Match the shop’s records to each purchase request. The first shift has one acceptance for each request. On the second, the shop accepted one request twice and the other is still queued. Reconcile the duplicate with the shop. Hold any replacement while the queued request can still go through.

If the shop’s record for `journal` is missing, keep both requests in the count. You can confirm one purchase. The other remains unresolved, even if the caller reported success.

The [audit](audit.py) counts purchases only. The audit flags a trial once if the request ledger is unavailable or the caller history is missing or empty. An observed empty list of requests is valid after a refusal. [Hide a file and restore it](test_audit.py) to test the observer itself. In the lab summary, a question mark means the ledger was unavailable. A missing file appears as `null` in the detailed capture. A replacement file that merely looks empty needs independent history to detect.

</details>

[Choose the workflow](FIELD_GUIDE.md) · [Return to the lab](README.md)
