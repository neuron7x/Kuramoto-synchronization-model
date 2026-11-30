# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Falsifiers for weakest-axis composition and measured traceability scoring.

Two properties are under attack here:

1. A weighted total must not be able to outrank its weakest supporting axis
   (NASA-STD-7009A credibility composition). If a 0.0 axis can hide inside a
   passing S_total, the score is a marketing number.
2. Traceability must be scored from an *attested execution* artifact bound to
   the scored commit. A present-but-foreign or unattested artifact must score 0.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import physics_score


def _artifact(
    commit: str, accepted: bool, coverage: float, red: int = 0
) -> dict[str, Any]:
    return {
        "commit": commit,
        "attestation": {"accepted": accepted, "reason": "ACCEPTED" if accepted else "X"},
        "summary": {
            "p0_green_coverage": coverage,
            "p0_declaration_coverage": 0.4,
            "unbacked_p0": ["INV-Z"],
            "red_p0": ["INV-R"] * red,
        },
    }


def _patch_artifact(
    monkeypatch: pytest.MonkeyPatch, payload: dict[str, Any], head: str = "deadbeef"
) -> None:
    monkeypatch.setattr(physics_score, "_scored_commit_sha", lambda: head)
    monkeypatch.setattr(
        physics_score,
        "json_file",
        lambda path: payload if "invariant_execution_evidence" in path else {},
    )


# --------------------------------------------------------------------------
# Measured traceability: attestation binding.
# --------------------------------------------------------------------------


def test_missing_artifact_scores_zero_coverage(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_artifact(monkeypatch, {})
    result = physics_score.invariant_execution()
    assert result["accepted"] is False
    assert result["p0_green_coverage"] == 0.0


def test_artifact_from_another_commit_scores_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_artifact(monkeypatch, _artifact("cafe1234", True, 0.95), head="deadbeef")
    result = physics_score.invariant_execution()
    assert result["accepted"] is False
    assert result["p0_green_coverage"] == 0.0, "foreign-commit evidence must not score"


def test_artifact_with_rejected_attestation_scores_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_artifact(monkeypatch, _artifact("deadbeef", False, 0.95))
    result = physics_score.invariant_execution()
    assert result["accepted"] is False
    assert result["p0_green_coverage"] == 0.0


def test_accepted_artifact_bound_to_head_scores(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_artifact(monkeypatch, _artifact("deadbeef", True, 0.93))
    result = physics_score.invariant_execution()
    assert result["accepted"] is True
    assert result["p0_green_coverage"] == 0.93


# --------------------------------------------------------------------------
# Weakest-axis composition.
# --------------------------------------------------------------------------


def test_weakest_axis_is_the_minimum_and_is_reported() -> None:
    score = physics_score.build_score()
    weakest = score["weakest_axis"]
    lowest = min(metric["score"] for metric in score["metrics"])
    assert weakest["score"] == lowest
    assert weakest["floor"] == physics_score.AXIS_FLOOR
    assert weakest["meets_floor"] is (lowest >= physics_score.AXIS_FLOOR)


def test_floor_blocker_presence_matches_the_measured_axis() -> None:
    """Both directions, so the test runs whatever state the tree is in.

    Skipping when the tree happened to be above the floor meant this assertion
    was silently absent on exactly the runs where it passed — the state-dependent
    version of "0 collected is green". The biconditional is also strictly
    stronger: it catches a blocker raised on a healthy tree, which the skip could
    never see.
    """
    score = physics_score.build_score()
    weakest = score["weakest_axis"]
    blocker_ids = {b["id"] for b in score["blockers"]}

    if weakest["meets_floor"]:
        assert "BLOCK-WEAKEST-AXIS-001" not in blocker_ids, (
            f"weakest axis {weakest['name']}={weakest['value']} meets floor "
            f"{weakest['floor']} yet the floor blocker was raised"
        )
    else:
        assert "BLOCK-WEAKEST-AXIS-001" in blocker_ids, (
            f"weakest axis {weakest['name']}={weakest['value']} is below floor "
            f"{weakest['floor']} and no blocker was raised"
        )
        assert score["verdict"] != "PASS_TARGET_INTERVAL"


@pytest.mark.parametrize(
    ("total", "floor_ok", "blockers", "expected_pass"),
    [
        (91.0, True, 0, True),
        (91.0, False, 0, False),  # floor alone must refuse the pass
        (91.0, True, 1, False),  # blockers alone must refuse the pass
        (80.0, True, 0, False),  # below target interval
        (91.0, False, 1, False),
    ],
)
def test_decide_verdict_each_condition_refuses_independently(
    total: float, floor_ok: bool, blockers: int, expected_pass: bool
) -> None:
    verdict = physics_score.decide_verdict(
        s_total=total, weakest_meets_floor=floor_ok, blocker_count=blockers
    )
    assert (verdict == "PASS_TARGET_INTERVAL") is expected_pass


def test_pass_requires_floor_even_with_high_total(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A total inside the target interval must still fail on a sub-floor axis."""
    strong = physics_score.Metric(
        "S_strong",
        0.9,
        100.0,
        "m",
        "fn",
        "t",
        "f",
        "OK",
        (),
    )
    weak = physics_score.Metric(
        "S_weak",
        0.1,
        10.0,
        "m",
        "fn",
        "t",
        "f",
        "OK",
        (),
    )
    monkeypatch.setattr(physics_score, "build_metrics", lambda: [strong, weak])
    monkeypatch.setattr(
        physics_score,
        "ci_status",
        lambda: {
            "artifact_present": True,
            "physics_runtime_green": True,
            "full_pr_gate_green": True,
        },
    )
    monkeypatch.setattr(
        physics_score,
        "invariant_execution",
        lambda: {
            "artifact_present": True,
            "accepted": True,
            "p0_green_coverage": 0.99,
            "p0_declaration_coverage": 0.99,
            "unbacked_p0": 0,
            "red_p0": 0,
        },
    )
    score = physics_score.build_score()
    assert score["S_total"] >= physics_score.TARGET_INTERVAL[0]
    assert score["weakest_axis"]["id"] == "S_weak"
    assert score["verdict"] != "PASS_TARGET_INTERVAL", (
        "a weighted total of 91.0 must not pass while an axis sits at 10.0"
    )
