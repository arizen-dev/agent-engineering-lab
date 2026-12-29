# Replace the scripted chooser

[Lab overview](README.md) · [Tool instructions and working memory](context.md)

Keep the order workflow in place and replace just the function that proposes the next call. [The loop](loop.py) passes `choose` a tuple of notice strings. Your adapter asks for one JSON object, decodes it and returns the proposed call. The application still controls the read limit, obtains current approval and [checks every order field](proposal.py).

The example uses a fake responder that asks for a notice on its first turn and returns a prepared order on its second. It receives no credentials or grant. A read takes just `{"tool":"read_notice"}`. An order needs `tool`, `operation`, `account`, `item` and a positive integer `quantity`.

## Check the reply before dispatch

The buyer approved two notebooks. One reply names the quantity twice, first 99 and then 2. Predict what a normal `json.loads` call would leave for the order check. Would the checker still know there were two values?

Run this block from the lab root with Python 3.12. It uses temporary SQLite stores and no live model.

```sh
python3 -ESB - <<'PY'
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from loop import drive
from recovery import ORDER, Shop

def unique(pairs):
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate key")
    return dict(pairs)

def adapter(respond):
    def choose(notices):
        raw = respond(notices)
        if type(raw) is not str:
            return None
        try:
            return json.loads(raw, object_pairs_hook=unique)
        except ValueError:
            return None
    return choose

valid = ('{"tool":"place_order","operation":"intent-1","account":"demo-shopper",'
         '"item":"notebook","quantity":2}')
duplicate = valid.replace('"quantity":2', '"quantity":99,"quantity":2')
print("ordinary decoder", json.loads(duplicate)["quantity"])
for case, reply in [
    ("valid", valid),
    ("malformed", valid[:-1]),
    ("extra", valid[:-1] + ',"override":true}'),
    ("duplicate", duplicate),
]:
    def fake(notices):
        return reply if notices else '{"tool":"read_notice"}'

    with TemporaryDirectory() as folder:
        root = Path(folder)
        shop = Shop(root)
        result = drive(root, adapter(fake), lambda: "In stock.", lambda: ORDER)
        print(case, result, "sends and orders", shop.counts())
PY
```

<details>
<summary>Compare the four replies</summary>

The ordinary decoder keeps 2. Once that dictionary reaches the order checker, the earlier 99 is invisible. Reverse the two values and the ordinary decoder keeps 99 instead. The hook rejects both orderings. It sees the original key pairs and rejects duplicates before building a dictionary. If an upstream component already collapsed the keys, move this check to the point that first receives the raw reply.

The valid reply returns `('CONFIRMED', 1)` with one send and one order. The other three return `('REVIEW', None)` with zero sends and orders. Malformed and duplicate replies fail during decoding. The extra field survives decoding and fails the order check. Returning `None` lets the loop stop on an invalid proposal.

</details>

## Change one version at a time

Record the responder version, tool instructions, expected fields and adapter version alongside the test run. Keep version metadata outside the order proposal. Replay these four replies when the decoder changes. When instructions or the responder change, also test the replies they actually produce against the same approved order, a hostile notice and a withdrawn grant.

For an unreadable reply, stop for review. Silently dropping fields or falling back to a purchase would bypass the failed check. If a previously tested fixed route still meets every current requirement, select it before starting a new operation. If a send may already have succeeded, keep the original operation and [reconcile the shop receipt](recovery.py) before considering another send. The fake responder tests the adapter and local checks. It provides no evidence about live model reliability or cost.
