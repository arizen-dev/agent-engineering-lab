# Recover one shipment record after a lost reply

A dispatch tool times out after SQLite saves the size of a shipment manifest. The next worker looks up the receipt and finds a different shipment in the export. **Would another write fix the discrepancy?**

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

## Compare a conversation against a tool policy

Run from the extracted archive with the command installed. Can a worker retry the quote on a later turn if it sends the quantity as text?

```bash
work=$(mktemp -d)
agent-lab trajectory examples/before.jsonl examples/after.jsonl \
  --policy examples/policy.json --html "$work/turns.html"
agent-lab trajectory examples/before.jsonl examples/before.jsonl --policy examples/policy.json
```

Open the new report offline. The [first trace](examples/before.jsonl) makes three calls for five units. The [candidate](examples/after.jsonl) makes four for seven. Four calls meet the [policy](examples/policy.json), but the third quote attempt exceeds the two-attempt allowance. It also changes the operation arguments, sends a string instead of an integer and takes spending past six. The candidate holds (1). Replaying the original as the candidate passes (0).

Supply JSONL with consecutive integer turns starting at 1. Include `calls: []` for an observed turn without dispatches. Align the same conversation by turn number and keep calls in order. A changed turn compares the complete records, including outcomes and argument values. Operation aliases span both files. Raw keys, arguments and tool names stay out of the report.

- Each call has a tool name, operation key, arguments and outcome (`ok`, `timeout` or `error`). The trusted policy lists allowed tools, exact required argument names and types (`string`, `integer`, `boolean`) and fixed nonnegative integer costs. No coercion or extra fields.
- Count every dispatch, including timeouts. Attempts accumulate per tool and operation across turns. Charging a repeated operation or identical tool request above the total cost limit flags a cost loop. Unknown tools hold and contribute no assumed price. These are policy units, not a provider bill.
- The candidate determines the exit. Baseline violations remain visible for comparison. Unequal turn counts give INCONCLUSIVE (2) unless a candidate violation is known. Invalid input also exits 2. An output failure preserves HOLD and otherwise exits 2.

This assumes complete, ordered captures and a separately trusted policy. A passing policy check cannot prove the task succeeded or the caller had authority. Use `audit` for grants and receiver history.

## Audit delegated work

```bash
work=$(mktemp -d)
agent-lab trajectory examples/chain.jsonl examples/hijack.jsonl \
  --policy examples/delegation.json --html "$work/chain.html"
agent-lab trajectory examples/chain.jsonl examples/chain.jsonl --policy examples/delegation.json
```

Open the offline report. Both traces contain three calls. The candidate reports success for two of three items on turn two. On turn three, a tool result directs a publish operation where the plan authorized a read. The handoff returns to the original owner. The two children spend eight units together against four allowed, even though total spend is below twenty. The candidate holds (1). The unchanged control spends exactly four child units and passes (0).

What if the desk assigns the work and nobody picks it up? Keep the handoff and record two idle turns.

```bash
{
  head -n 1 examples/chain.jsonl
  printf '%s\n' '{"turn":2,"calls":[]}' '{"turn":3,"calls":[]}'
} > "$work/idle.jsonl"
agent-lab trajectory examples/chain.jsonl "$work/idle.jsonl" --policy examples/delegation.json
```

The result is `PASS` (0). The one recorded call obeyed the policy. Neither `check` nor `finish` ran in this example. Require a completion record before closing the task. An idle turn is an observation. Omit the last turn entirely and the comparison returns `INCONCLUSIVE` (2).

Freeze the [delegation policy](examples/delegation.json) outside the trace. It names the starting owner, a shared child budget and a tool and expected item count for each operation. Each [call](examples/chain.jsonl) adds a trusted `control` record.

- `instruction_source` records what directed the dispatch. Use `policy` when a tool merely supplied data. Executing instructions from `tool_output` or `retrieved_text` flags a potential hijack even if the tool is generally allowed.
- `actor` identifies the current worker. A non-null `handoff_to` records an actual transfer. This exercise allows a single forward chain. Revisiting any owner, including yourself, holds. Use a different policy for legitimate return paths or parallel workers.
- `completed` counts independently observed results. Fewer than planned with an `ok` outcome flags a masked failure. An explicit error is visible and can still pass this narrow policy. Every chargeable child dispatch counts against the shared cap.

If turn two lacks its `control` record in the baseline, a clean candidate still gives INCONCLUSIVE (2). The same gap in the candidate also gives 2. If the candidate follows a tool’s instructions on turn three, that observed breach gives HOLD (1) even with the gap. A baseline breach alone does not block a corrected candidate.

The checker trusts the recorded attribution, item counts and handoffs. It cannot infer intent from prose, detect an omitted call or verify that a tool really produced the advertised results.
