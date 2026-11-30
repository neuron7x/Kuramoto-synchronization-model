#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Teeth for the metric binder and the completeness resolver.

Both modules exist because an adversarial pass over v2.0 (2026-07-29) showed
its two "substance" checks were spelling checks:

  * a claimed number was located by searching for its digits, so an artifact
    stating the OPPOSITE value passed;
  * a claim was COMPLETE when three strings were non-empty, so
    ``mechanism="x", fail_mode="y"`` passed.

The corpus below is that attack, frozen as regression.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from tools.evidence_protocol.falsifier import (
    Resolution,
    resolve,
    resolve_falsifier,
    resolve_mechanism,
)
from tools.evidence_protocol.metrics import MetricLocation, locate, locate_in_json, locate_in_text

# --- the smuggling corpus -------------------------------------------------


@pytest.mark.parametrize(
    ("label", "artifact"),
    [
        ("iso-timestamp", '{"generated_at": "2026-07-29T12:57:00Z"}'),
        ("other-quantity", '{"files": 257, "lines": 257000}'),
        ("unattributed-prose", "We ran the suite. It has 257 tests, trust us."),
        ("hex-substring", '{"sha256": "aa257bb0000"}'),
        ("longer-number", '{"tests_run": 1257}'),
        ("version-string", '{"version": "2.5.7-257"}'),
    ],
)
def test_digits_alone_never_bind_a_metric(label: str, artifact: str) -> None:
    finding = locate(artifact, "tests_run", 257.0)
    assert not finding.supports, f"{label} smuggled a number into evidence"


@pytest.mark.parametrize(
    ("label", "artifact"),
    [
        ("flat-json", '{"tests_run": 257}'),
        ("nested-json", '{"summary": {"totals": {"tests_run": 257}}}'),
        ("markdown-row", "| tests_run | 257 |"),
        ("key-value-line", "tests_run: 257"),
        ("spaced-name", "tests run 257 (collected)"),
    ],
)
def test_honest_carriers_bind(label: str, artifact: str) -> None:
    assert locate(artifact, "tests_run", 257.0).supports, label


def test_an_artifact_that_states_another_value_contradicts_the_claim() -> None:
    finding = locate('{"tests_failed": 257, "tests_run": 3}', "tests_run", 257.0)
    assert finding.location is MetricLocation.CONTRADICTED
    assert finding.observed == 3.0


def test_text_contradiction_is_reported_when_no_line_supports() -> None:
    finding = locate_in_text("tests_run 3\nsomething else\n", "tests_run", 257.0)
    assert finding.location is MetricLocation.CONTRADICTED
    assert finding.observed == 3.0


def test_a_supporting_line_beats_a_contradicting_one() -> None:
    """A document that says both is at least carrying the claim somewhere."""
    finding = locate_in_text("tests_run 3\ntests_run 257\n", "tests_run", 257.0)
    assert finding.location is MetricLocation.ADJACENT


def test_pointer_disambiguates_a_repeated_key() -> None:
    artifact = '{"before": {"coverage": 71}, "after": {"coverage": 99}}'
    assert locate(artifact, "coverage", 99.0, pointer="after.coverage").supports
    contradicted = locate(artifact, "coverage", 71.0, pointer="after.coverage")
    assert contradicted.location is MetricLocation.CONTRADICTED


def test_missing_pointer_path_is_absent_not_supported() -> None:
    finding = locate('{"after": {"coverage": 99}}', "coverage", 99.0, pointer="before.coverage")
    assert finding.location is MetricLocation.ABSENT


def test_boolean_json_values_are_not_numbers() -> None:
    assert locate_in_json('{"ok": true}', "ok", 1.0).location is MetricLocation.ABSENT


def test_float_comparison_uses_the_declared_tolerance() -> None:
    assert locate('{"rate": 0.30000000000000004}', "rate", 0.3).supports
    assert locate('{"rate": 0.31}', "rate", 0.3).location is MetricLocation.CONTRADICTED


def test_non_json_artifact_falls_back_to_adjacency() -> None:
    assert locate_in_json("not json at all", "x", 1.0) is None


# --- completeness resolution ---------------------------------------------


@pytest.fixture()
def tiny_repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "tool.py").write_text("VALUE = 1\n", encoding="utf-8")
    (root / "pkg").mkdir()
    (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (root / "test_real.py").write_text(
        "def test_floor_holds():\n    assert 99 >= 99\n", encoding="utf-8"
    )
    return root


def test_declared_but_missing_falsifier_is_dangling(tiny_repo: Path) -> None:
    resolution, detail = resolve_falsifier(tiny_repo, "test_absent.py::test_nothing")
    assert resolution is Resolution.DANGLING
    assert detail


def test_collectible_falsifier_resolves(tiny_repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # CI runs pytest via the virtualenv's absolute interpreter path.
    monkeypatch.setenv("PATH", str(tiny_repo))
    resolution, _ = resolve_falsifier(tiny_repo, "test_real.py::test_floor_holds")
    assert resolution is Resolution.RESOLVED


def test_undeclared_falsifier_is_named_as_such(tiny_repo: Path) -> None:
    assert resolve_falsifier(tiny_repo, None)[0] is Resolution.NOT_DECLARED
    assert resolve_falsifier(tiny_repo, "   ")[0] is Resolution.NOT_DECLARED


def test_collect_only_never_runs_the_falsifier(tiny_repo: Path) -> None:
    """Whether it PASSES is an evidence question; this axis only asks if it exists."""
    (tiny_repo / "test_failing.py").write_text(
        "def test_always_fails():\n    assert False\n", encoding="utf-8"
    )
    resolution, _ = resolve_falsifier(tiny_repo, "test_failing.py::test_always_fails")
    assert resolution is Resolution.RESOLVED
    ran = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "test_failing.py::test_always_fails"],
        cwd=str(tiny_repo),
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert ran.returncode == pytest.ExitCode.TESTS_FAILED
    assert "FAILED test_failing.py::test_always_fails" in ran.stdout


@pytest.mark.parametrize(
    ("ref", "expected"),
    [
        ("tool.py", Resolution.RESOLVED),
        ("pkg", Resolution.RESOLVED),
        ("python -m pkg", Resolution.RESOLVED),
        ("python tool.py", Resolution.RESOLVED),
        ("missing.py", Resolution.DANGLING),
        ("python -m nowhere.at.all", Resolution.DANGLING),
        ("python missing.py", Resolution.DANGLING),
        (None, Resolution.NOT_DECLARED),
    ],
)
def test_mechanism_reference_is_resolved_against_the_tree(
    tiny_repo: Path, ref: str | None, expected: Resolution
) -> None:
    assert resolve_mechanism(tiny_repo, ref)[0] is expected


def test_resolution_is_complete_only_when_both_sides_resolve(tiny_repo: Path) -> None:
    good = resolve(
        tiny_repo, falsifier_id="test_real.py::test_floor_holds", mechanism_ref="tool.py"
    )
    assert good.complete is True
    half = resolve(tiny_repo, falsifier_id="test_real.py::test_floor_holds", mechanism_ref=None)
    assert half.complete is False


# --- closing the survivors the probe found (2026-07-29) -------------------


def test_pointer_to_a_boolean_is_not_a_number() -> None:
    """A JSON `true` under the pointed key is not a measurement of 1."""
    finding = locate('{"gate": {"passed": true}}', "passed", 1.0, pointer="gate.passed")
    assert finding.location is MetricLocation.ABSENT


def test_structured_detail_names_the_pointer_that_resolved_it() -> None:
    """The reason string must say WHERE the number was found, not just that it was."""
    finding = locate('{"after": {"coverage": 99}}', "coverage", 99.0, pointer="after.coverage")
    assert finding.detail == "key 'after.coverage'"
    plain = locate('{"coverage": 99}', "coverage", 99.0)
    assert plain.detail == "key 'coverage'"


def test_a_named_line_without_any_number_is_absent_not_contradicted() -> None:
    finding = locate_in_text("tests_run: unknown\n", "tests_run", 257.0)
    assert finding.location is MetricLocation.ABSENT


def test_pointer_against_a_non_json_artifact_still_returns_a_finding() -> None:
    """Never None: callers read `.location`, and a None would crash the run."""
    finding = locate("tests_run 257", "tests_run", 257.0, pointer="a.b")
    assert finding.location is MetricLocation.ADJACENT


def test_resolution_works_under_this_repository_pytest_config() -> None:
    """A bare fixture repo hid a real defect: this repo's pytest.ini adds -q.

    With a second -q the collector prints a bare count and no node ids, and
    --continue-on-collection-errors makes a missing node exit 0 — so the first
    implementation called every real node DANGLING and every fake one RESOLVED
    by return code. Resolution must therefore be exercised against the actual
    configuration, not only against a clean temporary directory.
    """
    real = resolve_falsifier(
        Path("."),
        "tests/tools/test_evidence_protocol_metrics.py::test_collectible_falsifier_resolves",
    )
    assert real[0] is Resolution.RESOLVED

    fake = resolve_falsifier(
        Path("."), "tests/tools/test_evidence_protocol_metrics.py::test_this_does_not_exist"
    )
    assert fake[0] is Resolution.DANGLING


def _fake_collect(monkeypatch: pytest.MonkeyPatch, stdout: str, stderr: str = "", rc: int = 0) -> None:
    import subprocess as sp

    from tools.evidence_protocol import falsifier as module

    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda *_a, **_k: sp.CompletedProcess(args=[], returncode=rc, stdout=stdout, stderr=stderr),
    )


def test_either_not_found_marker_alone_means_dangling(monkeypatch: pytest.MonkeyPatch) -> None:
    """pytest emits these two markers independently across versions/configs."""
    _fake_collect(monkeypatch, "ERROR: not found: tests/x.py::test_absent\n")
    first = resolve_falsifier(Path("."), "tests/x.py::test_absent")
    assert first == (Resolution.DANGLING, "pytest could not resolve the node id")

    _fake_collect(monkeypatch, "(no match in any of [<Module x.py>])\n")
    second = resolve_falsifier(Path("."), "tests/x.py::test_absent")
    assert second == (Resolution.DANGLING, "pytest could not resolve the node id")


def test_a_zero_count_is_dangling_not_resolved(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_collect(monkeypatch, "collected 0 items\n")
    resolution, detail = resolve_falsifier(Path("."), "tests/x.py::test_absent")
    assert resolution is Resolution.DANGLING
    assert "no node" in detail


def test_a_collector_crash_is_unresolvable_not_dangling(monkeypatch: pytest.MonkeyPatch) -> None:
    """An interpreter that died tells us nothing about the node's existence."""
    _fake_collect(monkeypatch, "", stderr="INTERNALERROR\n", rc=3)
    assert resolve_falsifier(Path("."), "tests/x.py::test_x")[0] is Resolution.UNRESOLVABLE
