# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Evidence and negative controls for the numeric veto battery."""

from collections.abc import Callable
from types import SimpleNamespace

import pytest

from runtime import hyperdirect_veto_falsifier
from runtime.hyperdirect_veto_falsifier import AttackResult


def test_battery_preserves_decisions_and_trial_evidence() -> None:
    """Every successful check retains its diagnostic and exposes the documented boundary."""
    results = {result.rung: result for result in hyperdirect_veto_falsifier.run_battery()}

    assert not any(result.broken for result in results.values())
    assert {rung for rung, result in results.items() if result.boundary} == {"A2-channel-split"}
    assert "5000 trials" in results["A7-safety-monotonicity"].detail
    assert "4000 trials" in results["A8-determinism"].detail


@pytest.mark.parametrize(
    ("probe", "decisions", "broken"),
    [
        (hyperdirect_veto_falsifier.a2_channel_split_dilution, (False, False), False),
        (hyperdirect_veto_falsifier.a5_float_precision_boundary, (True, True), True),
    ],
)
def test_probes_detect_only_their_defined_transition(
    monkeypatch: pytest.MonkeyPatch,
    probe: Callable[[], AttackResult],
    decisions: tuple[bool, bool],
    broken: bool,
) -> None:
    """Two vetoes cannot confirm dilution; passing at the ceiling alone breaks its contract."""
    observations = iter(decisions)
    monkeypatch.setattr(
        hyperdirect_veto_falsifier.HyperdirectVeto,
        "evaluate",
        lambda self, conflict, evidence_margin: SimpleNamespace(passed=next(observations)),
    )

    result = probe()

    assert result.boundary is False
    assert result.broken is broken
