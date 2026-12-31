# When do you actually need agents?

A service starts returning errors. Should the on-call engineer check a recent deployment or investigate the service itself? You can automate that decision without letting a model choose what to do next.

Start with a **rule** when the facts are already in hand. Use a **workflow** when you can write down which fact to fetch next. Consider an **agent** when the next useful action depends on what the system discovers and a short set of branches keeps leaving important cases unresolved.

A useful test for an agent proposal is to give the existing workflow the same new tool. Does the agent still earn its place?

## Two alerts, one missing record

The [sample alerts](../alerts.json) cover two windows for the labels service. Window 21 has four errors in 100 requests. Window 22 has five. At **5% or above**, check the deployment record for the same service, window and revision. A change points the engineer toward the release. No change points toward the service. Neither observation establishes the cause.

Compare these approaches on both windows.

- **Rule** reads the metrics once. It can clear a quiet window. For a high error rate it has too little information to choose an investigation.
- **Workflow** reads the live deployment record when the threshold is met.
- **Chooser** proposes one read at a time based on the observations so far. A separate runner limits the choices to metrics, live deployment and archive. Each tool can run once. The existing [decision check](../triage.py) evaluates the evidence.
- **Patched workflow** gives the fixed workflow one extra branch. If the deployment check cannot settle a high alert, try the archive.

The [script](../choose_tools.py) simulates an archive by copying the deployment record before an outage. The chooser is scripted too. It lets you test the consequences of delegation without calling a model or a service.

## Take the live feed offline

Run from the checkout or extracted source archive with Python 3.12. Predict which routes can still direct the engineer in window 22. What should happen to window 21?

```sh
python3 -ESB choose_tools.py
python3 -ESB choose_tools.py --outage live
```

<details>
<summary>Compare the decisions and reads for window 22</summary>

| Route | Both sources available | Live feed down |
| --- | --- | --- |
| Rule | ABSTAIN · 1 | ABSTAIN · 1 |
| Workflow | CHECK_RELEASE · 2 | ABSTAIN · 2 |
| Chooser | CHECK_RELEASE · 2 | CHECK_RELEASE · 3 |
| Patched workflow | CHECK_RELEASE · 2 | CHECK_RELEASE · 3 |

The chooser recovers a decision the original workflow missed. So does one fallback branch. Both spend a read on the unavailable feed. In window 21 all four return `BELOW` after one read in both runs.

**Keep the patched workflow** if the archive is trusted and the third read is affordable. If no fallback is permitted, keep the original workflow and hand unresolved alerts to the on-call engineer.

</details>

## When the third read is useless

```sh
python3 -ESB choose_tools.py --outage live --reads 2
python3 -ESB choose_tools.py --outage stale
python3 -ESB choose_tools.py --outage both
```

The first run caps each investigation at two reads. In the second the live feed is down and the archive says a release changed, but for revision 2. The alert requires revision 3. In the last run both deployment sources are missing. Every route abstains on window 22 in all three runs. Window 21 still clears. Ask for current evidence before assigning a cause or taking action.

The cap here applies per window. The [shared-budget exercise](../incident.md#choose-a-plan-for-your-alerts) uses the same alerts to compare a batch limit and projected deadlines. These read counts say nothing about elapsed time or model fees.

## What would earn more autonomy?

Imagine the next incident spans several services. A trace may point to a dependency, a configuration change or a failed migration. Try a read-only agent if enumerating those paths keeps failing on fresh incidents.

Give it and the best fixed workflow the same sources, permissions, deadline and read budget. Withhold the incident resolutions. Have an operator judge which next checks the evidence supports. Count newly resolved cases, previously supported decisions lost, unsupported guesses, reads and time to handoff. Include stale records and incidents where the right answer is to stop.

Advance to a limited trial only if the chooser resolves more cases without losing a required decision, crossing a permission boundary or exceeding the agreed limits. If a small branch closes the gap, keep the branch. A decision to investigate never authorizes a rollback. For actions that change state, [check approval and what the receiver recorded](../handoffs.md).

[Compare agent patterns](../patterns.md) · [Return to the engineering map](../map.md) · [Try the timeout example](../README.md#try-it-in-60-seconds)
