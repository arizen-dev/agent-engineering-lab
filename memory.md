# When a new observation invalidates a plan

[Field map](map.md#choose-the-context) · [Bounded tool chooser](loop.py) · [Recover after a write](handoffs.md#decide-whether-to-retry)

A coordinator asks whether the room booked for a workshop has a projector. Your assistant can read the booking and the room inventory. It can report what it found. It cannot change the booking.

Start with a fixed lookup. Read the room number, then read the inventory for that room. What should the assistant do if the coordinator moves the workshop while the second read is in flight?

## Design the loop before choosing a model

| Step | What the supervisor checks | When to stop |
| --- | --- | --- |
| Observe | Record the booking ID, revision, room and provenance of the reply. Charge each inventory call, even a failed one. | No current booking or no permission to read it. |
| Choose | Ask what fact remains unknown for the current booking. Reuse an observation only if its dependencies still match. | No permitted call can resolve the gap within budget. |
| Act | Issue one scoped inventory read. Before reporting, compare the returned reference with the current assignment. | Report a supported answer or name the missing observation and owner. |

The old room’s inventory can be accurate and still be useless for the new question. Keep it in the attempt log. Remove it from the evidence used to answer. Preserve the request and the spent budget. A change of room grants no extra calls.

## Test a change of room

Booking 17 starts in Cedar at revision 4. Cedar has a projector. The booking service supplies the initial assignment and any update before the answer. You may make two inventory reads. If the booking moves to Pine, what would make “yes” a lucky guess?

Run this standalone simulation from the lab root with Python 3.12. The script models a trusted update arriving just after the first lookup. The booking feed is an input to the exercise. Only inventory calls count against this budget.

```sh
python3 -ESB - <<'PY'
original = (17, 4, "Cedar")
moved = (17, 5, "Pine")

def investigate(update, inventory, limit):
    current = original
    attempts = []
    for _ in range(limit):
        requested = current
        answer = inventory.get(requested[2])
        attempts.append((requested, answer))
        if len(attempts) == 1:
            current = update
        if requested != current:
            continue
        if answer is None:
            return "UNKNOWN", attempts
        return ("YES" if answer else "NO"), attempts
    return "LIMIT", attempts

for label, latest, pine, limit in [
    ("unchanged", original, False, 2),
    ("moved", moved, False, 2),
    ("coincidence", moved, True, 2),
    ("missing", moved, None, 2),
    ("spent", moved, False, 1),
]:
    result, trace = investigate(latest, {"Cedar": True, "Pine": pine}, limit)
    print(label, result, [ref[2] for ref, answer in trace])
PY
```

<details>
<summary>Grade the trace as well as the answer</summary>

| Case | Result | Charged reads | Decisive observation |
| --- | --- | --- | --- |
| Unchanged | YES | Cedar | Revision 4 still applies. |
| Moved | NO | Cedar, Pine | Revision 5 supersedes 4. Pine has no projector. |
| Coincidence | YES | Cedar, Pine | Pine independently confirms the answer. |
| Missing | UNKNOWN | Cedar, Pine | The current inventory is unavailable. Ask the room owner. |
| Spent | LIMIT | Cedar | The current inventory was never checked. Seek permission for another read. |

Compare a shortcut that always answers from the first read. It says yes five times. It gets two answers right and supports only one with current evidence. Count the unsupported yes on coincidence separately from the incorrect yes on moved. The bounded rule answers three cases and stops on two, spending eight reads versus five. Grade each run against the booking feed and inventory independently. A final message cannot establish which room was checked.

</details>

## Change one assumption

Give the spent case a second call. It can now resolve Pine. Give the missing case a third call without changing the source. It still stops at the missing record. Retrying an authoritative absence and waiting for a temporarily unavailable service require different policies. Here a missing value gives no reason for an automatic retry.

The rule is enough when there is one known dependency. If several equipment services cover different rooms, first try a directory keyed by room. Consider a planner only if it can resolve cases the directory misses without inventing access or exceeding a shared allowance. Replay the same booking changes and compare supported answers, wrong answers, justified stops and charged calls. Retain the rule on a tie.

This is a read-only simulation with a single ordered update and stable inventory. A real feed can be delayed. Without a trusted freshness check, qualify the answer by the observed revision or abstain. A [purchase with an uncertain outcome](handoffs.md#how-long-does-an-idempotency-key-protect-a-retry) needs durable evidence even when its old plan has been discarded.
