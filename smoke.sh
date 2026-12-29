#!/usr/bin/env bash
# Run from the checkout or extracted sdist with Python 3.12 and uv 0.13.5.
set -euo pipefail
unset PYTHONPATH PYTHONHOME
export UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONNOUSERSITE=1
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
uv build --out-dir "$work/dist"
mkdir "$work/suite"
tar -xzf "$work"/dist/*.tar.gz --strip-components=1 -C "$work/suite"
for entry in smoke.sh *.md *.py alerts.json benchmarks examples src; do
    diff -ru --exclude=__pycache__ "$entry" "$work/suite/$entry"
done
# Neither the checkout nor unpacked package may supply imports, including in children.
mv "$work/suite/src" "$work/excluded-src"
cd "$work/suite"
expect() {
    local expected=$1 status=0
    shift
    "$@" || status=$?
    test "$status" -eq "$expected"
}
for kind in wheel sdist; do
    if [[ $kind == wheel ]]; then artifact=("$work"/dist/*.whl); else artifact=("$work"/dist/*.tar.gz); fi
    uv venv --python 3.12 "$work/$kind"
    bin="$work/$kind/bin"
    uv pip install --python "$bin/python" --no-deps "${artifact[@]}"
    "$bin/python" -IB - <<'PY'
from pathlib import Path
import sysconfig
import agent_lab.cli as cli
path = Path(cli.__file__).resolve()
assert path.is_relative_to(Path(sysconfig.get_path("purelib")).resolve()), path
print("Installed CLI", path)
PY
    run="$work/$kind-run"
    "$bin/python" -B benchmarks/handoff.py recovery.py "$run" --inject
    check=("$bin/agent-lab" handoff "$run" --approval "$run/approval.json" --tariff "$run/tariff.json")
    expect 1 "${check[@]}" --calls "$run/conflict.jsonl" | grep -F 'lookup receipt_id mismatch'
    expect 2 "${check[@]}" --calls "$run/missing.jsonl" | grep -F 'missing lookup receipt_id'
    expect 0 "${check[@]}" | grep -Fx CONFIRMED
    expect 1 "$bin/agent-lab" audit examples/return.jsonl --budget 2 | grep -F 'call at or after grant revocation'
done
"$work/wheel/bin/python" -I -B -m unittest discover -s . -v
