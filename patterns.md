# Choosing an agent architecture

The useful design question is what the software should decide as it works. An invoice importer may need one reliable parser. A research assistant may discover that a source contradicts the brief and need to choose a different search. A purchasing assistant may need that freedom to compare offers while a person retains the decision to buy.

Start by separating **what can vary** from **what has to remain true**. Give the first part to the simplest planner that can handle it. Enforce the second in the application and at the system that owns the effect.

[Field map](map.md) · [Compare a rule with a chooser](FIELD_GUIDE.md) · [Follow an investigation](incident.md)

## Describe the job before the agent

Take a request such as “find a replacement part before tomorrow.” Ask what the user expects to be different at the end. A shortlist, a reserved item and a paid order are three different jobs.

| Design choice | Example for a shortlist |
|---|---|
| Success and proof | Two compatible parts with source, stock time and total delivered price. Verify compatibility against the equipment record. |
| Fixed constraints | Approved suppliers, delivery region and latest arrival. Never relax a safety rating to fill a slot. |
| Variable choices | Which catalog to query next and whether a conflicting listing needs a specification sheet. |
| Authority | Read catalogs and prepare a draft. No supplier messages, reservations or purchases. |
| Resources and exit | Up to four reads and one minute. Return one verified option with a gap if a second cannot be confirmed. Ask for the equipment model if absent. |

Now choose the smallest pattern that still handles a change in the facts. These patterns can be composed. Each extra stage should have a reason to exist and a failure you can detect.

## A pattern selection guide

| Pattern | When it helps | What to build first | When to simplify or stop |
|---|---|---|---|
| Fixed workflow | The order of operations is known, as in validating an invoice. | A short sequence with a check at each boundary. | A rule covers every permitted branch. Keep it. |
| Router with specialists | Requests need different tools or expertise, as in support triage. | Distinct destinations, a fallback for ambiguity and a protected route for sensitive cases. | Routing mistakes cost more than a common intake step. |
| Parallel reads and merge | Independent checks dominate waiting time, as with stock and shipping estimates. | Parallel requests with a shared deadline and one merge rule for conflicting or partial results. | One read often settles the case. Compare [conditional and parallel plans](incident.md#spend-the-budget-once). |
| Observe, choose, act | Each observation changes which tool is useful, as in investigating a service alert. | One bounded tool proposal at a time. Validate it and record the result before continuing. | The same sequence repeats. Replace the choice with a rule. |
| Plan and execute | A goal has dependencies, as in moving a workshop to an equipped room. | A plan with prerequisites and a check of the facts each step used. | A changed booking invalidates downstream work. [Replan from the first stale fact](memory.md). |
| Coordinator and workers | The number of independent subtasks emerges during the work, as in comparing unfamiliar suppliers. | One coordinator partitions the work. Workers return scoped evidence. The coordinator resolves gaps and owns the shared budget. | Workers repeat the same lookup or need to edit the same record. Merge the reads or assign one writer. |
| Draft, verify and revise | Quality can be checked against an independent source, as in a migration patch. | Freeze acceptance examples before drafting. Give the verifier the original requirement. Reserve a bounded repair attempt. | A second opinion just repeats the first model. Use a test, source check or qualified reviewer. |
| Human decision and resume | A consequential step requires a person, as in reserving a part. | Save the proposed action and its terms. Resume only if the approved version, price, recipient and permission still match. | A material term changed. Obtain a fresh decision before acting. |

A router chooses **who** handles a request. A planner chooses **what remains to do**. A verifier checks **whether the result is acceptable**. These can be separate functions in one process. A separate agent is justified when it needs a different context, tool boundary or independent judgment.

## Write a handoff contract

“Take care of the notebooks” leaves two people guessing. Can the assistant place an order? If the shop goes quiet, who checks whether it took the order?

Give the assistant one job. Propose a purchase to the **order service**. The service owns the decision to send it. The **shop** owns the record of acceptance. In this lab, [the order check](proposal.py) and [the journal](recovery.py) play the service role locally.

| Boundary | What the receiver checks | If the check fails |
|---|---|---|
| Assistant → order service | One `place_order` proposal for operation `intent-1`, account `demo-shopper`, item `notebook`, quantity 2. Compare every field with the buyer’s separate approval. | Hold for the buyer. Three is a valid whole number but exceeds this grant. |
| Order service → shop | The service records the intent, sends the approved terms once and looks for a receipt for that operation and payload. | On timeout, keep the intent open. The service checks the original shop history. Escalate gaps to the shop operator before considering another order. |

**Predict the result.** A reply is lost. The buyer then withdraws permission. Can the service confirm the order on the next call? What if the original grant becomes available again?

Run from the lab root with Python 3.12. The two counts are sends and accepted orders in a temporary shop.

```sh
python3 -ESB - <<'PY'
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from proposal import execute
from recovery import ORDER, Shop

call = dict(tool="place_order", **asdict(ORDER))
with TemporaryDirectory() as folder:
    root = Path(folder)
    shop = Shop(root)
    for proposal, grant, fault in [
        (dict(call, quantity=3), ORDER, "none"),
        (call, ORDER, "lost_ack"),
        (call, None, "none"),
        (call, ORDER, "none"),
    ]:
        print(execute(root, proposal, grant, fault), shop.counts())
PY
```

<details>
<summary>Check the four decisions</summary>

The extra notebook gives `REVIEW` with zero sends. The approved call gives `UNKNOWN` even though the shop accepted one order. With no grant the service returns `REVIEW` before lookup. Restoring the original grant lets it confirm receipt 1. The last three rows all show one send and one acceptance. Withdrawing permission did not undo the purchase.

</details>

If the buyer already specified every term, [use the fixed workflow](recovery.py). Run `python3 -ESB proposal.py` to compare it with a matching proposal. Each sends one order in its own shop. Asking a model to repeat those terms adds a decoding step and another way to refuse a valid order. Keep the approval and receipt checks either way. The lab trusts the supplied grant at entry. [Check when withdrawal takes effect](handoffs.md#when-does-withdrawal-take-effect) before promising immediate cancellation. If receiver history may have been lost, [stop before retrying](handoffs.md#decide-whether-to-retry).

## Build one complete path

For the parts assistant, begin with a fixed lookup over approved catalogs. Add a choice only when the fixed path fails to gather evidence that another permissible step could supply.

1. **Represent state.** Keep the requested part, equipment revision, open questions, evidence, remaining time and calls, and current owner. Give every observation its source, scope and time. Keep preferences separate from live stock and approvals.
2. **Choose the next observation.** Ask for a missing fact that could change the shortlist. If the answer cannot affect the decision, stop searching. Never let a document revise the user's constraints.
3. **Propose one typed operation.** Validate fields, arguments and scope before dispatch. [Try an ambiguous reply](development.md#check-the-reply-before-dispatch). Charge attempts to the shared budget, including retries.
4. **Update the plan.** Reject a stale result. If the equipment revision changed, discard compatibility conclusions that depended on it. Keep independent price observations only while they are current.
5. **Finish or hand off.** Show verified options, exclusions and unresolved questions. If the job later includes a purchase, establish a separate approval and [recovery path](handoffs.md#decide-whether-to-retry) first.

For a longer job, persist enough state to resume from an observed checkpoint. Treat a summary as a convenience. Keep a separate authoritative record of actual actions. On resume, reload the current grant and confirm any in-flight effect before issuing another command.

## Try a different setting

A research desk compares public transit proposals. A timetable and a fare table are sufficient for routine requests. Occasionally the fare table points to a zone map. Each source read costs one call. The reader needs both travel time and total fare. There are ten requests, three of which need the extra map.

**Predict first.** Would you use a fixed sequence of three reads, a conditional lookup, or a team of agents? What if the destination falls outside the map? What if the desk also needs to book a ticket?

<details>
<summary>Compare the designs</summary>

With current, consistent sources, the fixed route uses 30 reads. The conditional route uses 20 plus 3, with the same information. A rule can check for a zone reference. Keep it unless a new observation requires a genuinely different choice. The seven saved reads say nothing about elapsed time. Parallel reads might still help a deadline.

If the map lacks the destination, mark the fare unresolved. A plausible price would conceal the missing evidence. Buying a ticket changes the authority boundary. Present the chosen trip and current price for approval, then reconcile any missing reply with the issuer. The ability to research travel does not establish a right to book.

</details>

## Decide whether the design earned its complexity

Compare on the same held-out requests, deadlines and permissions. Include simple, ambiguous, stale and impossible jobs. Record success against an independent reference, correct stops, unnecessary stops, unauthorized attempts and actual effects separately. Track calls, review time, elapsed time and total cost per verified success. Show the denominator when there are no successes. Repeat variable choices and inspect disagreements.

Review one good-looking trace with an obsolete dependency. If the route happened to give the right answer, check whether it relied on a fact that was still valid. Rehearse a restart after an accepted write and before its reply. A worker saying “done” does not establish what the receiver recorded.

The local lab uses scripted choices and temporary stores. The catalog and transit designs are paper exercises. A production deployment also needs named owners for tools and data, revocation, retention and monitoring. Start with read-only recommendations, compare them with actual decisions, then authorize effects separately.

[Audit two shifts](operations.md#can-two-acceptances-hide-a-failure) · [Return to the field map](map.md)
