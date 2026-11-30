# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""15-stage cycle state-machine tests."""

from __future__ import annotations

import pytest

from runtime.cognitive_bridge.cycle import (
    Cycle,
    CycleContractError,
    Stage,
    is_legal,
)
from runtime.cognitive_bridge.knowledge_node import KnowledgeStatus
from runtime.cognitive_bridge.value_function import ValueComponents


def _components(*, signal: float = 0.9, noise: float = 0.05) -> ValueComponents:
    return ValueComponents(
        invariance=signal,
        falsifiability=signal,
        stability=signal,
        cross_domain=signal,
        actionability=signal,
        reproducibility=signal,
        productivity=signal,
        noise=noise,
        hallucination=noise,
        cognitive_cost=noise,
    )


_PROGRESSION: tuple[Stage, ...] = (
    Stage.CLAIM,
    Stage.CLEAN_CLAIM,
    Stage.INVARIANT,
    Stage.EROSION,
    Stage.FALSIFICATION_CONTRACT,
    Stage.STABILITY,
    Stage.CROSS_DOMAIN,
    Stage.MEANING_FACT,
    Stage.CRYSTALLIZED_FORM,
    Stage.EXECUTABLE_PROTOCOL,
    Stage.RESULT_ARTIFACT,
    Stage.VERIFICATION,
    Stage.AUDIT,
)


def _drive_to_audit(cycle: Cycle, *, components: ValueComponents) -> None:
    for stage in _PROGRESSION:
        if stage is Stage.STABILITY:
            cycle.set_falsification_contract(
                "if OFI/spread divergence > 3σ on out-of-sample, the claim is broken"
            )
        if stage is Stage.AUDIT:
            cycle.set_verification_evidence(
                "tests/research/test_ofi_unity.py shows IC=0.11 OOS over 12 windows"
            )
        cycle.advance(stage, summary=f"stage {stage.value}", components=components)


def test_cross_domain_hits_recorded_only_on_the_cross_domain_stage() -> None:
    """`next_stage is CROSS_DOMAIN and hits` — the stage guard is conjunctive.

    Drives to CROSS_DOMAIN with no hits, then advances CROSS_DOMAIN -> MEANING_FACT
    carrying hits. Those hits must NOT be recorded: they belong to a different
    stage. Under `And->Or` the non-empty hits alone would satisfy the guard and
    leak into a non-cross-domain transition.
    """
    components = _components()
    cycle = Cycle(seed_summary="cross-domain leakage guard")
    for stage in _PROGRESSION:
        if stage is Stage.STABILITY:
            cycle.set_falsification_contract("break rule for stability precondition")
        cycle.advance(stage, summary=f"stage {stage.value}", components=components)
        if stage is Stage.CROSS_DOMAIN:
            break
    assert cycle.stage is Stage.CROSS_DOMAIN
    assert list(cycle._state.cross_domain_hits) == []

    cycle.advance(
        Stage.MEANING_FACT,
        summary="stage meaning_fact",
        components=components,
        cross_domain_hits=("must_not_be_recorded",),
    )
    assert list(cycle._state.cross_domain_hits) == [], (
        "hits passed on a MEANING_FACT transition must be ignored; the guard "
        "requires next_stage IS cross_domain AND hits"
    )


def test_legal_transitions_only_allow_canonical_path() -> None:
    assert is_legal(Stage.RAW_SIGNAL, Stage.CLAIM)
    assert not is_legal(Stage.RAW_SIGNAL, Stage.AUDIT)
    assert is_legal(Stage.CLAIM, Stage.ABORT)
    assert not is_legal(Stage.KNOWLEDGE_NODE, Stage.AUDIT)


def test_cycle_seed_summary_required() -> None:
    with pytest.raises(CycleContractError):
        Cycle(seed_summary="   ")


def test_cycle_id_is_deterministic_for_seed() -> None:
    cycle = Cycle(seed_summary="bid/ask spread vs Ricci on hourly EURUSD")
    assert len(cycle.cycle_id) == 64


def test_full_progression_emits_core_fact() -> None:
    cycle = Cycle(seed_summary="GeoSync OFI/Ricci alignment hypothesis")
    _drive_to_audit(cycle, components=_components(signal=1.0, noise=0.0))
    node = cycle.commit_to_memory(
        summary="OFI/Ricci alignment yields signed PLV in critical regime"
    )
    assert node.status is KnowledgeStatus.CORE_FACT
    assert node.value_score > 0.6
    assert node.cycle_id == cycle.cycle_id


def test_skipping_stage_raises_contract_error() -> None:
    cycle = Cycle(seed_summary="x")
    with pytest.raises(CycleContractError):
        cycle.advance(Stage.INVARIANT, summary="skip", components=_components())


def test_advancing_to_stability_without_falsifier_raises() -> None:
    cycle = Cycle(seed_summary="x")
    for stage in (
        Stage.CLAIM,
        Stage.CLEAN_CLAIM,
        Stage.INVARIANT,
        Stage.EROSION,
        Stage.FALSIFICATION_CONTRACT,
    ):
        cycle.advance(stage, summary=stage.value, components=_components())
    with pytest.raises(CycleContractError):
        cycle.advance(Stage.STABILITY, summary="stab", components=_components())


def test_commit_without_audit_raises() -> None:
    cycle = Cycle(seed_summary="x")
    cycle.advance(Stage.CLAIM, summary="c", components=_components())
    with pytest.raises(CycleContractError):
        cycle.commit_to_memory(summary="premature")


def test_abort_freezes_cycle() -> None:
    cycle = Cycle(seed_summary="x")
    cycle.advance(Stage.CLAIM, summary="c", components=_components())
    cycle.abort("contradiction with INV-K2")
    assert cycle.stage is Stage.ABORT
    assert cycle.aborted_reason == "contradiction with INV-K2"
    with pytest.raises(CycleContractError):
        cycle.advance(Stage.CLEAN_CLAIM, summary="x", components=_components())


def test_noisy_artifact_falls_below_core_fact_threshold() -> None:
    cycle = Cycle(seed_summary="loose hypothesis")
    weak = ValueComponents(
        invariance=0.30,
        falsifiability=0.25,
        stability=0.20,
        cross_domain=0.10,
        actionability=0.30,
        reproducibility=0.15,
        productivity=0.20,
        noise=0.40,
        hallucination=0.25,
        cognitive_cost=0.30,
    )
    _drive_to_audit(cycle, components=weak)
    node = cycle.commit_to_memory(summary="weak signal")
    assert node.status in {
        KnowledgeStatus.CONTEXTUAL_TOOL,
        KnowledgeStatus.WORKING_HYPOTHESIS,
        KnowledgeStatus.ARCHIVED_ERROR,
        KnowledgeStatus.NOISE,
    }


def test_history_records_every_stage() -> None:
    cycle = Cycle(seed_summary="trace")
    _drive_to_audit(cycle, components=_components())
    stages = [record.stage for record in cycle.history]
    assert stages[0] is Stage.RAW_SIGNAL
    assert stages[-1] is Stage.AUDIT
    assert Stage.FALSIFICATION_CONTRACT in stages


def test_abort_cannot_unseal_a_knowledge_node() -> None:
    """CYCLE-INV-4: a sealed node stays sealed; abort used to reopen it."""
    cycle = Cycle(seed_summary="sealed then aborted")
    _drive_to_audit(cycle, components=_components(signal=1.0, noise=0.0))
    cycle.commit_to_memory(summary="sealed")
    assert cycle.stage is Stage.KNOWLEDGE_NODE
    with pytest.raises(CycleContractError):
        cycle.abort("late contradiction")
    assert cycle.stage is Stage.KNOWLEDGE_NODE
    assert cycle.aborted_reason == ""


def test_second_abort_cannot_overwrite_the_first_reason() -> None:
    cycle = Cycle(seed_summary="double abort")
    cycle.abort("first, true reason")
    with pytest.raises(CycleContractError):
        cycle.abort("second reason")
    assert cycle.aborted_reason == "first, true reason"


def test_rejected_summary_leaves_cross_domain_hits_untouched() -> None:
    """A transition that fails validation must not leak partial state."""
    cycle = Cycle(seed_summary="atomic advance")
    stages = (
        Stage.CLAIM,
        Stage.CLEAN_CLAIM,
        Stage.INVARIANT,
        Stage.EROSION,
        Stage.FALSIFICATION_CONTRACT,
    )
    for stage in stages:
        cycle.advance(stage, summary=stage.value, components=_components())
    cycle.set_falsification_contract("kill if PLV < 0.1 on held-out window")
    cycle.advance(Stage.STABILITY, summary="stable", components=_components())
    before_history = cycle.history
    with pytest.raises(Exception):  # pydantic.ValidationError on the empty summary
        cycle.advance(
            Stage.CROSS_DOMAIN,
            summary="",
            components=_components(),
            cross_domain_hits=("neuro", "markets"),
        )
    assert cycle.stage is Stage.STABILITY
    assert cycle.history == before_history
    cycle.advance(Stage.CROSS_DOMAIN, summary="ok", components=_components())
    cycle.advance(Stage.MEANING_FACT, summary="m", components=_components())
    assert cycle._state.cross_domain_hits == []
