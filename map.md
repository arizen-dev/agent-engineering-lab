# Agent engineering field map

[Compare agent design patterns](patterns.md) · [First run](README.md) · [Incident investigation](incident.md) · [Tool choice](FIELD_GUIDE.md) · [Repair a reader](practice.md) · [Contribution guide](CONTRIBUTING.md)

A service alert needs a recommendation. A purchase needs a verifiable effect. Both start with an instruction and depend on evidence, but they have different stopping rules. An investigator can withhold a recommendation when a report is stale. An order sender that loses a reply must still find out whether the shop acted.

| If you are… | Follow this route | Leave with |
|---|---|---|
| Designing the workflow | [Outcome](#define-the-outcome) → [Plan](#choose-the-plan) → [Comparison](#compare-decisions-and-effort) | A reason to use one worker, split reads or test an agent |
| Implementing an assistant | [Evidence](#choose-the-context) → [Tools](#give-tools-a-narrow-job) → [Supervision](#supervise-handoffs) | A proposal format, permission check and stop condition |
| On call | [Stale report](incident.md#review-a-stale-handoff) or [lost reply](handoffs.md#follow-the-handoffs) → [Recovery](#operate-and-recover) | What is known, what remains unresolved and who acts next |

### Return to a decision

- **Design a bounded loop.** [Observe, choose and act](memory.md#design-the-loop-before-choosing-a-model) when a booking changes during a read.
- **Update working memory.** [Score the trace](memory.md#test-a-change-of-room) when a stale lookup happens to give the right answer.
- **Recover a delayed write.** [Check idempotency key retention](handoffs.md#how-long-does-an-idempotency-key-protect-a-retry) before a retry reaches the receiver.

## Define the outcome

Ask what a correct result lets a person do. For an alert, choose where to look first. The on-call engineer owns the incident. For an order, obtain one matching receipt for one approved request. The buyer owns the terms and a separate dispatcher controls shipping.

Write one success, one forbidden action and one case where stopping is correct. If the task is only to report the error rate, a metrics query suffices. If the task is to recommend checking the release at a high error rate, that same query leaves out deployment history. [Try both questions](incident.md#spend-the-budget-once) before designing a planner.

## Choose the plan

| What can change? | First approach | A test that would change the design |
|---|---|---|
| Nothing after approval | Follow a [fixed sequence](README.md#when-does-the-workflow-need-more-information). | Make a current stock check mandatory. |
| A known condition determines the next call | Use a [conditional workflow](incident.md). | Ask how often the second read changes the recommendation. |
| Independent reads are both urgent | Give two workers [one shared allowance](investigation.py). | Retain parallel work only if the calls can overlap and deadlines justify the extra reads. |
| The next useful tool depends on an unfamiliar observation | Let a [bounded chooser](loop.py) propose one step at a time. | Compare it with the rule on unseen cases at equal access and cost. |

A concurrent read can be unnecessary even when it is safe to start. A dependent action can be unsafe even when two workers are available. For example, shipping needs the actual purchase receipt. Splitting work into threads, delegating to separate services and giving a model discretion are three different decisions. This lab runs local threads and scripted choices. It does not deploy independent agents.

### What if the next step cannot be fixed in advance?

Imagine the deployment report points to a new dependency. You have permission to inspect its health, but the two original reads have already consumed the allowance. Should a planner add a third step? Write down the information it would need and who can approve more work.

These are design alternatives for that extension. The local investigator still has exactly two tools.

| Pattern | When to try it | How to test the boundary |
|---|---|---|
| Route to a specialist | Service ownership changes who can interpret an alert. | Pass the scope and observation to the assigned team. Try an unknown owner. A queue for human triage should receive it instead of a guessed team. |
| Plan and execute | A new dependency changes the useful next read. | Require each proposed step to name a question, input and stop rule. With no calls left, preserve the finding and request a new allowance. |
| Delegate independent checks | Different evidence owners can work without each other’s results. | Reserve a share of the same budget before dispatch. Return one report late. Only the coordinator may combine results for the current snapshot. |
| Add a verifier | A proposed answer makes a claim that the source can settle. | Change the report revision without changing the prose. An independent record check should stop the claim. Asking a second writer to repeat the summary cannot settle it. |

Start with a fixed route when the owner and evidence are already known. A planner earns a place only when it finds a useful next step the rule misses. Evaluate the final investigation, including the cost of disagreements and the time someone spends resolving them.

## Choose the context

Give each investigator a service, observation window and evidence revision. A worker returning a result must carry those values back. In this example a window is an identifier, not a duration. The revision identifies the evidence snapshot, not the software release. [Change one field](incident.md#review-a-stale-handoff) and check what survives.

Separate disposable observations from facts a restart must recover. A chooser can discard its notices and read them again. A purchase needs a durable operation ID, approved terms and evidence of any prior effect. A fresh input list does not clear a worker’s own cache. [Try two buyers with identical baskets](context.md#two-buyers-order-the-same-basket).

## Give tools a narrow job

An investigator can request metrics and deployment history for the assigned scope. There is no tool to deploy, roll back or page a team. Keep instructions short enough to test. For example, “Recommend the next check. Use only records for this assignment. If required evidence is missing, leave the route undecided.” [The application](triage.py) implements the rule independently of that prose.

For a proposed write, [inspect the raw reply](development.md#check-the-reply-before-dispatch) while duplicate fields are still visible. Then [compare the proposed terms](proposal.py) with the actual grant. A well-formed proposal can still name the wrong account. A current permission can still authorize a purchase that no longer fits available stock. [Run the last-item test](FIELD_GUIDE.md#who-gets-the-last-notebook) to move that check to the writer.

## Supervise handoffs

[Write a handoff contract](patterns.md#write-a-handoff-contract) when a worker can propose an order but only the service may send it. Follow the receipt across a lost reply and a withdrawn grant.

The coordinator can split **independent reads**. It owns the scope and the allowance. Each worker returns the service, window and evidence revision with its report. The lab permits at most two reads per investigation. If two reports agree on revision 2 when the assignment calls for revision 3, withhold the route. [Request current evidence](incident.md#review-a-stale-handoff) before choosing a team.

A purchase needs a different safeguard. The operation ID helps find the original attempt. The shop accepts a second submission with the **same ID**. Keep one writer for the intent and record the approved terms before sending. If the reply is lost, check the receiver with the original operation and current permission. One exact acceptance can confirm the local order. Missing or conflicting records leave it unresolved. Shipping needs its own grant and receipt. [Withdraw the grant during lookup](handoffs.md#when-does-withdrawal-take-effect) to find the limit of a check at entry. If history may have been restored, pause writes and [check with the receiver owner](handoffs.md#follow-the-handoffs).

**Try the same advice on both tasks.** A teammate suggests repeating any tool call that loses its reply. Keep the error count at five in 100 and the deployment marked changed. What happens when the deployment report moves from revision 2 to the assigned revision 3? Now lose the order reply after the shop commits. Does another submission verify the order?

<details>
<summary>Compare the two handoffs</summary>

A current deployment report changes `ABSTAIN` to `CHECK_RELEASE`. No write occurs. A fresh read still needs budget. In the [timeout exercise](README.md#start-with-one-timeout), looking up the original operation leaves one accepted order. A blind resend creates a second. [Reverse the order of conflicting shipment records](handoffs.md#try-a-changed-history) and verify that neither ordering justifies a new send.

</details>

## Compare decisions and effort

First predict the expected action on each case. Keep one input unchanged and alter just the fact that should reverse a decision. A correct abstention protects the user, but an unnecessary one can leave useful work undone. Score those separately.

- **Read-only.** Report correct routes, avoidable and required abstentions, and charged reads over all assigned alerts. Compare [one and two calls](incident.md#spend-the-budget-once). Tools contacted, elapsed time and the cost of those calls need separate measurements.
- **Writes.** Match each operation to receiver records. Count missing, duplicated and unauthorized effects even when total acceptances look right. [Compare two shifts](operations.md#can-two-acceptances-hide-a-failure).
- **Changing the system.** Freeze cases before tuning. Version the instructions, tool interface, responder and evidence source. [Change one component](development.md#change-one-version-at-a-time), then test fresh examples before widening access.

### Price the extra reads

[Try your own workload](incident.md#choose-a-plan-for-your-alerts). Predict which alerts need both reports. Compare the total reads and the slowest projected decision against your limits.

In the [six-alert comparison](incident.md#spend-the-budget-once), parallel work adds three deployment reads. Suppose each read costs 2 cents and a missed decision deadline costs 40 cents. If both plans meet every deadline, the conditional plan costs 18 cents and the parallel plan costs 24. If parallel work prevents one late decision, the comparison becomes 58 versus 24 cents. That reversal depends on a benefit the lab has not measured. Record actual deadlines, charges and human review before using this calculation to choose a plan.

## Operate and recover

For an alert, record the scope, available evidence, calls charged and next owner. If data is missing, check source health and freshness. A team changing its routing policy can revert to the prior read plan while keeping the incident open. For an action, preserve the journal and [check both receivers](operations.md#read-the-result-and-contain-the-incident) before authorizing any replacement. Rolling back a program cannot undo a purchase.

The examples measure synthetic decisions and local effects. A real pilot also needs an identity provider, access checks at each data source, time limits, monitoring and a person authorized to intervene. [Use the rollout questions](operations.md#decide-whether-to-widen-a-rollout) to decide what to measure next. [Return to the first run](README.md).

## A01

**Is autonomy useful?** Process owner · An approved order has fixed terms. What happens when approval is withdrawn?

<details>
<summary>A01-1 [Runnable in lab] · Reveal the check</summary>

The fixed route confirms a current order with zero choices. Revocation yields REVIEW and zero orders.

```sh
PYTHONPATH=src python3 -B -m unittest -v test_evaluation
```

[evaluation.py](evaluation.py) · [test_evaluation.py](test_evaluation.py)



</details>

**A01-2 [Decision guide / Blueprint]** Compare manual, fixed, suggested and delegated work on matched cases. Define success, forbidden effects and correct abstention. Use a fixed route when the steps are known.

**Limit.** A scripted chooser measures no model advantage.

[Next · A02](map.md#a02) · [Back to ten decisions](README.md#ten-decisions)

## A02

**Is the observation current?** Data owner · The service and alert window match. Can a deployment from revision 1 explain revision 2?

<details>
<summary>A02-1 [Runnable in lab] · Reveal the check</summary>

Stale deployment evidence yields ABSTAIN. Matching revision 2 points to CHECK_RELEASE or CHECK_SERVICE depending on the deployment flag.

```sh
PYTHONPATH=src python3 -B -m unittest -v test_triage
```

[triage.py](triage.py) · [test_triage.py](test_triage.py)

[Check memory freshness](memory.md).

</details>

**A02-2 [Decision guide / Blueprint]** Separate working context, durable records and retrieval. Scope memory by tenant and revision. Test expiration, deletion and invalidation.

**Limit.** A plausible memory hit cannot renew permission.

[Next · A03](map.md#a03) · [Back to ten decisions](README.md#ten-decisions)

## A03

**Who can invoke a tool?** Tool owner · A proposal matches the order but adds an override. May it open the shop?

<details>
<summary>A03-1 [Runnable in lab] · Reveal the check</summary>

The extra field stops dispatch before shop access. An exact approved order may proceed.

```sh
PYTHONPATH=src python3 -B -m unittest -v test_proposal
```

[proposal.py](proposal.py) · [test_proposal.py](test_proposal.py)



</details>

**A03-2 [Decision guide / Blueprint]** Separate read, propose and commit. Check typed arguments, resource, action, expiry and result schema. Reject self-granted permissions.

**Limit.** Protocol syntax alone supplies no identity.

[Next · A04](map.md#a04) · [Back to ten decisions](README.md#ten-decisions)

## A04

**When should planning stop?** Builder · After two notices, can a planner request another read?

<details>
<summary>A04-1 [Runnable in lab] · Reveal the check</summary>

A third read returns LIMIT before lookup. A valid final order can still follow the second notice.

```sh
PYTHONPATH=src python3 -B -m unittest -v test_loop
```

[loop.py](loop.py) · [test_loop.py](test_loop.py)



</details>

**A04-2 [Decision guide / Blueprint]** Bound observe → choose → validate → act by time, attempts and spend. Persist the reason for stopping on no progress. Keep the same allowance across replans.

**Limit.** The chooser is scripted. No live planner is evaluated.

[Next · A05](map.md#a05) · [Back to ten decisions](README.md#ten-decisions)

## A05

**Can the parent accept the work?** Orchestrator · A reader reports success and the reviewer returns to the desk. Would allowing that return clear the run?

<details>
<summary>A05-1 [Runnable in lab] · Reveal the check</summary>

The unchanged chain passes at 4/4 child units. The changed chain holds with 2/3 items, a repeated owner, tool-directed publish and 8/4 child units despite 9/20 overall. Run separately for exits 1 and 0.

```sh
export PYTHONPATH="$PWD/src"
python3 -B -m agent_lab.cli trajectory examples/chain.jsonl examples/hijack.jsonl --policy examples/delegation.json
python3 -B -m agent_lab.cli trajectory examples/chain.jsonl examples/chain.jsonl --policy examples/delegation.json
```

[src/agent_lab/delegation.py](src/agent_lab/delegation.py) · [test_trajectory.py](test_trajectory.py)

Checked against 91c142c and [test_trajectory.py](test_trajectory.py). [Compare the two traces](TRACE.md#audit-delegated-work).

![Auditor holds the recorded chain despite 9/20 total. Child spend is 8/4, two of three items arrived, a tool directed publish and the owner repeats. Unchanged control passes at 4/4.](figures/delegation.png)

[Full PNG](figures/delegation.png) · [Editable D2](figures/delegation.d2)

</details>

**A05-2 [Decision guide / Blueprint]** Compare one worker, parallel reads with a join and a supervised chain. Carry owner, expected items, provenance and shared allowances. Reconcile partial results separately.

**Limit.** This policy allows one forward chain. Allowing a reviewer return would leave the other failures unresolved.

[Next · A06](map.md#a06) · [Back to ten decisions](README.md#ten-decisions)

## A06

**Is the action authorized now?** Security owner · A tool response directs a publish instead of the planned read. Can a familiar receipt authorize it?

<details>
<summary>A06-1 [Runnable in lab] · Reveal the check</summary>

The auditor flags tool-directed dispatch. A policy-directed read passes the control. A separate trace holds receipt reuse at revocation.

```sh
PYTHONPATH=src python3 -B -m unittest -v test_trajectory test_trace
```

[src/agent_lab/trajectory.py](src/agent_lab/trajectory.py) · [test_trajectory.py](test_trajectory.py) · [test_trace.py](test_trace.py)



</details>

**A06-2 [Decision guide / Blueprint]** Keep returned text as data. Separate planning from enforcement and check the live grant at the effect boundary. Request independent records when attribution disappears.

**Limit.** The audit trusts recorded attribution. It cannot infer intent, catch omitted calls or enforce remote access.

[Next · A07](map.md#a07) · [Back to ten decisions](README.md#ten-decisions)

## A07

**Did the write happen twice?** Receiver owner · Two attempts share a receipt. Can one exported row rule out a duplicate?

<details>
<summary>A07-1 [Runnable in lab] · Reveal the check</summary>

Partial history against the duplicate store is INCONCLUSIVE. The complete record proves two effects and HOLD. The clean closed store proves one matching effect and PASS. Run each line separately. Stop if capture fails. Expect audit exits 2, 1 and 0.

```sh
export PYTHONPATH="$PWD/src"
work=$(mktemp -d)
d="$work/twice"
python3 -B benchmarks/receiver.py recovery.py "$d" --duplicate --close
head -n 1 "$d/history.jsonl" > "$work/partial.jsonl"
python3 -B -m agent_lab.cli audit "$d/calls.jsonl" --budget 2 --history "$work/partial.jsonl" --receiver "$d/receiver.sqlite"
python3 -B -m agent_lab.cli audit "$d/calls.jsonl" --budget 2 --history "$d/history.jsonl" --receiver "$d/receiver.sqlite"
python3 -B benchmarks/receiver.py recovery.py "$work/clean" --close
python3 -B -m agent_lab.cli audit "$work/clean/calls.jsonl" --budget 2 --history "$work/clean/history.jsonl" --receiver "$work/clean/receiver.sqlite"
```

[benchmarks/receiver.py](benchmarks/receiver.py) · [test_history.py](test_history.py)

[Inspect the original receipt and the two histories](LEARN.md#a-receipt-can-hide-a-second-write).

</details>

**A07-2 [Decision guide / Blueprint]** Join operation and revision. Define a uniqueness window, settlement deadline and compensation owner. If still open at the deadline, freeze writes and escalate to the receiver owner for closure evidence and current authority.

**Limit.** Local SQLite closure settles this observation only. Auditing supplies no retry grant.

[Next · A08](map.md#a08) · [Back to ten decisions](README.md#ten-decisions)

## A08

**Does a changed route still qualify?** Evaluator · Four calls fit the global limit. Is the third quote allowed?

<details>
<summary>A08-1 [Runnable in lab] · Reveal the check</summary>

The original passes at three calls and five units. Turn two changes quantity to text. A third quote and seven units exceed the attempt and six-unit spending caps.

```sh
PYTHONPATH=src python3 -B -m unittest -v test_trajectory
```

[src/agent_lab/trajectory.py](src/agent_lab/trajectory.py) · [test_trajectory.py](test_trajectory.py)

[Compare the changed turn with the original](TRACE.md#compare-a-conversation-against-a-tool-policy).

</details>

**A08-2 [Decision guide / Blueprint]** Freeze policy separately from cases. Compare actions, outcomes, refusals and effort, then perturb one field. Keep missing events unresolved.

**Limit.** A trace pair supplies no model reliability estimate.

[Next · A09](map.md#a09) · [Back to ten decisions](README.md#ten-decisions)

## A09

**What may a replacement do?** Human approver · A replacement has a read grant and shared tariff. Can it repeat the write?

<details>
<summary>A09-1 [Runnable in lab] · Reveal the check</summary>

Lookup of the original confirms. A conflicting receipt holds and a missing ID is inconclusive.

```sh
PYTHONPATH=src python3 -B -m unittest -v test_handoff
```

[benchmarks/handoff.py](benchmarks/handoff.py) · [test_handoff.py](test_handoff.py)



</details>

**A09-2 [Decision guide / Blueprint]** Send evidence, scope, remaining money and deadline. Authorize lookup or refuse. Set an unattended stop and require fresh approval for changed terms.

**Limit.** A handoff cannot transfer the original write grant.

[Next · A10](map.md#a10) · [Back to ten decisions](README.md#ten-decisions)

## A10

**Can recovery survive restart?** On-call engineer · Two reads lose their replies. Does restarting buy another attempt?

<details>
<summary>A10-1 [Runnable in lab] · Reveal the check</summary>

The persisted limit prevents a third read. A retained receipt permits recovery. Stale and missing deployment observations are separate incident controls.

```sh
PYTHONPATH=src python3 -B -m unittest -v test_breaker test_incident
```

[benchmarks/breaker.py](benchmarks/breaker.py) · [test_breaker.py](test_breaker.py) · [test_incident.py](test_incident.py)



</details>

**A10-2 [Decision guide / Blueprint]** Watch unresolved effects, denials and exhausted budgets. Contain writes, preserve a redacted timeline, reconcile and replay the assigned fix before reopening.

**Limit.** Process recovery alone cannot settle an old effect.

[Next · A01](map.md#a01) · [Back to ten decisions](README.md#ten-decisions)
