# From a protocol record to an audit decision

A request ID helps join two messages. An operation key links attempts at the same intended action. A receiver receipt identifies what actually happened. Keep all three when a call can outlive the connection.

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
