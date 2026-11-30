#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Seven bindings over one core, each able to be refused.

The failure mode this file guards is a roadmap: seven confident domain names
with no way to be wrong about any of them. Every pack must name a falsifier, a
baseline it has to beat, and — where it is not ready — the dependency that is
open. The constructors refuse packs that skip any of it, so a new vertical
cannot be added by enthusiasm alone.
"""

from __future__ import annotations

import pytest

from services.cdi.model import CDIError, ObservationKind, Reversibility
from services.cdi.verticals import (
    REGISTRY,
    Action,
    Readiness,
    Vertical,
    by_key,
    launch_order,
    sellable,
    shared_core,
)


def _vertical(
    *,
    latent_variables: tuple[str, ...] = ("urgency",),
    actions: tuple[Action, ...] = (Action("ask", Reversibility.REVERSIBLE, "one turn"),),
    falsifier: str = "no better than the baseline over 20 logged turns",
    baseline: str = "the operator's unaided next move",
    readiness: Readiness = Readiness.PASS,
    unresolved: tuple[str, ...] = (),
) -> Vertical:
    return Vertical(
        key="test",
        title="Test vertical",
        decision="what to do next",
        entities=("thing",),
        channels=(ObservationKind.ACTION,),
        latent_variables=latent_variables,
        prohibited_inferences=("personality_type",),
        actions=actions,
        decision_metric="share of turns that eliminate a hypothesis",
        falsifier=falsifier,
        baseline=baseline,
        readiness=readiness,
        unresolved=unresolved,
    )


class TestPackConstruction:
    def test_a_vertical_with_no_falsifier_is_refused(self) -> None:
        with pytest.raises(CDIError, match="UNFALSIFIABLE_VERTICAL"):
            _vertical(falsifier="   ")

    def test_a_vertical_with_no_baseline_is_refused(self) -> None:
        """Without a simpler alternative, any result is unattributable."""
        with pytest.raises(CDIError, match="NO_BASELINE"):
            _vertical(baseline="")

    def test_a_vertical_that_can_change_nothing_is_refused(self) -> None:
        with pytest.raises(CDIError, match="NO_ACTIONS"):
            _vertical(actions=())

    def test_a_vertical_with_only_irreversible_actions_is_refused(self) -> None:
        with pytest.raises(CDIError, match="ALL_ACTIONS_IRREVERSIBLE"):
            _vertical(
                actions=(
                    Action("fire", Reversibility.IRREVERSIBLE, "cannot be undone"),
                    Action("sign", Reversibility.COSTLY_TO_REVERSE, "binds"),
                )
            )

    def test_a_caveat_with_no_named_dependency_is_refused(self) -> None:
        with pytest.raises(CDIError, match="CAVEAT_WITHOUT_CAUSE"):
            _vertical(readiness=Readiness.PASS_WITH_CAVEATS, unresolved=())

    def test_claiming_pass_while_listing_open_dependencies_is_refused(self) -> None:
        with pytest.raises(CDIError, match="PASS_WITH_OPEN_DEPENDENCIES"):
            _vertical(readiness=Readiness.PASS, unresolved=("no data",))

    def test_a_protected_latent_variable_cannot_enter_a_pack(self) -> None:
        with pytest.raises(CDIError, match="PROTECTED_ATTRIBUTE_REFUSED"):
            _vertical(latent_variables=("health_status",))

    def test_a_well_formed_pack_survives(self) -> None:
        assert _vertical().sellable_today is True


class TestRegistry:
    def test_there_are_exactly_seven_verticals(self) -> None:
        assert len(REGISTRY) == 7

    def test_every_key_is_unique(self) -> None:
        keys = [v.key for v in REGISTRY]
        assert len(set(keys)) == len(keys)

    def test_lookup_by_key_works_and_refuses_the_unknown(self) -> None:
        assert by_key("negotiation").title.startswith("Negotiation")
        with pytest.raises(CDIError, match="NO_SUCH_VERTICAL"):
            by_key("telepathy")

    def test_every_vertical_names_a_single_decision_it_changes(self) -> None:
        for v in REGISTRY:
            assert v.decision.strip(), f"{v.key} changes no named decision"

    def test_every_vertical_has_at_least_one_reversible_action(self) -> None:
        for v in REGISTRY:
            assert any(a.self_serviceable for a in v.actions), v.key

    def test_every_vertical_prohibits_personality_typing(self) -> None:
        """The one inference every domain here refuses, without exception."""
        for v in REGISTRY:
            assert any("personality" in p or "protected" in p for p in v.prohibited_inferences), (
                f"{v.key} does not prohibit personality typing"
            )


class TestReadiness:
    def test_hiring_is_blocked_and_is_not_sellable(self) -> None:
        """Employment decisions are where a name-matching refusal is not enough."""
        hiring = by_key("hiring")
        assert hiring.readiness is Readiness.BLOCKED
        assert hiring.sellable_today is False
        assert hiring not in sellable()

    def test_operations_is_the_only_unconditional_pass(self) -> None:
        passing = [v.key for v in REGISTRY if v.readiness is Readiness.PASS]
        assert passing == ["operations"]

    def test_every_non_pass_vertical_names_what_is_open(self) -> None:
        for v in REGISTRY:
            if v.readiness is not Readiness.PASS:
                assert v.unresolved, v.key

    def test_six_of_seven_may_be_offered_today(self) -> None:
        assert len(sellable()) == 6


class TestLaunchOrder:
    def test_the_least_encumbered_vertical_leads(self) -> None:
        assert launch_order()[0].key == "operations"

    def test_blocked_verticals_never_appear_in_the_order(self) -> None:
        assert "hiring" not in [v.key for v in launch_order()]

    def test_the_order_is_monotone_in_open_dependencies(self) -> None:
        counts = [len(v.unresolved) for v in launch_order()]
        assert counts == sorted(counts)

    def test_the_order_covers_every_sellable_vertical(self) -> None:
        assert {v.key for v in launch_order()} == {v.key for v in sellable()}


class TestSharedCore:
    def test_the_core_components_are_named_with_their_source(self) -> None:
        core = shared_core()
        assert len(core) == 8
        assert all("services/cdi/" in line for line in core), (
            "a shared component with no file behind it is an architecture diagram"
        )

    def test_the_core_covers_the_whole_loop(self) -> None:
        joined = " ".join(shared_core())
        for stage in ("observation", "hypothesis", "prediction", "selector", "gate", "outcome"):
            assert stage in joined, f"the loop is missing {stage}"
