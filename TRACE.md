# Recover one shipment record after a lost reply

A warehouse worker records the size of a dispatch manifest. SQLite commits the measurement, but the reply times out. A replacement worker looks up the receipt. **If the exported lookup names a different shipment, should the team repeat the write?**

Use Python 3.12 with the package installed. Run from an extracted source archive in Bash without automatic exit on error. The fixture measures a small synthetic manifest.

```bash
work=$(mktemp -d)
printf 'shipment,boxes\nS-42,2\n' > "$work/manifest.csv"
run="$work/run"
python -B benchmarks/handoff.py "$work/manifest.csv" "$run" --inject
review() {
  agent-lab handoff "$run" --approval "$run/approval.json" \
    --tariff "$run/tariff.json" --calls "$run/$1.jsonl"
  local code=$?
  echo "$1 exited $code"
  return "$code"
}
review conflict
review missing
review calls
agent-lab audit examples/return.jsonl --budget 2 --html "$work/retry.html"
```

| Trace | What to check |
| --- | --- |
| 01 · Commit | The [receiver](benchmarks/receiver.py) reports `effects=1 receipts=1`. The first call records a timeout. No retry is needed to count writes. |
| 02 · Handoff | The second worker has a separate read grant. `calls=2/2` and `cost=4/4` cover one write and one lookup. A full budget alone says nothing about the returned receipt. |
| 03 · Conflict | `HOLD \| step 2 \| lookup receipt_id mismatch` (exit 1). The altered export quotes another shipment’s receipt. Stop and reconcile it against the closed store. |
| 04 · Missing | `missing lookup receipt_id` leaves the decision inconclusive (exit 2). A lost observation cannot establish a second write. |
| 05 · Recover | Reading the retained original `calls.jsonl` gives `CONFIRMED` (exit 0). Its effect and receipt match the one receiver row. No additional call is dispatched. |

**Contrast with a revoked retry.** The last command audits a separate shipping-label trace. Open `retry.html` and select **Show findings only**. One of two entries remains. Step 2 reused the receipt at the exact revocation time, so the audit holds (exit 1). Clear the filter to see the timeout. A matched receipt cannot renew a grant.

The [injection](benchmarks/handoff.py) changes only the exported lookup receipt. All three reviews use the same policy, costs and database. In a real review obtain an independent original from the same run. Editing a log to match the expected receipt supplies no evidence. This local exercise sends no shipment.
