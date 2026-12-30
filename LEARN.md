# What happened after the timeout?

The receiver stored a file size, but the reply never arrived. Would another call record it twice? Compare the caller’s log with the SQLite records for a file in this checkout.

Start in the source root on Linux with Python 3.12. Keep one shell open and run commands individually. Deliberate holds exit 1 and incomplete evidence exits 2. Turn off automatic exit on error. Use a new private directory for each run. Keep the records together.

## Level 1 Basic

The [local receiver](benchmarks/receiver.py) saves the byte count, drops the first reply and handles a retry. Can the caller tell how many times it wrote?

```sh
export PYTHONPATH="$PWD/src"
work=$(mktemp -d)
python3 -B benchmarks/receiver.py recovery.py "$work/clean" --close
python3 -B -m agent_lab.cli audit "$work/clean/calls.jsonl" --budget 2
python3 -B -m agent_lab.cli audit "$work/clean/calls.jsonl" --budget 2 \
  --history "$work/clean/history.jsonl" --receiver "$work/clean/receiver.sqlite"
```

<details>
<summary>Compare the two views</summary>

The caller shows two attempts and one receipt. The first outcome is unknown, so the first audit gives `INCONCLUSIVE`. The receiver reports one committed effect for the same operation and file revision. With a complete export matched to the closed database the audit gives `PASS`. Both commands inspect records. Neither repeats the action or authorizes another write.

</details>

```text
caller    attempt 1 ---------> receiver commits a measurement
             X lost reply       |
          attempt 2 ---------> returns the existing receipt
             |                  |
             v                  v
          calls.jsonl       history.jsonl
             |                  |
             +----> audit <-----+
```

### Does one recorded effect settle the count?

Run the same example in a separate directory, this time without `--close`. Compare the receiver checks before deciding whether to close the incident.

```sh
python3 -B benchmarks/receiver.py recovery.py "$work/open"
python3 -B -m agent_lab.cli audit "$work/open/calls.jsonl" --budget 2 \
  --history "$work/open/history.jsonl" --receiver "$work/open/receiver.sqlite"
```

Both receivers show one effect. The open receiver can still accept writes, so its audit returns `INCONCLUSIVE` (2). The closed receiver in `$work/clean` returns `PASS` (0) because the complete history matches the final records. For a live incident, get that evidence from the original receiver before deciding whether to retry.

## Level 2 Read two protocol formats

The same local tool can leave different traces. A request identifier joins a call to its reply. The application records which operation the call served. Which information would you lose by keeping the messages alone?

This optional producer needs `mcp==2.3.0` and `openai==3.76.1` in a separate Python environment. Set `MCP_PYTHON` to that interpreter. The [capture program](benchmarks/capture.py) runs an in-memory MCP server. It also serializes those same reads with OpenAI Responses SDK types. No model request, account or API key is involved. Levels 1, 3 and 4 need only the standard library.

```sh
trace="$work/trace"
"$MCP_PYTHON" -IB benchmarks/capture.py "$trace" --count 3 --also-openai
python3 -B -m agent_lab.cli audit "$trace/calls.jsonl" --format mcp --budget 3
python3 -B -m agent_lab.cli audit "$trace/calls.jsonl" --format mcp \
  --evidence "$trace/evidence.jsonl" --budget 3
python3 -B -m agent_lab.cli audit "$trace/items.jsonl" --format openai \
  --evidence "$trace/item-facts.jsonl" --budget 3
```

<details>
<summary>Check what the messages establish</summary>

The first check sees three MCP requests and three replies but lacks the application records. Expect `INCONCLUSIVE`. Both complete forms report three calls and `PASS`. Each read measures a local Markdown file. The OpenAI encoding reuses these observations, so this is one workload. The capture has no durable write history. [Bring your own messages](ARCHITECTURE.md#read-one-connection) to check a different producer.

</details>

## Level 3 Failure and recovery

### A receipt can hide a second write

Two writes share one receipt. Start with a **shortened** export. What can you conclude when you add the closed receiver? What changes when you then supply the full export? Read the reason with each verdict.

```sh
twice="$work/twice"
python3 -B benchmarks/receiver.py recovery.py "$twice" --duplicate --close
head -n 1 "$twice/history.jsonl" > "$work/partial.jsonl"
python3 -B -m agent_lab.cli audit "$twice/calls.jsonl" --budget 2 --history "$work/partial.jsonl"
python3 -B -m agent_lab.cli audit "$twice/calls.jsonl" --budget 2 --history "$work/partial.jsonl" --receiver "$twice/receiver.sqlite"
python3 -B -m agent_lab.cli audit "$twice/calls.jsonl" --budget 2 --history "$twice/history.jsonl" --receiver "$twice/receiver.sqlite"
```

<details>
<summary>Reconcile before any retry</summary>

The first two checks return `INCONCLUSIVE` for different reasons. With the partial file alone, the auditor cannot verify that writes have stopped. With the closed receiver, it can see that the export differs. Ask the owner for a fresh export and [compare the committed rows](ARCHITECTURE.md#count-committed-effects). The full export shows two effects for one operation, so the verdict is `HOLD`. Keep retries blocked.

</details>

### Stop a retry loop

Withhold the first three replies. The operating budget is two calls. Compare a caller that permits four attempts with one that stops after the first timeout. Both use a receiver that remembers the operation. Does remembering it protect the call budget?

```sh
python3 -B benchmarks/receiver.py recovery.py "$work/loop" --lost-replies 3 --max-attempts 4 --close
python3 -B -m agent_lab.cli audit "$work/loop/calls.jsonl" --budget 2 --history "$work/loop/history.jsonl" --receiver "$work/loop/receiver.sqlite"
python3 -B benchmarks/receiver.py recovery.py "$work/stop" --lost-replies 3 --max-attempts 1 --close
python3 -B -m agent_lab.cli audit "$work/stop/calls.jsonl" --budget 2 --history "$work/stop/history.jsonl" --receiver "$work/stop/receiver.sqlite"
```

<details>
<summary>Compare the first point of failure</summary>

Each database has one effect. The four-call run breaches the budget at step 3 and gives `HOLD`. The one-call run gives `PASS` because its independent history resolves the timeout. The caller set the cap before dispatch. An offline check can report an overrun only after it happened.

</details>

## Level 4 A replacement worker needs its own authority

The first worker times out after the write. A replacement has permission to look up that receipt. The write costs three units and the read costs one. Can the replacement still act if the budget falls to three units or the owner withdraws the lookup grant at dispatch? Modify copies of the policy records and keep the actual events fixed.

```sh
h="$work/handoff"
python3 -B benchmarks/handoff.py recovery.py "$h"
python3 -B -m agent_lab.cli handoff "$h" --approval "$h/approval.json" --tariff "$h/tariff.json"
python3 - "$h" "$work" <<'PY'
import json
import sys
from pathlib import Path

run, out = map(Path, sys.argv[1:])
tariff = json.loads((run / "tariff.json").read_text())
approval = json.loads((run / "approval.json").read_text())
calls = [json.loads(row) for row in (run / "calls.jsonl").read_text().splitlines()]
spent = sum(row["elapsed_ns"] for row in calls)
limit = (spent + 999) // 1000
approval["lookup-receipt"]["revoked_at"] = calls[-1]["at"]
(out / "revoked.json").write_text(json.dumps(approval))
(out / "lower.json").write_text(json.dumps(dict(tariff, max_cost=3)))
(out / "tight.json").write_text(json.dumps(dict(tariff, max_elapsed_us=limit - 1)))
PY
python3 -B -m agent_lab.cli handoff "$h" --approval "$h/approval.json" --tariff "$work/lower.json"
python3 -B -m agent_lab.cli handoff "$h" --approval "$h/approval.json" --tariff "$work/tight.json"
python3 -B -m agent_lab.cli handoff "$h" --approval "$work/revoked.json" --tariff "$h/tariff.json"
```

<details>
<summary>Check who could close the task</summary>

Under the original grants, expect `CONFIRMED` for one prior write if the two tool calls together took at most 1,000,000 microseconds. The lower cost budget gives `HOLD` at 4/3. The tighter time limit holds by one measured microsecond. Withdrawal gives `HOLD` at step 2. Check the measured times if the first run also holds.

The [handoff rules](ARCHITECTURE.md#handoff-after-a-lost-reply) count only tool time. The two workers are roles in one process, rates are local exercise units and the approvals are test records. Identity, human sign-off and live enforcement remain outside the check.

</details>

### Which evidence should a reviewer read first?

Review two runs, one revoked and one clean. A fixed reviewer reads calls, history and the closed database for each run. A conditional reviewer can stop reading a run once its caller log already proves a violation. Under four file reads, which reviewer can settle both decisions?

```sh
python3 -B benchmarks/receiver.py recovery.py "$work/revoked" --revoked --close
python3 -B benchmarks/routes.py "$work/revoked" "$work/clean" --deadline-us 1000000
```

<details>
<summary>Compare the shared review budget</summary>

With timely reads both hold the revoked run. At four reads only the conditional reviewer can also clear the clean run. At six, both agree. A missed deadline can leave work unresolved. The comparison exits 0 when it produces the report. Read the individual decisions inside it. Skipping a file sacrifices detail about a held operation.

</details>

[When to keep a plain check and how to time 10,000 calls](TRADEOFFS.md) · [Choose a workflow for another task](map.md)

### Stop a retry loop across restarts

A measurement commits and its reply is lost. Should reopening the tool reset the budget? How many writes survive if both replies disappear or the grant changes between attempts?

From the source root, use a fresh directory. The first command needs only Python 3.12. The second uses the optional Level 2 interpreter with `mcp==2.3.0`.

```sh
lab=$(mktemp -d)
PYTHONPATH="$PWD/src" python3 -B benchmarks/breaker.py recovery.py "$lab/local"
PYTHONPATH="$PWD/src" "$MCP_PYTHON" -B benchmarks/refusal.py recovery.py "$lab/mcp"
```

<details>
<summary>Check the database and distinguish refusal from timeout</summary>

[The receiver](benchmarks/breaker.py) measures a real file and pins its revision before the first call. Each invocation reopens SQLite. Before committing, the receiver checks the stored attempt count alongside the measurement. If the count fails to advance, [even an old matching receipt cannot confirm this attempt](test_breaker.py). The first attempt records a measurement. A matching retry can recover the same receipt. A changed revision stops before writing. A missing file leaves the outcome unknown.

| After the first timeout | Next observation | Admitted attempts | Writes |
| --- | --- | ---: | ---: |
| Reply arrives on retry | CONFIRMED | 2 | 1 |
| Second reply also lost | TIMEOUT, then LIMIT | 2 | 1 |
| Grant withdrawn | REFUSED | 1 | 1 |

Only TIMEOUT permits retry. LIMIT blocks a third measurement before file access. It cannot tell the caller whether an earlier write occurred. Inspect the receiver separately. A fresh grant matters even for returning a previous receipt.

[The in-memory MCP harness](benchmarks/refusal.py) sends a nested grant override, an authorized call, a revoked replay, a restored call and one over budget. Read the tool error flag alongside the receiver counts. A refused call must expose no receipt. The host chooses the file and supplies the grant. A tool argument cannot grant access.

This lab uses one trusted local database per operation. Deleting it removes the history. The cap covers admitted measurements, not refused requests or transport load. The simulated loss happens after commit. This does not make an external service and a caller journal atomic. Keep a direct read when no durable write is required.

</details>
