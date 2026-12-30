# Add a case that changes a decision

For a small regression, start with [the matched alerts](test_incident.py). Keep five errors and raise the request count from 100 to 101. Which read can you skip? Compare both routes from the [lab root](README.md) on Linux with CPython 3.12. Use fictional inputs and run offline without credentials.

```sh
PYTHONPATH=src python3 -B -m unittest -v
```

1. **Define the expected decision.** Name the action, the person who can approve it, the strongest simple alternative and the observation that should change the outcome. Keep a fresh example for someone who has not seen the implementation.
2. **Change one fact.** For example, start with the redirect in [the stock test](test_availability.py). Keep the first notice and approval fixed. Remove the second notice and check for two reads, a review and zero orders on each stock-aware route. Keep the original successful case.
3. **Check the receiver.** Query a reopened store and compare the operation and full terms. Include refusals and missing observations in the denominator. For a retry, check the number of new effects after recovery and after replay. An unchanged total can hide a different buyer.
4. **Report the limit.** Separate a scripted choice from a model response, a local write from an external action and a correct stop from a completed purchase. Include the command, observed results and what would reverse your recommendation. Use fictional records only.

For a reproducible issue, include the revision, operating system, Python version, fictional input, command and expected and actual decisions. Keep sensitive reports out of public issues and follow [the security guidance](SECURITY.md). Contributions use the [MIT license](LICENSE).

## Check installed artifacts

From the checkout run `bash smoke.sh` with Python 3.12, Bash, tar, diff and uv 0.13.5 available locally. The script runs offline. It builds a source distribution and wheel, compares archived files and installs each artifact in its own temporary environment. It clears Python path overrides and moves the extracted package source out of reach. Each install must load the CLI from that environment's site-packages and reproduce the [trace](TRACE.md). The full suite runs once against the wheel, using tests from the archive.

## Refresh the diagrams

Edit the [alert comparison](figures/incident.d2) or [receiver sequence](figures/receipts.d2). The commands below overwrite the two tracked PNG files. Save any local changes before redrawing. Use D2 v0.7.1 on a machine with its Playwright driver and Chromium already installed. An empty cache can trigger a download. Skip the redraw for an offline first run. The PNG is included and Python does not need D2.

```sh
d2 validate figures/incident.d2
d2 -l elk figures/incident.d2 figures/incident.png
d2 validate figures/receipts.d2
d2 --layout=elk --elk-nodeNodeBetweenLayers=35 --scale=1 figures/receipts.d2 figures/receipts.png
```

Check each image at phone width on light and dark backgrounds. Read each text alternative alone. Match the alert totals against `python3 -ESB incident.py` and the shipment sequence against `python3 -ESB lab.py --case "two lost replies"`. A shipment record establishes what shipping recorded. A delivery claim needs separate evidence.

For the [delegation check](map.md#a05), compare the recorded calls with the trusted policy in [the trace exercise](TRACE.md#audit-delegated-work). Check the child total separately from the whole chain. Use the same offline prerequisites.

```sh
d2 --version
for src in figures/delegation.d2; do
  d2 validate "$src" &&
    d2 --layout=elk --elk-nodeNodeBetweenLayers=35 --scale=1 "$src" "${src%.d2}.png" || exit 1
done
```
