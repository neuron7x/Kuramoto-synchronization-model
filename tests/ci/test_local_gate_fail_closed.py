# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Negative controls for the local-gate ratchet and the gate wrapper.

The pre-push hook this feeds used to say "no local_gate.sh in this worktree;
skipping (nothing to enforce)" and let every push through — a gate whose
absence and whose success shared an exit code. These tests hold the replacement
to the opposite property: every way the gate can fail to establish an answer
must be reported as RED, never as a pass.

Each case drives ``check_local_gate_baseline.py`` against a synthetic tiny
suite, never against the real ``tests/ci``, so the guard neither recurses nor
takes minutes.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT: Path = Path(__file__).resolve().parents[2]
_RATCHET: Path = _ROOT / "scripts" / "ci" / "check_local_gate_baseline.py"
_GATE: Path = _ROOT / "scripts" / "ci" / "local_gate.sh"
_BASELINE: Path = _ROOT / "docs" / "LOCAL_GATE_BASELINE.json"

_PASSING = "def test_ok() -> None:\n    assert True\n"
_FAILING = "def test_bad() -> None:\n    assert False\n"


def _fake_suite(tmp_path: Path, body: str) -> Path:
    suite = tmp_path / "fakesuite"
    suite.mkdir()
    (suite / "test_fake.py").write_text(body, encoding="utf-8")
    return suite


def _run_ratchet(
    tmp_path: Path, suite: Path, known: dict[str, str] | None, *flags: str
) -> subprocess.CompletedProcess[str]:
    baseline = tmp_path / "baseline.json"
    if known is not None:
        baseline.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "recorded_utc": "2026-01-01T00:00:00Z",
                    "known_failures": known,
                }
            ),
            encoding="utf-8",
        )
    return subprocess.run(  # noqa: S603 - fixed argv, no shell
        [
            sys.executable,
            str(_RATCHET),
            "--baseline",
            str(baseline),
            "--root",
            str(tmp_path),
            "--tests-path",
            suite.name,
            "--markers",
            "",
            *flags,
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def test_ratchet_and_gate_are_present_and_executable() -> None:
    """The gate must exist in the tree; its absence is what used to be silent."""
    assert _RATCHET.is_file(), "scripts/ci/check_local_gate_baseline.py is missing"
    assert _GATE.is_file(), "scripts/ci/local_gate.sh is missing"


def test_committed_baseline_entries_all_carry_a_reason() -> None:
    """A frozen red without a stated reason is an unexplained allowance."""
    payload = json.loads(_BASELINE.read_text(encoding="utf-8"))
    known = payload["known_failures"]
    assert isinstance(known, dict)
    unexplained = [
        node for node, reason in known.items() if not isinstance(reason, str) or not reason.strip()
    ]
    assert not unexplained, f"frozen reds with no reason: {unexplained}"


def test_clean_suite_against_empty_ledger_passes(tmp_path: Path) -> None:
    """Control: with nothing red and nothing frozen the ratchet holds."""
    suite = _fake_suite(tmp_path, _PASSING)
    result = _run_ratchet(tmp_path, suite, {})
    assert result.returncode == 0, result.stdout + result.stderr


def test_tightening_legacy_ledger_writes_canonical_timestamp_metadata(tmp_path: Path) -> None:
    """A clean run pays off a legacy waiver without counting the write time as debt."""
    suite = _fake_suite(tmp_path, _PASSING)
    result = _run_ratchet(
        tmp_path, suite, {"fakesuite/test_fake.py::test_gone": "stale"}, "--write"
    )
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads((tmp_path / "baseline.json").read_text(encoding="utf-8"))
    assert payload["known_failures"] == {}
    assert payload["generated_at"].endswith("Z")
    assert "recorded_utc" not in payload


def test_new_red_is_rejected(tmp_path: Path) -> None:
    """A failure absent from the ledger fails the ratchet."""
    suite = _fake_suite(tmp_path, _FAILING)
    result = _run_ratchet(tmp_path, suite, {})
    assert result.returncode == 1, result.stdout + result.stderr
    assert "new red" in result.stdout


def test_stale_ledger_entry_is_rejected(tmp_path: Path) -> None:
    """A frozen red that now passes fails the ratchet until the ledger shrinks."""
    suite = _fake_suite(tmp_path, _PASSING)
    result = _run_ratchet(tmp_path, suite, {"fakesuite/test_fake.py::test_gone": "stale"})
    assert result.returncode == 1, result.stdout + result.stderr
    assert "stale" in result.stdout


def test_missing_baseline_is_unknown_not_pass(tmp_path: Path) -> None:
    """No ledger means the known-red set is unknown, which is not a pass."""
    suite = _fake_suite(tmp_path, _PASSING)
    result = _run_ratchet(tmp_path, suite, None)
    assert result.returncode == 3, result.stdout + result.stderr


def test_unrunnable_suite_is_unknown_not_pass(tmp_path: Path) -> None:
    """pytest failing to collect must exit 3, never 0."""
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"schema_version": 1, "known_failures": {}}), encoding="utf-8")
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [
            sys.executable, str(_RATCHET),
            "--baseline", str(baseline),
            "--root", str(tmp_path),
            "--tests-path", "no_such_suite",
            "--markers", "",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 3, result.stdout + result.stderr


@pytest.mark.parametrize("subject", ["scripts/ci/", "docs/LOCAL_GATE_BASELINE.json"])
def test_gate_wrapper_refuses_a_root_missing_its_prerequisites(
    tmp_path: Path, subject: str
) -> None:
    """local_gate.sh on a root without its inputs exits 3 and names them."""
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["bash", str(_GATE)],
        env={
            "LOCAL_GATE_ROOT": str(tmp_path),
            "PATH": "/usr/bin:/bin",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 3, result.stdout + result.stderr
    assert subject in result.stderr
