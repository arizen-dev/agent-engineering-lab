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
