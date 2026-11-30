#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Local-gate failure ratchet — fail-closed, monotone-down red ledger.

``tests/ci`` is not green today. Freezing that fact in a ledger is what makes a
pre-push gate usable at all: without it the gate is either permanently red (so
everyone bypasses it) or absent (so nothing is enforced). The ledger records
exactly which node ids are allowed to be red **and why**, and enforces that the
set may only shrink:

* a failure not in the ledger      -> RED (a regression entered)
* a ledger entry that now passes   -> RED (the ledger is stale; tighten it)
* pytest could not run its suite   -> RED (unknown is not pass)

Usage::

    python scripts/ci/check_local_gate_baseline.py
    python scripts/ci/check_local_gate_baseline.py --write        # pay debt DOWN
    python scripts/ci/check_local_gate_baseline.py --write --accept-new \\
        --reason "why this red is deliberately frozen"

Exit codes::

    0  — the red set equals the ledger
    1  — a new red entered, or the ledger is stale
    3  — the gate could not establish what the red set is
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BASELINE = ROOT / "docs" / "LOCAL_GATE_BASELINE.json"
DEFAULT_TESTS = "tests/ci"
DEFAULT_MARKERS = "not slow and not heavy_math and not nightly"

# ``FAILED tests/x.py::test_y - AssertionError: ...`` / ``ERROR tests/x.py::test_y``
_SUMMARY = re.compile(r"^(?:FAILED|ERROR)\s+(\S+?)(?:\s+-\s.*)?$")

# pytest exit codes: 0 all passed, 1 tests failed, 2 interrupted, 3 internal
# error, 4 usage error, 5 no tests collected. Only 0 and 1 mean "the suite ran
# and we know its red set"; every other code leaves the red set unknown, and an
# unknown red set must never be reported as a held ratchet.
_CONCLUSIVE_EXIT_CODES = frozenset({0, 1})


class GateUnknown(RuntimeError):
    """The red set could not be determined. Never downgrade this to a pass."""


def collect_failures(root: Path, tests_path: str, markers: str) -> set[str]:
    """Run the suite and return the set of failing/erroring node ids."""
    proc = subprocess.run(  # fixed argv, no shell
        [
            sys.executable, "-m", "pytest", tests_path,
            "-q", "--tb=no", "-rfE", "-p", "no:cacheprovider",
            "-p", "no:randomly", "--maxfail=0", "-m", markers,
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode not in _CONCLUSIVE_EXIT_CODES:
        raise GateUnknown(
            f"pytest exited {proc.returncode} on '{tests_path}'; the red set is "
            f"unknown, which is not the same as empty.\n"
            f"--- stdout tail ---\n{proc.stdout[-4000:]}\n"
            f"--- stderr tail ---\n{proc.stderr[-2000:]}"
        )
    failures = {
        m.group(1)
        for line in proc.stdout.splitlines()
        if (m := _SUMMARY.match(line.strip()))
    }
    if proc.returncode == 1 and not failures:
        raise GateUnknown(
            "pytest reported failure but no FAILED/ERROR line was parsed; the "
            "summary format changed and this ratchet would silently pass.\n"
            f"--- stdout tail ---\n{proc.stdout[-4000:]}"
        )
    return failures


def load_baseline(path: Path) -> dict[str, str]:
    if not path.exists():
        raise GateUnknown(
            f"baseline '{path}' is absent; a ratchet with no ledger cannot say "
            f"which reds are known, so it must not pass."
        )
    payload = json.loads(path.read_text(encoding="utf-8"))
    # Timestamps are metadata. Ledgers written before generated_at used recorded_utc.
    known = payload.get("known_failures")
    if not isinstance(known, dict):
        raise GateUnknown(f"'{path}' has no 'known_failures' object.")
    return known


def write_baseline(path: Path, known: dict[str, str]) -> None:
    payload = {
        "_doc": (
            "Node ids in tests/ci that are allowed to be red, each with the reason it "
            "is frozen. Enforced by scripts/ci/check_local_gate_baseline.py and run "
            "from scripts/ci/local_gate.sh (pre-push). The set may only shrink: a new "
            "red fails the gate, and a listed entry that starts passing fails it too "
            "until the ledger is tightened with --write."
        ),
        "schema_version": 1,
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "known_failures": dict(sorted(known.items())),
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    parser.add_argument("--tests-path", default=DEFAULT_TESTS)
    parser.add_argument("--markers", default=DEFAULT_MARKERS)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--write", action="store_true", help="tighten the ledger")
    parser.add_argument(
        "--accept-new",
        action="store_true",
        help="with --write, permit the ledger to GROW (requires --reason)",
    )
    parser.add_argument("--reason", default="", help="why a newly frozen red is acceptable")
    args = parser.parse_args()

    try:
        known = load_baseline(args.baseline) if args.baseline.exists() else {}
        if not args.write:
            known = load_baseline(args.baseline)
        current = collect_failures(args.root, args.tests_path, args.markers)
    except GateUnknown as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 3

    new = sorted(current - set(known))
    stale = sorted(set(known) - current)

    if args.write:
        if new and not args.accept_new:
            print(
                "ERROR: --write would GROW the ledger; this ratchet only pays debt down.\n"
                + "\n".join(f"  + {n}" for n in new)
                + "\n  Fix the regression, or rerun with --accept-new --reason '<why>'.",
                file=sys.stderr,
            )
            return 1
        if new and not args.reason.strip():
            print("ERROR: --accept-new requires a non-empty --reason.", file=sys.stderr)
            return 1
        merged = {node: known[node] for node in known if node in current}
        for node in new:
            merged[node] = args.reason.strip()
        write_baseline(args.baseline, merged)
        print(
            f"Local-gate ledger written: {len(merged)} known reds "
            f"({len(new)} added, {len(stale)} removed)."
        )
        return 0

    if new:
        print("ERROR: new red in tests/ci (the local-gate ledger only shrinks):")
        for node in new:
            print(f"  + {node}")
        print(
            "Fix it, or freeze it deliberately:\n"
            "  python scripts/ci/check_local_gate_baseline.py --write --accept-new "
            "--reason '<why this red is acceptable>'"
        )
        return 1

    if stale:
        print("ERROR: the local-gate ledger is stale — these are green now:")
        for node in stale:
            print(f"  - {node}")
        print("Tighten it:\n  python scripts/ci/check_local_gate_baseline.py --write")
        return 1

    print(f"Local-gate ratchet held: {len(current)} known reds, 0 new (target 0).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
