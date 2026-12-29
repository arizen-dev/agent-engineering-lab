# Check which window a metrics reader returns

The fictional thumbnail service stores one error report per window. Its cache still points to window 30, when 2 of 80 requests failed. The on-call engineer asks about window 31, when 4 of 80 failed. Both reports use evidence revision 6.

Your task is to change the reader without changing the [decision rule](triage.py). At 5% errors or higher the investigator needs a deployment report for the same scope. The service had no deployment change in either window.

## Change one lookup

Run the block from the lab root with CPython 3.12. Each investigation has a fresh allowance of two calls. Before running it, predict the decision and the tools charged for each window. Window 30 is your control.

Then replace `reports[cached]` with `reports.get(scope)` inside `read` and rerun the block. Which investigation should change? Try the repaired reader once more with `budget=1`.

```sh
python3 -ESB - <<'PY'
from investigation import run

cached = ("thumbnails", 30, 6)
current = ("thumbnails", 31, 6)
reports = {cached: (cached, 2, 80), current: (current, 4, 80)}

def read(tool, scope):
    if tool == "metrics":
        return reports[cached]
    if tool == "deployment":
        return (scope, False)
    raise ValueError(tool)

for target in (cached, current):
    decision, charged = run("conditional", target, read, budget=2)
    print(target[1], decision, *charged)
PY
```

<details>
<summary>Check the three runs and the repair</summary>

With the original reader, the investigator spends one call on each alert. The report for window 30 cannot establish the error rate for window 31.

```text
30 BELOW metrics
31 ABSTAIN metrics
```

With the repaired lookup and two calls available, the second report reaches exactly 5%. The deployment reader confirms there was no change, so the engineer should investigate the service.

```text
30 BELOW metrics
31 CHECK_SERVICE metrics deployment
```

With one call, the repaired reader produces the same printout as the original reader. This time the metrics match, but the investigator has no call left for deployment history. Inspect the scope returned by `read("metrics", current)` to distinguish the two reasons for abstaining.

Keep the scope stored in each report. Relabeling the old counts with the requested window would hide the failure. If the requested key is absent, the repaired lookup returns no report. Ask the metrics owner for that window before drawing a conclusion.

</details>

[Compare the read plans](incident.md) · [Return to the field map](map.md)
