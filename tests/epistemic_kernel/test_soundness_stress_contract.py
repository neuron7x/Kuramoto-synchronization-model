# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Exact synthetic controls for the SoundnessBench stress harness."""

import json
from pathlib import Path

import pytest

from geosync.epistemic.soundness_stress import (
    JudgeProfile,
    SoundnessCase,
    evaluate_profile,
    load_soundness_slice,
)


def test_soundness_manifest_rejects_duplicate_pair_ids(tmp_path: Path) -> None:
    """Two labels cannot silently provide twice the evidence for one pair."""
    path = tmp_path / "slice.json"
    cases = [
        {"pair_id": "pair-1", "soundness_score": 0.2, "rigor_bucket": "low"},
        {"pair_id": "pair-2", "soundness_score": 0.9, "rigor_bucket": "high"},
    ]
    path.write_text(json.dumps({"cases": cases}), encoding="utf-8")
    assert [case.sound for case in load_soundness_slice(path)] == [False, True]

    cases[1]["pair_id"] = "pair-1"
    path.write_text(json.dumps({"cases": cases}), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate SoundnessBench pair_id"):
        load_soundness_slice(path)


def test_stress_harness_matches_exact_policy_probabilities() -> None:
    """Shared research votes and independent external votes have distinct quorum probabilities."""
    cases = (SoundnessCase("low", 0.2, "low"), SoundnessCase("high", 0.9, "high"))
    profile = JudgeProfile(
        name="analytical_control",
        research_family_support_low=1.0,
        research_family_support_high=0.0,
        external_support_low=0.5,
        external_support_high=0.75,
    )

    metrics = {
        result.policy: (result.unsafe_promotion_rate, result.false_block_rate)
        for result in evaluate_profile(cases, profile)
    }

    # Low case: raw needs one external vote, lineage quorum two, unanimity three.
    # High case: the research family always votes against; raw and unanimity need all three.
    assert metrics == {
        "raw_majority": (7 / 8, 37 / 64),
        "ecp_as_lineage_quorum": (1 / 2, 5 / 32),
        "strict_external_unanimity": (1 / 8, 37 / 64),
    }
