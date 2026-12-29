# When an agent trace is enough

## When NOT to use this

Use an ordinary count of dispatched requests to check a single tool budget on one complete connection. Keep a plain receipt query if the receiver already reports the action, its authorization revision and every effect. The offline audit earns its cost when those facts are split across a transport export and the application log.

## What an extra read buys

The [two-run comparison](LEARN.md#which-evidence-should-a-reviewer-read-first) uses caller and receiver files in that order. Both reviewers see the revoked run first. With timely reads, each finds the same violation. Only the conditional reviewer leaves enough of a three-read allowance to inspect the clean run’s receiver. Given four reads, both can settle both runs. Prefer the fixed route when the held operation also needs a full investigation.

Order changes the decision. Put the clean run first and both reviewers can settle both cases in three reads. The first two files resolve the clean run. The third file proves revocation on its own. Neither reviewer has inspected the second receiver for a possible write.

The [comparison](benchmarks/routes.py) charges one read per file attempt. It discards late results, stops starting reads at the deadline and retains observed violations. A synchronous read may finish late. The local timing includes file reads and audit work. It excludes capture and makes no estimate of remote latency.

## When to stop

A transcript can omit attempts. An operation may outlive its grant. A receiver can restore an older ledger. Stop automatic retries if any of these would change the decision. Reconcile with the authoritative system. A second log made from the same model response adds no independent evidence.

The [adapter](ARCHITECTURE.md) expects one scoped connection and unique request IDs. Correlation state uses memory proportional to the call count. Split larger exports at independent operation boundaries. Splitting one retry chain can hide conflicting receipts. Retain the original evidence securely outside the checkout.

## Measure one complete connection

The optional [capture program](benchmarks/capture.py) uses the Python MCP SDK 2.3.0 and its version-specific in-memory transport. Install that SDK in a separate producer environment. The auditor itself uses Python 3.12 and the standard library. Point `MCP_PYTHON` to the producer interpreter and `OUT` to an existing private directory. Start with a new capture path on Linux.

```sh
"$MCP_PYTHON" -IB benchmarks/capture.py "$OUT/trace"
PYTHONPATH=src python3 -B benchmarks/measure.py plain "$OUT/trace"
PYTHONPATH=src python3 -B benchmarks/measure.py audit "$OUT/trace"
agent-lab audit "$OUT/trace/calls.jsonl" --format mcp \
  --evidence "$OUT/trace/evidence.jsonl" --budget 10000
```

The server reads file sizes in sequence. It counted each observation in memory. The caller recorded an operation per read with a fixed revision and a grant that stayed active. These records exercise transport and audit logic. They provide no independent durable history. Reducing the budget by one should hold the last request without running the server again.

| One Linux run, Python 3.12.13 | Calls and replies matched | Seconds | Peak RSS (KiB) |
| --- | ---: | ---: | ---: |
| Plain serial count and unique ID check | 10,000 / 10,000 | 0.1422 | 34,320 |
| Audit with time, revision and receipt checks | 10,000 / 10,000 | 0.3321 | 36,680 |

Generation took 9.7821 seconds for repeated reads across 16 files. It produced 20,000 protocol messages and 10,000 application records. Both [comparison arms](benchmarks/measure.py) ran in fresh processes, read both files and returned zero with no errors. Timing excludes interpreter startup and generation. RSS includes the Python process. The plain control assumes one ordered response per request. It suffices to count this complete serial capture. Neither timing estimates production latency or the cost of a failed remote write.
