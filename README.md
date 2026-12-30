[AI SDLC & Org](https://github.com/arizen-dev/ai-delivery-lab) ↔ [RAG & Evidence](https://github.com/arizen-dev/retrieval-replay) ↔ **[Agent Runtime](https://github.com/arizen-dev/agent-engineering-lab)**

# Agent Runtime Engineering

**Check what was authorized and what actually happened.**

**Two attempts. One receipt. How many writes?** A local tool records a file size. The first reply goes missing. The caller retries and sees one receipt. If the receiver stays open past the deadline, who can settle the count?

[Inspect the receiver](LEARN.md#a-receipt-can-hide-a-second-write) · [Decide whether to retry](map.md#a07) · [Quickstart](#audit-a-trace-in-five-minutes) · [Download the offline atlas](docs/atlas.html) · [Ten decisions](#ten-decisions)

<details>
<summary>Reveal the evidence and next step</summary>

The caller cannot settle it. A closed SQLite receiver with complete matching history confirms one effect in the clean run. In the duplicate run a partial export leaves the count unresolved. Full history proves two effects for one operation. Hold and ask the receiver owner to reconcile. An audit never authorizes another write.

</details>

Fixed workflow → assisted proposal → bounded delegation. Move up when variable observations change a decision, every grant can be checked and recovery has an owner. Step down when a fixed route works as well or effect evidence is unavailable.

<a id="agent-engineering-lab"></a>

[Follow a shipment record through a conflicting receipt and recovery](TRACE.md).
[Compare a two-turn retry with a fixed tool policy](TRACE.md#compare-a-conversation-against-a-tool-policy).
[Audit an injected instruction, partial result and handoff cycle](TRACE.md#audit-delegated-work).

A practical guide to choosing how much work to delegate and checking what an agent actually did.

[Run a five-minute local investigation](LEARN.md). Follow a lost reply into SQLite, compare two trace formats and decide when a replacement worker can close the task.

Already have a log? [Join Agents SDK spans, LangGraph tool events, MCP calls or OpenAI function items to application evidence](ARCHITECTURE.md). Before you count retries, decide whether you observed a proposal, a dispatched request or a committed effect. [Compare the audit with a plain count](TRADEOFFS.md).

| Start with | When it earns its cost | What to check |
|---|---|---|
| Fixed workflow | The same inputs always require the same steps. | Can a lookup and an explicit rule solve the task? |
| Single agent | An observation changes which tool to use next. | Cap calls, preserve the original request and stop when evidence runs out. |
| Multiple agents | Independent investigations can run in parallel under a shared deadline. | Compare total calls, decision time and disagreement with a single worker. Give one component authority to write. |

## Audit a trace in five minutes

A label service created a shipping label, but the reply timed out. The receiver’s ledger shows one receipt. The worker retried with the same key and received the same receipt. **Was the retry authorized?**

Install from the checkout in a Python 3.12 virtual environment. The audit reads a local file and never calls a tool or retries an action.

```sh
pip install -e .
agent-lab audit examples/return.jsonl --budget 2 --html retry.html
```

Open the new `retry.html` offline. Jump to the first hold, then clear the findings filter if needed to compare the two attempts. Operation numbers are local aliases.

The [two attempts](examples/return.jsonl) used exactly two calls and produced one distinct receipt ID. The grant ended at the instant of the second call. Expect `HOLD` and exit 1. The receipt cannot renew permission. To check for two writes under one receipt, [compare the calls with the receiver’s own history](ARCHITECTURE.md#count-committed-effects).

For a control, copy the example to a private directory and set the second `grant_revoked_at` to `null`, meaning the grant was still active. The same receipt now passes. A second receipt for the same operation would require reconciliation. A missing receiver record leaves the effect unknown. In a real incident, preserve the original trace and ask the receiver for evidence before another write.

### Use your own trace

```sh
agent-lab audit trace.jsonl --budget 12
```

Export one operation stream as UTF-8 JSON Lines, up to 8 MiB. Use one tool attempt per line, including retries. Keep aliases stable and remove payloads, names and credentials. Use `-` for standard input. [The example](examples/return.jsonl) shows every field.

| Field | Contract |
|---|---|
| `step`, `tool`, `status` | Increasing positive integer, tool name and caller outcome (`ok`, `success`, `timeout`, `replayed` or `error`). |
| `idempotency_key`, `receipt_id` | Stable strings for the intended operation and the effect confirmed by the receiver. Keys and receipts are scoped to a tool. |
| `at`, `grant_revoked_at` | Call time and effective withdrawal time with seconds and UTC offset. Use explicit `null` for a grant known to be active. A missing field is unknown. |
| `revision`, `required_revision` | Actual and authorized versions at that step. Use matching strings or nonnegative integers. |

**Read the final line.** `PASS` (0) means the supplied records agree within budget. `HOLD` (1) means conflicting receipts, a call at or after withdrawal, a revision mismatch or too many attempts. `INCONCLUSIVE` (2) means evidence is missing or the input is invalid. A known violation takes priority over an unrelated missing field in a valid trace.

A timeout can carry a receipt if you independently matched it in the receiver’s ledger. Without that match, use `null`. A later success alone cannot establish what the lost attempt did. Use one stable receipt per effect. A service issuing a new acknowledgment per retry needs its own mapping to effect IDs first. The audit trusts the records and cannot detect events missing from the export, authenticate a grant or guarantee exactly-once execution.

## Ten decisions

Local reproduction → supervised pilot → expansion with observed cost. Compare tool and review cost per independently confirmed, authorized completion within the same deadline. Count duplicate effects, unsafe calls and unresolved cases separately. Missing costs or zero qualifying results leave unit cost unknown. These examples establish no operating return.

```mermaid
mindmap
  root((May this action count))
    Design
      A01 Choose autonomy
      A02 Scope state and memory
      A03 Bind tool contracts
    Control
      A04 Stop the loop
      A05 Delegate and join
      A06 Audit permissions
    Verify
      A07 Reconcile effects
      A08 Replay trajectories
    Operate
      A09 Escalate and budget
      A10 Recover and investigate
```

- **Design** [A01 Choose autonomy](map.md#a01) · [A02 Scope state and memory](map.md#a02) · [A03 Bind tool contracts](map.md#a03)
- **Control** [A04 Stop the loop](map.md#a04) · [A05 Delegate and join](map.md#a05) · [A06 Audit permissions](map.md#a06)
- **Verify** [A07 Reconcile effects](map.md#a07) · [A08 Replay trajectories](map.md#a08)
- **Operate** [A09 Escalate and budget](map.md#a09) · [A10 Recover and investigate](map.md#a10)

- Leader · [A01](map.md#a01) → [A07](map.md#a07) → [A09](map.md#a09)
- Builder · [A02](map.md#a02) → [A03](map.md#a03) → [A04](map.md#a04) → [A05](map.md#a05)
- Operator · [A06](map.md#a06) → [A07](map.md#a07) → [A10](map.md#a10)

| Decision | [Runnable in lab] | [Decision guide / Blueprint] |
|---|---|---|
| [A01 Choose autonomy](map.md#a01) | Revoked approval stops even the fixed route. [test_evaluation.py](test_evaluation.py) | [Is autonomy useful?](map.md#a01) A scripted chooser measures no model advantage. |
| [A02 Scope state and memory](map.md#a02) | Stale deployment evidence yields ABSTAIN. [test_triage.py](test_triage.py) | [Is the observation current?](map.md#a02) A plausible memory hit cannot renew permission. |
| [A03 Bind tool contracts](map.md#a03) | The extra field stops dispatch before shop access. [test_proposal.py](test_proposal.py) | [Who can invoke a tool?](map.md#a03) Protocol syntax alone supplies no identity. |
| [A04 Stop the loop](map.md#a04) | A third read returns LIMIT before lookup. [test_loop.py](test_loop.py) | [When should planning stop?](map.md#a04) The chooser is scripted. No live planner is evaluated. |
| [A05 Delegate and join](map.md#a05) | A return to the desk and 2/3 items hold the chain. [test_trajectory.py](test_trajectory.py) | [Can the parent accept the work?](map.md#a05) This policy allows one forward chain. Allowing a reviewer return would leave the other failures unresolved. |
| [A06 Audit permissions](map.md#a06) | A tool directs publish. A separate receipt fails at revocation. [test_trajectory.py](test_trajectory.py) · [test_trace.py](test_trace.py) | [Is the action authorized now?](map.md#a06) The audit trusts recorded attribution. It cannot infer intent, catch omitted calls or enforce remote access. |
| [A07 Reconcile effects](map.md#a07) | Partial history against the duplicate store is INCONCLUSIVE. [test_history.py](test_history.py) | [Did the write happen twice?](map.md#a07) Local SQLite closure settles this observation only. Auditing supplies no retry grant. |
| [A08 Replay trajectories](map.md#a08) | Four calls fit but a third quote exceeds the retry cap. [test_trajectory.py](test_trajectory.py) | [Does a changed route still qualify?](map.md#a08) A trace pair supplies no model reliability estimate. |
| [A09 Escalate and budget](map.md#a09) | Lookup of the original confirms. [test_handoff.py](test_handoff.py) | [What may a replacement do?](map.md#a09) A handoff cannot transfer the original write grant. |
| [A10 Recover and investigate](map.md#a10) | The persisted limit prevents a third read. [test_breaker.py](test_breaker.py) · [test_incident.py](test_incident.py) | [Can recovery survive restart?](map.md#a10) Process recovery alone cannot settle an old effect. |

If an exception disappears, Retrieval locates the loss, the agent should withhold the action and the delivery owner decides whether to reverse the release. The labs illustrate separate decisions.

Run the checks from the checkout root on Linux with Python 3.12. Select a decision to predict the result before opening its evidence.

## Design and test a workflow

[Choose a design](patterns.md) from the task and its risks, or use the [field map](map.md) to find a specific decision. The exercises below use fictional inputs and local Python functions. They do not require a live model.

**Reviewing someone’s design?** Ask them to [audit two shifts](operations.md#can-two-acceptances-hide-a-failure). What would they check before telling a buyer the order went through exactly once?

| Your decision | Start here |
|---|---|
| Should one investigator handle an alert or should two workers split the reads? | [Plan a read-only investigation](#investigate-a-service-alert). Compare tool calls and stale evidence. |
| Can a system safely try again after a tool times out? | [Trace an approved purchase](#start-with-one-timeout). Count actual orders and shipments. |
| Does a task need an agent? | [Change the stock rule](FIELD_GUIDE.md). Give the same evidence to a lookup and a chooser. |
| Can we rely on the result? | [Check a handoff](incident.md#review-a-stale-handoff) or [audit a shift](operations.md#can-two-acceptances-hide-a-failure). |

## Investigate a service alert

Five of 100 checkout requests failed. At 5% or higher the on-call engineer wants to know whether a deployment changed during that window. Each plan gets two tool calls **per investigation**, shared across its workers. The deployment report says yes, but it describes revision 2 of the evidence. The assigned revision is 3.

Where would you investigate next? Which fact would change your answer? Compare the stale report with a current one and inspect the six cases together.

```sh
python3 -ESB incident.py --case stale
python3 -ESB incident.py --case changed
python3 -ESB incident.py
```

<details>
<summary>Check the decision and the work it took</summary>

Both plans abstain on the stale report. A current matching report directs the engineer to check the release. Neither result identifies the cause or authorizes a rollback. Over six alerts, checking metrics first uses nine calls. Reading both sources in parallel uses twelve for the same decisions.

[Try a one-call limit](incident.md#spend-the-budget-once) and see which questions become unanswerable. [Inspect the source](investigation.py) to see who controls the allowance.

</details>

Try changing the [metrics reader](practice.md) on another service. The goal is to repair one window without changing the decision on the other.

## Start with one timeout

These runs assume intact local history. A shipping call can create a shipment record. It checks a separate grant [at entry](handoffs.md#when-does-withdrawal-take-effect). If a journal or receiver file may have been restored, pause writes and reconcile against independent records before trying again.

A buyer approves one order for two notebooks. The shop accepts every submission, even if a repeated request has the same operation ID. The connection drops after the shop records the purchase. The caller has no receipt. Predict how many orders the shop will have if the caller stops, sends again or looks up the original operation.

```sh
python3 -ESB lab.py
python3 -ESB lab.py --case "two lost replies"
```

<details>
<summary>Compare the caller’s view with the receiver’s records</summary>

Each row starts with fresh stores. A send is one request recorded by the shop. An order is one accepted request, even if it contains two notebooks. Only the observer opens both receiver files to count effects after the workflow stops.

| Case | What the caller does | Sends | Orders | Shipment records |
|---|---|---:|---:|---:|
| direct | Receives the normal reply | 1 | 1 | 0 |
| stop | Stops after timeout without knowing the result | 1 | 1 | 0 |
| resend | Submits again without checking | 2 | 2 | 0 |
| journal | Recovers the original receipt | 1 | 1 | 0 |
| no shipping grant | Recovers the receipt, lacks permission to ship | 1 | 1 | 0 |
| two lost replies | Recovers both the purchase and the separately approved shipment | 1 | 1 | 1 |

<img src="figures/receipts.png" width="378" alt="The shop accepts one order. After the first lost reply, match its receipt and check separate shipping permission. Shipping records one shipment. After the second lost reply, recheck permission and match that record.">

Read down the [two lost replies diagram](figures/receipts.png). The first lookup settles the purchase. The second settles the shipment record. Neither proves a parcel arrived. [Diagram source](figures/receipts.d2).

In the second command, compare the operation and payload in both rows. The last field in the shipment points to the shop receipt. The first field is shipping’s own ID. Both happen to be 1 here. [Change the receipt or the order of historical records](handoffs.md#try-a-changed-history) to see why a single matching number is insufficient.

</details>

## When may a replacement proceed?

In a separate exercise, the buyer ordered one notebook at $40. The old approval has expired. A replacement would cost $45. Before running the comparison, decide whether an empty receipt list settles the first order.

```sh
python3 -ESB price_case.py
python3 -ESB lab.py --case rejected
```

The shop might still accept a queued request. In `pending`, the replacement stays blocked. In `rejected`, the shop records a final failure of A. It checks that failure and fresh approval for B inside the replacement transaction. B commits once. A second attempt is blocked. In `expired`, the new approval expires at the exact tick of the write and neither purchase succeeds. The modelled terminal rejection is stronger evidence than silence.

## When does the workflow need more information?

The buyer first gives all the terms needed to order. Then the shop requires a stock check. Predict which tool calls you would add and when to stop reading.

```sh
python3 -ESB evaluation.py
python3 -ESB availability.py
```

[Compare the decisions and inspect the evidence](FIELD_GUIDE.md). The [comparison driver](lab.py) keeps observer counts separate from the caller’s evidence.

These are synthetic cases. The Python callbacks and approvals are trusted fixtures. A proposed call carries no authority. The stores must retain their history. There is no live model, carrier, shared transaction across tools or guarantee of exactly-once delivery.

## Check your copy

The examples print decisions. A command can finish successfully even when the decision is to abstain. Check the printed status and the receiver records. To verify the examples together, run the tests from this directory and look for `OK`.

```sh
PYTHONPATH=src python3 -B -m unittest -q
```

When updating, extract into a new directory so older files cannot shadow the examples. Keep local exercises separate and compare them before carrying changes forward. Record the commit or archive checksum with a report.

The repository maintainer reviews reproducible issues on a best-effort basis. These examples were developed and tested with AI coding agents. Use fictional inputs when you [contribute a case](CONTRIBUTING.md). Follow the [private reporting guidance](SECURITY.md) for sensitive defects. The code, text and figures are offered under the [MIT license](LICENSE).
