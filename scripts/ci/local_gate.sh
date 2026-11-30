#!/usr/bin/env bash
# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
#
# Local CI gate — the machine-enforced "green" for a repository whose hosted
# runners are not dependable. Invoked by the pre-push hook.
#
# FAIL-CLOSED BY CONSTRUCTION. A gate that cannot run its checks reports RED,
# never GREEN. Preconditions are asserted by name before any check runs, because
# "nothing to enforce" and "everything passed" must not share an exit code.
#
# tests/ci is not green today. Its red set is frozen in
# docs/LOCAL_GATE_BASELINE.json with a reason per entry and enforced as a
# monotone-down ratchet, so a NINTH red cannot hide among the known eight.
#
# Usage:  bash scripts/ci/local_gate.sh
#         LOCAL_GATE_ROOT=/some/tree bash scripts/ci/local_gate.sh
#
# Exit codes:
#   0  GREEN — every check ran and held
#   1  RED   — at least one check ran and failed
#   3  RED   — the gate could not establish its own preconditions
set -uo pipefail

ROOT="${LOCAL_GATE_ROOT:-$(git rev-parse --show-toplevel 2>/dev/null)}"
if [ -z "$ROOT" ] || [ ! -d "$ROOT" ]; then
  echo "LOCAL GATE: RED — cannot resolve a repository root (LOCAL_GATE_ROOT unset and not inside a work tree)." >&2
  exit 3
fi
cd "$ROOT" || { echo "LOCAL GATE: RED — cannot enter '$ROOT'." >&2; exit 3; }

PYBIN="python3"; command -v python3 >/dev/null 2>&1 || PYBIN="python"
if ! command -v "$PYBIN" >/dev/null 2>&1; then
  echo "LOCAL GATE: RED — no python interpreter on PATH." >&2
  exit 3
fi

# --- preconditions, reported by name rather than silently skipped -------------
missing=()
[ -d "$ROOT/scripts/ci" ]                                 || missing+=("scripts/ci/")
[ -d "$ROOT/tests/ci" ]                                   || missing+=("tests/ci/")
[ -f "$ROOT/scripts/ci/check_root_manifest.py" ]           || missing+=("scripts/ci/check_root_manifest.py")
[ -f "$ROOT/scripts/ci/generate_manifest.py" ]             || missing+=("scripts/ci/generate_manifest.py")
[ -f "$ROOT/MANIFEST.sha256" ]                             || missing+=("MANIFEST.sha256")
[ -f "$ROOT/scripts/ci/check_local_gate_baseline.py" ]    || missing+=("scripts/ci/check_local_gate_baseline.py")
[ -f "$ROOT/docs/LOCAL_GATE_BASELINE.json" ]              || missing+=("docs/LOCAL_GATE_BASELINE.json")
if [ "${#missing[@]}" -gt 0 ]; then
  echo "LOCAL GATE: RED — required paths absent: ${missing[*]}" >&2
  echo "  A gate with nothing to enforce is not a passing gate." >&2
  exit 3
fi

fail=0
unknown=0
step() { echo; echo "──▶ $*"; }
run()  { if "$@"; then echo "   ok"; else echo "   FAIL: $*"; fail=1; fi; }

step "verify the live root source manifest before running tests"
if ! "$PYBIN" scripts/ci/check_root_manifest.py; then
  echo "LOCAL GATE: RED — live root source manifest failed." >&2
  exit 1
fi
echo "   ok"

step "byte-compile every CI gate script (import/syntax integrity)"
run "$PYBIN" -m compileall -q scripts/ci

step "lint the tree (ruff)"
if command -v ruff >/dev/null 2>&1; then
  run ruff check .
elif "$PYBIN" -c "import ruff" >/dev/null 2>&1; then
  run "$PYBIN" -m ruff check .
else
  echo "   FAIL: ruff is not installed; the lint gate cannot run"
  fail=1
fi

step "ratchets (hygiene / skips / import architecture)"
run "$PYBIN" scripts/ci/check_code_hygiene.py
run "$PYBIN" scripts/ci/check_skip_ratchet.py
run "$PYBIN" scripts/ci/check_import_architecture.py

step "tests/ci red set vs docs/LOCAL_GATE_BASELINE.json"
"$PYBIN" scripts/ci/check_local_gate_baseline.py
case "$?" in
  0) echo "   ok" ;;
  3) echo "   UNKNOWN: the tests/ci red set could not be determined"; unknown=1 ;;
  *) echo "   FAIL: tests/ci red set moved"; fail=1 ;;
esac

echo
if [ "$unknown" -ne 0 ]; then
  echo "LOCAL GATE: RED — a check could not run. Unknown is not pass."
  exit 3
fi
if [ "$fail" -eq 0 ]; then
  echo "LOCAL GATE: GREEN"
  exit 0
fi
echo "LOCAL GATE: RED — push blocked. Fix the above before pushing."
exit 1
