# From a protocol record to an audit decision

A request ID helps join two messages. An operation key links attempts at the same intended action. A receipt records what the receiver acknowledged. To count writes even when a receipt repeats, keep the receiver’s own effect IDs.

For a worker change after a timeout, [check the handoff](#handoff-after-a-lost-reply) against the original receipt and the budget shared by both workers.

## Read one connection

Use one chronological UTF-8 JSON object per line. Each file has an 8 MiB limit. Export only the specified events from a single connection or run. Keep the two directions in observed order. The CLI works offline. It never executes, forwards or retries a request.

To compare both encodings of the same observations, [capture three file reads](LEARN.md#level-2-read-two-protocol-formats). The producer uses the local SDK to serialize a function call and its measured output for each MCP exchange. It prefixes each numeric request ID with `c` in the Responses items and the accompanying application records. Keep real exports in their original format.

```sh
agent-lab audit calls.jsonl --format mcp --budget 12
agent-lab audit calls.jsonl --format mcp --evidence evidence.jsonl --budget 12
agent-lab audit spans.jsonl --format agents --evidence spans-app.jsonl --budget 12 --html spans.html
agent-lab audit tools.jsonl --format langgraph --evidence graph-app.jsonl --budget 12 --html graph.html
agent-lab audit items.jsonl --format openai --evidence evidence.jsonl --budget 12
```

| Export | Request | Reply | Attempt budget |
| --- | --- | --- | --- |
| OpenAI Agents SDK (`agents`) | Exported `trace.span` object with `span_data.type=function`, `span_data.name`, `id`, `trace_id` and `started_at` | `ended_at` closes the span. A non-null `error` records failure | Charge each function entry once. Join application `call_id` to span `id` |
| LangGraph (`langgraph`) | Filter `astream_events(version="v2")` to `on_tool_start` with `name`, `run_id` and `data.input` | `on_tool_end` with matching name and run ID and `data.output` | Charge each start. Join application `call_id` to the tool run ID |
| MCP JSON-RPC 2.0 | `tools/call`, `id`, `params.name`, optional arguments object | Matching `id` with tool result content or RPC error | Charge each request once, even without a reply |
| OpenAI Responses items | Completed `function_call` with name, string arguments and `call_id` | `function_call_output` with the same `call_id` and string or list output | A model proposal alone leaves dispatch unresolved. Count an output or matching application record. |

For Agents SDK export just function spans from one trace in start order, using offset-aware ISO timestamps. For LangGraph keep tool events in emission order, including unmatched starts. Preserve unique string IDs. Neither format proves a remote dispatch or a successful effect. Use these budgets for tool entries. Missing application facts can leave the result inconclusive even after a tool returns.

Add `--html NEW_FILE` to any audit to replay the same decision offline. Filter to findings, jump to the first decisive step and expand earlier steps to follow retries. Tool outcomes describe recorded results. A PASS concerns the audit checks only. The report keeps step numbers, local operation aliases, outcomes and fixed findings. It omits names, identifiers and payloads. Treat it as sensitive. Invalid input gives exit 2. A failed HTML write preserves a known HOLD (exit 1) and otherwise gives exit 2. Existing files stay untouched.

For Responses keep only completed, unnamespaced function items. An omitted item status is allowed. A reported output counts as a submitted result. A reported error can coexist with a committed action. Neither authenticates the receiver. Preserve the type of the correlation ID. MCP integer `1` and string `"1"` identify different requests. Do not mix sessions, reuse an ID or include unmatched replies.

## Add application evidence

Each row names `call_id` (the correlation ID for the selected format above), `tool`, `at`, `grant_revoked_at`, `revision`, `required_revision`, `idempotency_key` and `receipt_id`. Use the [native field meanings](README.md#use-your-own-trace). For a lost reply include `"status":"timeout"` only when the caller observed a timeout. Use the independent receiver receipt if matched, or null if unknown.

[The adapter](src/agent_lab/wire.py) joins replies by ID, checks the tool, then emits steps in request order. The application supplies the operation key and effect evidence. Arguments and output text cannot fill those fields. [The shared audit](src/agent_lab/cli.py) checks budgets, permission times, revisions and both directions of the operation to receipt mapping. It prints counts and step numbers without echoing payloads.

**Predict the result.** A trace contains two requests and a single reply. The budget is one. What changes if the first request was a model proposal with no recorded dispatch?

<details>
<summary>Compare the decisions</summary>

Two MCP requests exceed the budget even when one receipt is missing. In the Responses export only one execution is evidenced. The other proposal needs a dispatch check. If all other evidence is sound, that case remains inconclusive. The [protocol tests](test_protocol.py) exercise these boundaries.

</details>

Malformed input or an ambiguous join stops interpretation with exit 2. On projected steps, a known violation gives `HOLD` (1) even with missing evidence. Gaps alone give `INCONCLUSIVE` (2). `PASS` (0) means the supplied records satisfy the checks. The auditor cannot detect omitted calls, prove permission at commit time or establish that a receiver kept its ledger.

See [trade-offs and measurements](TRADEOFFS.md).

## Count committed effects

A file measurement timed out. A second call returned a receipt. How many times did the receiver record the measurement? Before checking the answer, predict whether counting calls or distinct receipts will distinguish a retry from a duplicate write.

From the checkout with the CLI installed, use a stable, nonsensitive local file. The [producer](benchmarks/receiver.py) creates a fresh directory per run. It reads the file, records its size in SQLite and withholds the first reply **after commit**. The second call normally returns the original receipt. The duplicate switch makes the receiver write a second row under that same receipt.

```sh
OUT=$(mktemp -d)
python3 -ESB benchmarks/receiver.py recovery.py "$OUT/once" --close
python3 -ESB benchmarks/receiver.py recovery.py "$OUT/twice" --duplicate --close
agent-lab audit "$OUT/once/calls.jsonl" --budget 2 --history "$OUT/once/history.jsonl" --receiver "$OUT/once/receiver.sqlite"
agent-lab audit "$OUT/twice/calls.jsonl" --budget 2 --history "$OUT/twice/history.jsonl" --receiver "$OUT/twice/receiver.sqlite"
```

<details>
<summary>Check the receiver and change the grant</summary>

Both runs have two attempts and one distinct receipt each. The producer reopens the database and prints the SQL counts. The first run has one effect and passes (0). The second has two effects and holds (1). For this one-operation store the following query is enough to count writes.

```sql
SELECT tool, idempotency_key, revision, count(*) AS effects,
       count(DISTINCT receipt_id) AS receipts
FROM measurements GROUP BY tool, idempotency_key, revision;
```

To isolate authorization, create a third directory with `--revoked`. The producer sets the withdrawal time to the retry’s actual dispatch time. One committed row still gives a hold because the retry crossed the grant boundary. Point `--history` at a missing file. The clean case becomes inconclusive (2), while the known grant violation still holds. Preserve the operation and ask the receiver owner for the complete history before considering any new write.

</details>

### Bring a receiver export

Add `--history FILE` to any audit above. For a positive receiver verdict also supply `--receiver PATH` from the trusted owner of this run. An open database or JSONL alone leaves closure inconclusive. Supply a separate UTF-8 JSON Lines export (8 MiB maximum) for exactly the operations under review. Export one row per committed effect from the authoritative store, including every retry that wrote again. Use these five fields.

| Field | Meaning |
|---|---|
| `tool`, `idempotency_key` | Same stable tool and operation aliases as the attempts. One key per intended operation within a tool. |
| `revision` | Exact version recorded by the receiver. Match the attempt and required version, including type. Integer `4` differs from string `"4"`. |
| `effect_id` | Unique string for the committed row within this tool and store. Keep different rows distinct even if acknowledgments repeat. |
| `receipt_id` | Receiver acknowledgment string. Compare it with every non-null receipt on the attempts. |

Use nonempty printable strings without surrounding whitespace for aliases and IDs. Keep the [native revision and time rules](README.md#use-your-own-trace). The producer hashes the resolved path for the operation key and the file bytes for the revision with SHA-256. It measures the file again at the receiver. Dispatch times come from the local UTC clock. Keep each run’s files together and private. Hashes can identify known files.

The auditor checks operation coverage and revision agreement regardless of row order. One matching effect can resolve a lost reply even when the caller has no receipt. It cannot identify which attempt committed. Distinct effects for one operation, conflicting receipts or revisions, and a call at or after withdrawal give `HOLD`. A repeated export of the same effect ID leaves the evidence ambiguous. Missing, unmatched or malformed history gives `INCONCLUSIVE` unless a known violation takes priority. Omitting the option keeps the original trace-only checks.

The SQLite writes are real local measurements. Reply loss, duplication and withdrawal are controlled faults. The check compares the export to the [closed receiver](TRADEOFFS.md#when-is-the-receiver-finished). It trusts the database identity and grant observations. It cannot authenticate a source, prove authorization at commit time or grant permission to retry.

## Handoff after a lost reply

A worker records a file size and times out. Can its replacement close the task without recording the size again? Run this from the checkout with a stable, nonsensitive file. Predict what happens if the team has just three cost units.

```sh
out=$(mktemp -d)/run
python3 -ESB benchmarks/handoff.py recovery.py "$out"
agent-lab handoff "$out" --approval "$out/approval.json" --tariff "$out/tariff.json"
```

The [producer](benchmarks/handoff.py) writes the approval and tariff before dispatch. SQLite commits the measurement, then the producer withholds the reply. A different worker opens the database read-only and looks up the same operation key and file revision. Compare its effect and receipt IDs in the second line of `calls.jsonl` with the independent `history.jsonl`. Check the [SQL counts](#count-committed-effects) in `receiver.sqlite` if the accounts disagree.

The [checker](src/agent_lab/handoff.py) examines both exports and the closed receiver.sqlite offline. Each tool needs its own approved worker for that key and revision. Dispatch must fall at or after `valid_from` and strictly before `revoked_at` if set. The replacement’s first action must be the lookup after the timeout. A second write holds even if the receiver deduplicated it.

<details>
<summary>Check the decision and change the budget</summary>

One effect and a matching lookup give `CONFIRMED` (0) within the limits. The timed-out write costs three units and the read costs one. Copy `tariff.json`, change only `max_cost` from 4 to 3 and pass the copy to the checker. Expect `HOLD` (1) with the same single effect. Restoring the tariff and withholding the history gives `INCONCLUSIVE` (2). A known violation such as revocation at lookup still takes priority. Preserve the operation and obtain missing evidence from the receiver owner. No verdict authorizes another write.

</details>

The two attempts share inclusive limits on calls, integer cost units and elapsed microseconds. The producer records each tool’s `elapsed_ns` with a monotonic clock. The checker adds nanoseconds before rounding the total up to the nearest microsecond for comparison with `max_elapsed_us`. Dropping fractions on each call can hide an overrun. A run with only rounded times needs a fresh capture. Setup and the gap between workers are outside the measured interval.

The checker compares recorded charges with the declared per-tool rates. These are exercise prices and two logical workers in one process. The check relies on trusted policy files, clocks and complete exports. It cannot authenticate identities, enforce a live spending limit or discover a write to a different database.
