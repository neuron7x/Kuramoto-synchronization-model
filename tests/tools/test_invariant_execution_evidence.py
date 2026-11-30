# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Falsifiers for the invariant execution-evidence scorer.

Every test here attacks the property that makes the scorer worth having: a
carrier that merely *exists* must never score like a carrier that *ran green*.
If any of these pass while the scorer counts existence, the scorer is shape,
not substance.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from tools.invariant_execution_evidence import (
    JUnitReport,
    attestation_status,
    build_evidence,
    declared_test_paths,
    parse_junit,
    summarize,
)

REGISTRY_ONE_P0 = {
    "INV-X1": {"id": "INV-X1", "priority": "P0", "tests": "tests/physics/test_x.py"}
}


def _junit(cases: list[dict[str, str]]) -> str:
    body = []
    for case in cases:
        inner = ""
        if case.get("outcome") == "failure":
            inner = '<failure message="boom">trace</failure>'
        elif case.get("outcome") == "skipped":
            inner = '<skipped type="pytest.skip"/>'
        elif case.get("outcome") == "error":
            inner = '<error message="collect">trace</error>'
        body.append(
            f'<testcase classname="c" name="{case["name"]}" '
            f'file="{case["file"]}">{inner}</testcase>'
        )
    return f'<?xml version="1.0"?><testsuites><testsuite name="pytest">{"".join(body)}</testsuite></testsuites>'


def _write_junit(tmp_path: Path, cases: list[dict[str, str]]) -> Path:
    path = tmp_path / "junit.xml"
    path.write_text(_junit(cases), encoding="utf-8")
    return path


def _write_attestation(tmp_path: Path, commit: str, junit: Path | None) -> Path:
    path = tmp_path / "attestation.json"
    digest = (
        hashlib.sha256(junit.read_bytes()).hexdigest()
        if junit is not None and junit.exists()
        else ""
    )
    path.write_text(
        json.dumps({"commit": commit, "junit_sha256": digest, "command": "pytest"}),
        encoding="utf-8",
    )
    return path


def _head(monkeypatch: pytest.MonkeyPatch, sha: str) -> None:
    monkeypatch.setenv("GITHUB_SHA", sha)


# --------------------------------------------------------------------------
# Attestation gate: evidence that is not bound to this commit is not evidence.
# --------------------------------------------------------------------------


def test_missing_attestation_is_rejected(tmp_path: Path) -> None:
    status = attestation_status(tmp_path / "absent.json", tmp_path / "absent.xml")
    assert status["accepted"] is False
    assert status["reason"] == "NO_ATTESTATION"


def test_commit_mismatch_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _head(monkeypatch, "a" * 40)
    junit = _write_junit(tmp_path, [{"name": "t", "file": "tests/physics/test_x.py"}])
    attestation = _write_attestation(tmp_path, "b" * 40, junit)
    status = attestation_status(attestation, junit)
    assert status["accepted"] is False
    assert status["reason"] == "COMMIT_MISMATCH"


def test_swapped_junit_after_attestation_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _head(monkeypatch, "a" * 40)
    junit = _write_junit(tmp_path, [{"name": "t", "file": "tests/physics/test_x.py"}])
    attestation = _write_attestation(tmp_path, "a" * 40, junit)
    junit.write_text(
        _junit([{"name": "t2", "file": "tests/physics/test_x.py"}]), encoding="utf-8"
    )
    status = attestation_status(attestation, junit)
    assert status["accepted"] is False
    assert status["reason"] == "JUNIT_DIGEST_MISMATCH"


def test_accepted_attestation_round_trip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _head(monkeypatch, "c" * 40)
    junit = _write_junit(tmp_path, [{"name": "t", "file": "tests/physics/test_x.py"}])
    attestation = _write_attestation(tmp_path, "c" * 40, junit)
    status = attestation_status(attestation, junit)
    assert status["accepted"] is True
    assert status["reason"] == "ACCEPTED"


# --------------------------------------------------------------------------
# The core falsifier: existence must not score.
# --------------------------------------------------------------------------


def test_existing_but_unexecuted_file_is_not_green(monkeypatch: pytest.MonkeyPatch) -> None:
    """A declared path that exists on disk but never ran scores zero."""
    monkeypatch.setattr(
        "tools.invariant_execution_evidence.ROOT",
        Path("/"),
        raising=True,
    )
    rows = build_evidence(REGISTRY_ONE_P0, JUnitReport(files={}), evidence_accepted=True)
    row = rows[0]
    assert row.declared is True
    assert row.executed is False
    assert row.green is False


def test_unaccepted_evidence_zeroes_execution() -> None:
    report = JUnitReport(
        files={"tests/physics/test_x.py": {"run": 3, "failed": 0, "skipped": 0, "errors": 0}}
    )
    rows = build_evidence(REGISTRY_ONE_P0, report, evidence_accepted=False)
    assert rows[0].executed is False
    assert rows[0].green is False


# --------------------------------------------------------------------------
# Outcome semantics: skip is absence of evidence; failure is counter-evidence.
# --------------------------------------------------------------------------


def test_all_skipped_is_not_green(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tools.invariant_execution_evidence.ROOT", tmp_path)
    target = tmp_path / "tests" / "physics"
    target.mkdir(parents=True)
    (target / "test_x.py").write_text("", encoding="utf-8")
    report = JUnitReport(
        files={"tests/physics/test_x.py": {"run": 2, "failed": 0, "skipped": 2, "errors": 0}}
    )
    row = build_evidence(REGISTRY_ONE_P0, report, evidence_accepted=True)[0]
    assert row.executed is True
    assert row.green is False, "an all-skipped file must not count as proof"


def test_failure_is_not_green_and_is_reported_red(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tools.invariant_execution_evidence.ROOT", tmp_path)
    target = tmp_path / "tests" / "physics"
    target.mkdir(parents=True)
    (target / "test_x.py").write_text("", encoding="utf-8")
    report = JUnitReport(
        files={"tests/physics/test_x.py": {"run": 4, "failed": 1, "skipped": 0, "errors": 0}}
    )
    rows = build_evidence(REGISTRY_ONE_P0, report, evidence_accepted=True)
    assert rows[0].green is False
    assert summarize(rows)["red_p0"] == ["INV-X1"]


def test_partial_execution_of_declared_files_is_not_green(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tools.invariant_execution_evidence.ROOT", tmp_path)
    target = tmp_path / "tests" / "physics"
    target.mkdir(parents=True)
    (target / "test_a.py").write_text("", encoding="utf-8")
    (target / "test_b.py").write_text("", encoding="utf-8")
    registry = {
        "INV-Y1": {
            "id": "INV-Y1",
            "priority": "P0",
            "tests": "['tests/physics/test_a.py', 'tests/physics/test_b.py']",
        }
    }
    report = JUnitReport(
        files={"tests/physics/test_a.py": {"run": 5, "failed": 0, "skipped": 0, "errors": 0}}
    )
    row = build_evidence(registry, report, evidence_accepted=True)[0]
    assert row.executed is False
    assert row.unexecuted_files == ("tests/physics/test_b.py",)


def test_green_when_every_declared_file_ran_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tools.invariant_execution_evidence.ROOT", tmp_path)
    target = tmp_path / "tests" / "physics"
    target.mkdir(parents=True)
    (target / "test_x.py").write_text("", encoding="utf-8")
    report = JUnitReport(
        files={"tests/physics/test_x.py": {"run": 7, "failed": 0, "skipped": 1, "errors": 0}}
    )
    row = build_evidence(REGISTRY_ONE_P0, report, evidence_accepted=True)[0]
    assert row.green is True


# --------------------------------------------------------------------------
# Parsing and aggregation.
# --------------------------------------------------------------------------


def test_declared_test_paths_handles_scalar_and_inline_list() -> None:
    assert declared_test_paths("tests/a.py") == ("tests/a.py",)
    assert declared_test_paths("['tests/a.py', 'tests/b.py']") == (
        "tests/a.py",
        "tests/b.py",
    )
    assert declared_test_paths(None) == ()
    assert declared_test_paths("no paths here") == ()


def test_parse_junit_counts_outcomes(tmp_path: Path) -> None:
    junit = _write_junit(
        tmp_path,
        [
            {"name": "ok", "file": "tests/physics/test_x.py"},
            {"name": "bad", "file": "tests/physics/test_x.py", "outcome": "failure"},
            {"name": "skip", "file": "tests/physics/test_x.py", "outcome": "skipped"},
            {"name": "err", "file": "tests/physics/test_x.py", "outcome": "error"},
        ],
    )
    bucket = parse_junit(junit).files["tests/physics/test_x.py"]
    assert bucket["run"] == 4
    assert bucket["failed"] == 2  # failure + error
    assert bucket["skipped"] == 1
    assert bucket["errors"] == 1


def test_parse_junit_on_corrupt_xml_is_empty(tmp_path: Path) -> None:
    path = tmp_path / "junit.xml"
    path.write_text("<testsuites><testcase", encoding="utf-8")
    assert parse_junit(path).empty is True


def test_summary_ratios_are_measured_not_assumed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tools.invariant_execution_evidence.ROOT", tmp_path)
    target = tmp_path / "tests" / "physics"
    target.mkdir(parents=True)
    (target / "test_x.py").write_text("", encoding="utf-8")
    registry = {
        "INV-A": {"id": "INV-A", "priority": "P0", "tests": "tests/physics/test_x.py"},
        "INV-B": {"id": "INV-B", "priority": "P0"},
    }
    report = JUnitReport(
        files={"tests/physics/test_x.py": {"run": 2, "failed": 0, "skipped": 0, "errors": 0}}
    )
    summary = summarize(build_evidence(registry, report, evidence_accepted=True))
    assert summary["by_priority"]["P0"]["declaration_coverage"] == 0.5
    assert summary["by_priority"]["P0"]["green_coverage"] == 0.5
    assert summary["unbacked_p0"] == ["INV-B"]
