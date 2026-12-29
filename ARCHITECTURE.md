# From a protocol record to an audit decision

A request ID helps join two messages. An operation key links attempts at the same intended action. A receipt records what the receiver acknowledged. To count writes even when a receipt repeats, keep the receiver’s own effect IDs.

## Read one connection

Use one chronological UTF-8 JSON object per line. Each file has an 8 MiB limit. Export only the specified events from a single connection or run. Keep the two directions in observed order. The CLI works offline. It never executes, forwards or retries a request.

```sh
agent-lab audit calls.jsonl --format mcp --budget 12
agent-lab audit calls.jsonl --format mcp --evidence evidence.jsonl --budget 12
agent-lab audit items.jsonl --format openai --evidence evidence.jsonl --budget 12
```

| Export | Request | Reply | Attempt budget |
| --- | --- | --- | --- |
| MCP JSON-RPC 2.0 | `tools/call`, `id`, `params.name`, optional arguments object | Matching `id` with tool result content or RPC error | Charge each request once, even without a reply |
| OpenAI Responses items | Completed `function_call` with name, string arguments and `call_id` | `function_call_output` with the same `call_id` and string or list output | A model proposal alone leaves dispatch unresolved. Count an output or matching application record. |

Keep only completed, unnamespaced function items. An omitted item status is allowed. A reported output counts as a submitted result. A reported error can coexist with a committed action. Neither authenticates the receiver. Preserve the type of the correlation ID. MCP integer `1` and string `"1"` identify different requests. Do not mix sessions, reuse an ID or include unmatched replies.

## Add application evidence

Each row names `call_id` (the MCP request ID or Responses call ID), `tool`, `at`, `grant_revoked_at`, `revision`, `required_revision`, `idempotency_key` and `receipt_id`. Use the [native field meanings](README.md#use-your-own-trace). For a lost reply include `"status":"timeout"` only when the caller observed a timeout. Use the independent receiver receipt if matched, or null if unknown.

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
python3 -ESB benchmarks/receiver.py recovery.py "$OUT/once"
python3 -ESB benchmarks/receiver.py recovery.py "$OUT/twice" --duplicate
agent-lab audit "$OUT/once/calls.jsonl" --budget 2 --history "$OUT/once/history.jsonl"
agent-lab audit "$OUT/twice/calls.jsonl" --budget 2 --history "$OUT/twice/history.jsonl"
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

Add `--history FILE` to any audit above. Supply a separate UTF-8 JSON Lines export (8 MiB maximum) for exactly the operations under review. Export one row per committed effect from the authoritative store, including every retry that wrote again. Use these five fields.

| Field | Meaning |
|---|---|
| `tool`, `idempotency_key` | Same stable tool and operation aliases as the attempts. One key per intended operation within a tool. |
| `revision` | Exact version recorded by the receiver. Match the attempt and required version, including type. Integer `4` differs from string `"4"`. |
| `effect_id` | Unique string for the committed row within this tool and store. Keep different rows distinct even if acknowledgments repeat. |
| `receipt_id` | Receiver acknowledgment string. Compare it with every non-null receipt on the attempts. |

Use nonempty printable strings without surrounding whitespace for aliases and IDs. Keep the [native revision and time rules](README.md#use-your-own-trace). The producer hashes the resolved path for the operation key and the file bytes for the revision with SHA-256. It measures the file again at the receiver. Dispatch times come from the local UTC clock. Keep each run’s files together and private. Hashes can identify known files.

The auditor checks operation coverage and revision agreement regardless of row order. One matching effect can resolve a lost reply even when the caller has no receipt. It cannot identify which attempt committed. Distinct effects for one operation, conflicting receipts or revisions, and a call at or after withdrawal give `HOLD`. A repeated export of the same effect ID leaves the evidence ambiguous. Missing, unmatched or malformed history gives `INCONCLUSIVE` unless a known violation takes priority. Omitting the option keeps the original trace-only checks.

The SQLite writes are real local measurements. Reply loss, duplication and withdrawal are controlled faults. The check assumes a complete, intact receiver export and trusted grant observations. It cannot detect a silently omitted second write, authenticate a source, prove authorization at commit time or grant permission to retry.
