#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Financial invariants must be able to fail, and UNKNOWN must block.

The failure this section prevents is the friendly one: an invariant that cannot
be evaluated quietly reading as satisfied. Here `UNKNOWN` sets `blocks_release`,
so an unmeasurable plan is treated as an unproven plan.
"""

from __future__ import annotations

import pytest

from services.cbi_audit.evidence import AuditError, Quantity, Tag, unknown
from services.cbi_audit.financial import (
    Contradiction,
    ContradictionClass,
    Holds,
    Money,
    MoneyKind,
    attribution_invariant,
    capacity_invariant,
    pricing_invariant,
    runway_invariant,
)


def q(metric: str, value: float, unit: str = "USD") -> Quantity:
    return Quantity(
        metric=metric,
        unit=unit,
        window="2026Q3",
        source="ledger",
        procedure="direct read",
        owner="finance",
        value=value,
        tag=Tag.OBSERVED,
    )


class TestMoneyKinds:
    def test_pipeline_may_not_be_added_to_revenue(self) -> None:
        pipeline = Money(MoneyKind.PIPELINE_VALUE, q("pipeline", 100_000))
        revenue = Money(MoneyKind.RECOGNIZED_REVENUE, q("revenue", 10_000))
        with pytest.raises(AuditError, match="KIND_CONFLATION"):
            _ = pipeline + revenue

    def test_revenue_may_not_be_added_to_collected_cash(self) -> None:
        revenue = Money(MoneyKind.RECOGNIZED_REVENUE, q("revenue", 10_000))
        cash = Money(MoneyKind.COLLECTED_CASH, q("cash", 4_000))
        with pytest.raises(AuditError, match="KIND_CONFLATION"):
            _ = revenue + cash

    def test_same_kind_adds_and_keeps_the_kind(self) -> None:
        a = Money(MoneyKind.COLLECTED_CASH, q("jan", 1_000))
        b = Money(MoneyKind.COLLECTED_CASH, q("feb", 2_500))
        total = a + b
        assert total.kind is MoneyKind.COLLECTED_CASH
        assert total.quantity.value == 3_500

    def test_adding_an_unknown_yields_an_unknown_total(self) -> None:
        known = Money(MoneyKind.COLLECTED_CASH, q("jan", 1_000))
        absent = Money(MoneyKind.COLLECTED_CASH, unknown("feb", "USD", needs="bank export"))
        assert (known + absent).quantity.known is False


class TestPricingInvariant:
    def test_a_price_below_assigned_cost_violates(self) -> None:
        result = pricing_invariant(q("price", 12_000), q("delivery_cost", 20_000))
        assert result.holds is Holds.VIOLATED
        assert result.blocks_release is True

    def test_a_documented_subsidy_lets_a_loss_leader_stand(self) -> None:
        result = pricing_invariant(
            q("price", 12_000), q("delivery_cost", 20_000), subsidy_documented=True
        )
        assert result.holds is Holds.HOLDS

    def test_an_unmeasured_cost_blocks_rather_than_passes(self) -> None:
        result = pricing_invariant(q("price", 12_000), unknown("delivery_cost", "USD", "time it"))
        assert result.holds is Holds.UNKNOWN
        assert result.blocks_release is True
        assert "delivery_cost" in result.missing

    def test_a_covered_price_holds(self) -> None:
        assert pricing_invariant(q("price", 12_000), q("cost", 4_000)).holds is Holds.HOLDS


class TestCapacityInvariant:
    def test_overcommitment_violates(self) -> None:
        result = capacity_invariant(q("committed", 400, "hours"), q("available", 200, "hours"))
        assert result.holds is Holds.VIOLATED
        assert "200" in result.detail

    def test_unmeasured_capacity_blocks(self) -> None:
        result = capacity_invariant(
            q("committed", 400, "hours"), unknown("available", "hours", "count the team")
        )
        assert result.blocks_release is True

    def test_slack_holds(self) -> None:
        assert capacity_invariant(
            q("committed", 100, "hours"), q("available", 200, "hours")
        ).holds is Holds.HOLDS


class TestRunwayInvariant:
    def test_negative_cash_violates(self) -> None:
        result = runway_invariant(q("opening", 5_000), q("collected", 1_000), q("outflows", 9_000))
        assert result.holds is Holds.VIOLATED

    def test_unmeasured_outflows_block(self) -> None:
        result = runway_invariant(
            q("opening", 5_000), q("collected", 1_000), unknown("outflows", "USD", "list them")
        )
        assert result.holds is Holds.UNKNOWN
        assert "outflows" in result.missing

    def test_positive_balance_holds_and_reports_the_arithmetic(self) -> None:
        result = runway_invariant(q("opening", 20_000), q("collected", 5_000), q("outflows", 9_000))
        assert result.holds is Holds.HOLDS
        # 20000 - 9000 + 5000. A closing balance that silently reads 0.0 would
        # pass the sign check while telling the operator nothing true.
        assert "16000.0" in result.detail


class TestAttributionInvariant:
    def test_neither_baseline_nor_counterfactual_violates(self) -> None:
        result = attribution_invariant(False, False, True, True)
        assert result.holds is Holds.VIOLATED

    def test_a_baseline_with_no_owner_is_unknown_not_satisfied(self) -> None:
        result = attribution_invariant(True, False, False, True)
        assert result.holds is Holds.UNKNOWN
        assert "decision_owner" in result.missing

    def test_fully_specified_attribution_holds(self) -> None:
        assert attribution_invariant(True, True, True, True).holds is Holds.HOLDS


class TestContradiction:
    def test_a_contradiction_with_no_business_consequence_is_refused(self) -> None:
        with pytest.raises(AuditError, match="CONSEQUENCE_FREE_CONTRADICTION"):
            Contradiction(
                contradiction_class=ContradictionClass.MARGIN,
                variables=("price", "cost"),
                supplied_evidence="site listing",
                missing_data=(),
                violated_invariant="PricingInvariant",
                business_consequence="  ",
                corrective_requirement="measure delivery",
            )

    def test_a_contradiction_bound_to_no_variables_is_refused(self) -> None:
        with pytest.raises(AuditError, match="UNBOUND_CONTRADICTION"):
            Contradiction(
                contradiction_class=ContradictionClass.MARGIN,
                variables=(),
                supplied_evidence="site listing",
                missing_data=(),
                violated_invariant="PricingInvariant",
                business_consequence="the offer loses money per unit",
                corrective_requirement="measure delivery",
            )

    def test_all_fifteen_contradiction_classes_are_enumerable(self) -> None:
        """A checklist with a hole in it is a checklist that passes wrongly."""
        assert len(ContradictionClass) == 15
