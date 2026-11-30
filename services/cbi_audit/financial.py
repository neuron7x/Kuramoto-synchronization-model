#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Financial invariants that can fail, and the objects they refuse to conflate.

The commercial half of the audit rests on one distinction that spreadsheets
routinely lose: **booked, invoiced, recognised and collected are four different
events**, and a plan that treats them as one has already failed before any
number is checked. `Money` carries its kind, and adding two kinds raises.

Every invariant here returns a verdict of `HOLDS`, `VIOLATED` or `UNKNOWN`, and
`UNKNOWN` is a real outcome rather than a soft pass — an invariant that cannot
be evaluated has not been satisfied.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from services.cbi_audit.evidence import AuditError, Quantity, Tag, subtract


class MoneyKind(Enum):
    """Fifteen financial objects the audit refuses to treat as interchangeable."""

    BOOKED_REVENUE = "booked_revenue"
    RECOGNIZED_REVENUE = "recognized_revenue"
    INVOICED_REVENUE = "invoiced_revenue"
    COLLECTED_CASH = "collected_cash"
    RECURRING_REVENUE = "recurring_revenue"
    ONE_TIME_SERVICE_REVENUE = "one_time_service_revenue"
    GROSS_PROFIT = "gross_profit"
    CONTRIBUTION_MARGIN = "contribution_margin"
    OPERATING_PROFIT = "operating_profit"
    CASH_FLOW = "cash_flow"
    CONTRACTED_VALUE = "contracted_value"
    PIPELINE_VALUE = "pipeline_value"
    WEIGHTED_PIPELINE = "weighted_pipeline"
    FORECAST = "forecast"
    COST = "cost"


@dataclass(frozen=True)
class Money:
    """A quantity that knows which financial object it is."""

    kind: MoneyKind
    quantity: Quantity

    def __add__(self, other: "Money") -> "Money":
        if self.kind is not other.kind:
            raise AuditError(
                f"KIND_CONFLATION: {self.kind.value} + {other.kind.value}. Pipeline is not "
                "revenue, revenue is not cash, and a plan that adds them is already wrong"
            )
        if not (self.quantity.known and other.quantity.known):
            # Dropping the unmeasured addend and returning the measured one would
            # be the exact laundering this package exists to stop.
            absent = [p.metric for p in (self.quantity, other.quantity) if not p.known]
            return Money(
                self.kind,
                Quantity(
                    metric=f"{self.kind.value}_total",
                    unit=self.quantity.unit,
                    window="BLOCKED",
                    source="BLOCKED",
                    procedure=f"measure first: {', '.join(absent)}",
                    owner=self.quantity.owner,
                    value=None,
                    tag=Tag.UNKNOWN,
                ),
            )
        merged = Quantity(
            metric=f"{self.kind.value}_total",
            unit=self.quantity.unit,
            window=self.quantity.window,
            source="derived",
            procedure="sum of two same-kind quantities",
            owner=self.quantity.owner,
            value=float(self.quantity.value or 0.0) + float(other.quantity.value or 0.0),
            tag=self.quantity.tag,
        )
        return Money(self.kind, merged)


class Holds(Enum):
    HOLDS = "HOLDS"
    VIOLATED = "VIOLATED"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class InvariantResult:
    name: str
    holds: Holds
    detail: str
    missing: tuple[str, ...] = ()

    @property
    def blocks_release(self) -> bool:
        """UNKNOWN blocks. An invariant nobody could evaluate is not satisfied."""
        return self.holds is not Holds.HOLDS


def pricing_invariant(
    price: Quantity, *costs: Quantity, subsidy_documented: bool = False
) -> InvariantResult:
    """Price must cover the costs assigned to the offer, or name its subsidy."""
    margin = subtract(price, *costs, metric="offer_margin", owner=price.owner)
    if not margin.known:
        return InvariantResult(
            "PricingInvariant",
            Holds.UNKNOWN,
            f"cannot evaluate: {margin.procedure}",
            tuple(c.metric for c in (price,) + costs if not c.known),
        )
    if margin.value is not None and margin.value < 0 and not subsidy_documented:
        return InvariantResult(
            "PricingInvariant",
            Holds.VIOLATED,
            f"price {price.value} {price.unit} is below assigned cost by "
            f"{abs(margin.value)} with no documented strategic subsidy",
        )
    return InvariantResult("PricingInvariant", Holds.HOLDS, f"margin {margin.value} {margin.unit}")


def capacity_invariant(committed: Quantity, available: Quantity) -> InvariantResult:
    """CommittedDeliveryLoad <= AvailableDeliveryCapacity."""
    slack = subtract(available, committed, metric="capacity_slack", owner=available.owner)
    if not slack.known:
        return InvariantResult(
            "CapacityInvariant",
            Holds.UNKNOWN,
            f"cannot evaluate: {slack.procedure}",
            tuple(q.metric for q in (committed, available) if not q.known),
        )
    if slack.value is not None and slack.value < 0:
        return InvariantResult(
            "CapacityInvariant",
            Holds.VIOLATED,
            f"committed load exceeds verified capacity by {abs(slack.value)} {slack.unit}",
        )
    return InvariantResult("CapacityInvariant", Holds.HOLDS, f"slack {slack.value} {slack.unit}")


def runway_invariant(
    opening_cash: Quantity, collected: Quantity, outflows: Quantity
) -> InvariantResult:
    """Cash must stay non-negative across the verified planning window."""
    closing = subtract(opening_cash, outflows, metric="closing_cash", owner=opening_cash.owner)
    if not (closing.known and collected.known):
        missing = [q.metric for q in (opening_cash, collected, outflows) if not q.known]
        return InvariantResult("RunwayInvariant", Holds.UNKNOWN, "cannot evaluate", tuple(missing))
    balance = float(closing.value or 0.0) + float(collected.value or 0.0)
    if balance < 0:
        return InvariantResult(
            "RunwayInvariant", Holds.VIOLATED, f"cash goes negative: {balance} {closing.unit}"
        )
    return InvariantResult("RunwayInvariant", Holds.HOLDS, f"closing {balance} {closing.unit}")


def attribution_invariant(
    baseline_defined: bool, counterfactual_defined: bool, owner_named: bool, window_named: bool
) -> InvariantResult:
    """A value claim needs a baseline or a counterfactual, an owner and a window."""
    missing = [
        name
        for name, present in (
            ("baseline", baseline_defined),
            ("counterfactual", counterfactual_defined),
            ("decision_owner", owner_named),
            ("observation_window", window_named),
        )
        if not present
    ]
    if not (baseline_defined or counterfactual_defined):
        return InvariantResult(
            "AttributionInvariant",
            Holds.VIOLATED,
            "a financial-value claim with neither a baseline nor a counterfactual "
            "cannot be attributed to the product",
            tuple(missing),
        )
    if missing:
        return InvariantResult(
            "AttributionInvariant", Holds.UNKNOWN, "partially specified", tuple(missing)
        )
    return InvariantResult("AttributionInvariant", Holds.HOLDS, "attributable")


class ContradictionClass(Enum):
    """The fifteen contradiction classes, as an enumerable checklist."""

    PRICE_COST = "1_price_cost"
    PRODUCT_SERVICE = "2_product_service"
    SALES_DELIVERY = "3_sales_delivery"
    REVENUE_CASH = "4_revenue_cash"
    GROWTH_RUNWAY = "5_growth_runway"
    MARGIN = "6_margin"
    PRICING_POSITIONING = "7_pricing_positioning"
    PILOT_PRODUCTION = "8_pilot_production"
    CAPACITY = "9_capacity"
    UNIT_ECONOMICS = "10_unit_economics"
    VALUE_MEASUREMENT = "11_value_measurement"
    COGNITIVE_VALUE = "12_cognitive_value"
    DATA_ECONOMICS = "13_data_economics"
    SALES_FORECAST = "14_sales_forecast"
    INCENTIVE = "15_incentive"


@dataclass(frozen=True)
class Contradiction:
    """One financial contradiction, with what would resolve it."""

    contradiction_class: ContradictionClass
    variables: tuple[str, ...]
    supplied_evidence: str
    missing_data: tuple[str, ...]
    violated_invariant: str
    business_consequence: str
    corrective_requirement: str

    def __post_init__(self) -> None:
        if not self.business_consequence.strip():
            raise AuditError(
                f"CONSEQUENCE_FREE_CONTRADICTION: {self.contradiction_class.value} names no "
                "business consequence; an inconsistency that costs nothing is a typo"
            )
        if not self.variables:
            raise AuditError(
                f"UNBOUND_CONTRADICTION: {self.contradiction_class.value} names no variables"
            )
