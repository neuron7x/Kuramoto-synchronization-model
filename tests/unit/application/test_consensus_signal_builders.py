# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Adapter selection and input precedence for the signal builders."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from analytics.regime.src.consensus.hncm_adapter import HNCMConsensusAdapter
from analytics.regime.src.consensus.hncm_neuro import NeuroConsensusAdapter
from application.microservices.hncm_consensus import build_signal_with_consensus
from application.microservices.neuro_consensus import build_signal_with_neuro_consensus, ews_to_vote
from domain.signals import SignalAction


def test_hncm_builder_honours_custom_adapter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Explicit thresholds and default construction yield their respective actions."""
    custom = HNCMConsensusAdapter(state_path=tmp_path / "explicit.json")
    default = HNCMConsensusAdapter(state_path=tmp_path / "default.json", buy_threshold=0.9)
    monkeypatch.setattr(
        "application.microservices.hncm_consensus.HNCMConsensusAdapter", lambda: default
    )
    evidence = SimpleNamespace(probability=0.75)

    with_custom = build_signal_with_consensus(
        symbol="SYNTH", ews_result=evidence, agent_scores={}, adapter=custom
    )
    with_default = build_signal_with_consensus(symbol="SYNTH", ews_result=evidence, agent_scores={})

    assert with_custom.action is SignalAction.BUY
    assert with_default.action is SignalAction.HOLD


def test_neuro_builder_honours_custom_adapter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Explicit thresholds and default construction yield their respective actions."""
    custom = NeuroConsensusAdapter(state_path=tmp_path / "explicit.json")
    default = NeuroConsensusAdapter(state_path=tmp_path / "default.json", buy_threshold=0.9)
    monkeypatch.setattr(
        "application.microservices.neuro_consensus.NeuroConsensusAdapter", lambda: default
    )
    evidence = SimpleNamespace(probability=0.75)

    with_custom = build_signal_with_neuro_consensus(
        symbol="SYNTH", ews_result=evidence, agent_scores={}, adapter=custom
    )
    with_default = build_signal_with_neuro_consensus(
        symbol="SYNTH", ews_result=evidence, agent_scores={}
    )

    assert with_custom.action is SignalAction.BUY
    assert with_default.action is SignalAction.HOLD


def test_neuro_vote_falls_back_when_probability_is_unavailable() -> None:
    """A probability of zero is evidence; a missing or null probability takes the fallback."""
    assert ews_to_vote("ews", SimpleNamespace(probability=0.0, ews_score=0.4)).score == -1.0
    assert ews_to_vote("ews", SimpleNamespace(probability=None, ews_score=0.4)).score == 0.4
    assert ews_to_vote("ews", SimpleNamespace(ews_score=0.4)).score == 0.4
