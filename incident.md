# Investigate a service alert with a shared read budget

[Field map](map.md) · [Run the comparison](README.md#investigate-a-service-alert) · [Decision rule](triage.py) · [Read plans](investigation.py)

A checkout alert arrives. The on-call engineer wants a first place to look. You can read error counts and deployment history. You cannot change the service. Decide whether to send one investigator, split the reads between two workers or ask for better evidence.

## Plan before assigning work

The assignment is `("checkout", 14, 3)`. The numbers identify observation window 14 and evidence revision 3. Both tools accept the same assignment. The metrics tool returns its scope, errors and total requests. The deployment tool returns its scope and whether a deployment changed during that window.

Use this fictional team’s rule.

- Below 5% errors, report `BELOW`. This rule gives no reason to inspect a release. It says nothing about other alerts.
- At or above 5%, inspect matching deployment history. A change points to `CHECK_RELEASE`. An explicit report of no change points to `CHECK_SERVICE`.
- If a required report is missing, malformed or from a different scope, return `ABSTAIN`. Zero requests give no rate. A report of zero errors in 100 requests gives a valid rate.

One investigator can read metrics and decide whether the deployment history is worth fetching. Two workers can start both reads together because neither needs the other’s output to make the request. Both report to one coordinator. It owns the allowance and makes the final decision.

## Spend the budget once

Before running the comparison, predict what you could conclude from four errors in 100 requests with one call. Now add one error. Which evidence would you need, and which result could justify asking for it?

Run from the lab root with Python 3.12. Each row is a new investigation. The limit covers all workers in that row. The first command is a metrics-only baseline. The second permits two reads.

```sh
python3 -ESB incident.py --budget 1
python3 -ESB incident.py --budget 2
```

<details>
<summary>Compare the six alerts</summary>

| Case | Metrics | Deployment evidence | One read | Two reads allowed, either plan | Conditional / parallel reads at limit 2 |
|---|---|---|---|---|---|
| quiet | 4/100 | Changed | BELOW | BELOW | 1 / 2 |
| changed | 5/100 | Changed | ABSTAIN | CHECK_RELEASE | 2 / 2 |
| steady | 5/100 | Unchanged | ABSTAIN | CHECK_SERVICE | 2 / 2 |
| stale | 5/100 | Changed, revision 2 | ABSTAIN | ABSTAIN | 2 / 2 |
| no_metrics | Missing | Changed | ABSTAIN | ABSTAIN | 1 / 2 |
| no_traffic | 0/0 | Unchanged | ABSTAIN | ABSTAIN | 1 / 2 |

With one call, both plans spend it on metrics. That answers one alert and leaves five undecided. Two of those five could be routed with a second read. The other three lack usable evidence even at the larger budget.

<img src="figures/incident.png" width="378" alt="Six alerts, two calls allowed per alert. Conditional reads six metrics reports and three deployment reports. Parallel reads six of each. Both yield one below threshold, one release check, one service check and three abstentions.">

Compare the two plans from top to bottom. On a quiet alert, missing metrics and a window without traffic, the extra deployment lookup cannot change the route. [Full diagram](figures/incident.png) · [D2 source](figures/incident.d2)

With two calls available, the conditional workflow uses **9 reads**. The parallel plan uses **12**. Each makes the same three recommendations, including the below-threshold result, and abstains three times. One worker saves three reads here. If every alert required two reports, that advantage would disappear.

</details>

## Choose a plan for your alerts

A label service reports four errors in 100 requests in window 21 and five in 100 in window 22. Both reports match the assigned revision. Both windows have deployment changes. The team investigates a release only when the error rate reaches 5% and a matching deployment report shows a change.

Suppose a metrics read takes 60 ms and a deployment read takes 45 ms. One worker reads metrics first, then checks deployments if needed. Two workers can start both reads together. **Which plan would you choose** with four reads for the batch and 105 ms per alert? Try a 104 ms deadline, then keep that deadline and allow just three reads.

Run the [workload comparison](workload.py) from the source directory with Python 3.12. It uses the [same two read plans](investigation.py) on the [same evidence](alerts.json). Only the limits change.

```sh
python3 -ESB workload.py alerts.json
work=$(mktemp -d)
python3 -ESB - "$work" <<'PY'
import json, sys
from pathlib import Path
batch = json.loads(Path("alerts.json").read_text())
for name, limit in [("tighter", 4), ("fewer", 3)]:
    batch.update(deadline_ms=104, max_reads=limit)
    (Path(sys.argv[1]) / (name + ".json")).write_text(json.dumps(batch))
PY
python3 -ESB workload.py "$work/tighter.json"
python3 -ESB workload.py "$work/fewer.json"
```

<details>
<summary>Compare the hand calculation with the last line of each run</summary>

Both plans return `BELOW` for window 21 and `CHECK_RELEASE` for window 22. The first alert needs only metrics. The second needs both reports.

| Plan | Reads for 21 + 22 | Projected time for 21 | Projected time for 22 |
|---|---:|---:|---:|
| Conditional | 1 + 2 = 3 | 60 ms | 60 + 45 = 105 ms |
| Parallel | 2 + 2 = 4 | 60 ms | 60 ms |

At 105 ms choose `CONDITIONAL`. It meets the deadline exactly and saves a read. At 104 ms choose `PARALLEL` if you have four reads. With only three, `HOLD`. One plan misses the deadline and the other needs an extra read.

These times are **projections** from the input. Parallel reads start together in the calculation and finish when the slower one returns. If the second worker has to queue, measure the delay before relying on the result.

</details>

### Bring another workload

Copy `alerts.json`. Set a positive integer read limit for the batch and an inclusive deadline in milliseconds for each alert. Use one row per service and window. Specify the required revision and each report's observed revision separately. Enter positive durations for the two reads, including the cost in time of a failed lookup.

Set `deployment` to `null` in window 22. Both plans must abstain on that alert. Restore it and set only window 21’s `deployment` to `null`. The first alert still needs just the error rate. A parallel worker still pays for that extra read. Try a stale revision in the [handoff exercise](#review-a-stale-handoff).

The comparison runs both plans in full offline. It qualifies a plan only when every alert has a decision by its deadline and total reads fit the limit. Fewer reads win, with ties going to the conditional plan. A completed comparison exits 0 even on `HOLD`. Invalid input exits 2. A real supervisor must enforce limits **before** dispatch and check the recommendations against independent incident records.

## Review a stale handoff

You are checking checkout window 14, evidence revision 3. Five of 100 requests failed. At 5% or higher you need matching deployment history to recommend a route. Below 5% the metrics alone suffice. The deployment worker reports a change for the same service and window, but its report is from revision 2. A colleague suggests joining on the service and window alone. Decide whether to name the release as the next place to look. Then obtain the revision 3 report with the same change recorded. What if only four requests had failed?

```sh
python3 -ESB incident.py --case stale
python3 -ESB incident.py --case changed
```

The first answer is `ABSTAIN`. With revision 3, it becomes `CHECK_RELEASE`. Matching reports justify an investigation, not a conclusion that a release caused the errors. The CLI shows the fixture to the observer. Each plan gets only the responses it requests.

What if an old report always says “changed” but the current one says “unchanged”? Compare the shortcut with the actual check. Then move just below the threshold.

```sh
python3 -ESB - <<'PY'
from triage import decide
target = ("checkout", 14, 3)
old = (("checkout", 14, 2), True)
current = (target, False)
for errors in (5, 4):
    metrics = (target, errors, 100)
    # This shortcut discards the revision supplied by the worker.
    shortcut = (target, old[1])
    print(errors, [decide(target, metrics, row) for row in (shortcut, old, current)])
PY
```

<details>
<summary>Check the shortcut and the unchanged control</summary>

At five errors, the shortcut says `CHECK_RELEASE`. Keeping the stale scope gives `ABSTAIN`. The current report says `CHECK_SERVICE`. At four errors all three give `BELOW` because deployment history is unnecessary. The lab trusts the source labels. A worker that mislabels an old report as current defeats this comparison. In a real system, verify the record against the source before relying on it.

</details>

## Inspect the supervisor

Open [investigation.py](investigation.py). The supervisor admits zero, one or two calls before a worker can spend them. A failed read still costs one call. With fewer than two slots the parallel plan cannot launch both tools. With zero it abstains. The printed tool list shows plan order, not completion order.

```sh
python3 -ESB incident.py --case changed --budget 0
python3 -ESB -m unittest -v test_investigation
```

The concurrency test makes each worker wait until both have arrived. This checks that the reads can overlap. It does not measure a speedup. The supervisor waits for both submitted reads, even if the metric alone would have settled the question. A blocked tool can delay the whole result. A call allowance does not impose a time limit.

## Hand the result to an operator

For the stale case you can write, “Checkout window 14, requested revision 3. Five errors in 100 requests. The deployment report covers revision 2. Both reads used. Ask the deployment owner for revision 3 before choosing a route.” If a correction changes the assigned snapshot, open a fresh comparison. Keep the prior result for the incident record. No worker gets to grant itself another read.

For a real pilot, preserve the assigned cohort and record decisions, failed reads, elapsed time, missed deadlines and reviewer minutes per alert. Compare the same sources under the same authorization. Start with one worker. Try parallel reads when both sources are usually needed and waiting for them in sequence misses a decision deadline. Retain the split only if measured timely, correct decisions improve enough to justify the extra calls. Stop on a wrong-scope recommendation. Keep a person responsible for any operational change.

[Repair a metrics reader](practice.md) · [Compare a case where a tool writes](README.md#start-with-one-timeout) · [Design a new test](CONTRIBUTING.md)
