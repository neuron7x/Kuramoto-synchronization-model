#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""The auditor's own honesty, made mechanical.

An auditor that can be talked into a number is worse than no auditor, because
its output carries authority it has not earned. Each test below closes one route
by which a missing input becomes a plausible figure.
"""

from __future__ import annotations

import pytest

from services.cbi_audit.evidence import (
    Artifact,
    AuditError,
    Quantity,
    Status,
    Tag,
    classify_function,
    subtract,
    unknown,
    weakest,
)


class TestTagAlgebra:
    def test_an_aggregate_is_never_stronger_than_its_weakest_input(self) -> None:
        assert weakest([Tag.OBSERVED, Tag.SPECULATIVE]) is Tag.SPECULATIVE
        assert weakest([Tag.OBSERVED, Tag.DERIVED]) is Tag.DERIVED
        assert weakest([Tag.EXTRAPOLATED, Tag.UNKNOWN]) is Tag.UNKNOWN

    def test_no_evidence_at_all_is_unknown_not_observed(self) -> None:
        """The empty-set trap: nothing examined must not read as nothing wrong."""
        assert weakest([]) is Tag.UNKNOWN

    def test_a_single_tag_survives_unchanged(self) -> None:
        assert weakest([Tag.ANCHORED]) is Tag.ANCHORED


class TestArtifact:
    def test_an_artifact_nobody_can_open_is_refused(self) -> None:
        with pytest.raises(AuditError, match="NO_LOCATOR"):
            Artifact(kind="implementation", locator="", supplied=True)

    def test_an_unclassifiable_artifact_kind_is_refused(self) -> None:
        with pytest.raises(AuditError, match="UNKNOWN_ARTIFACT_KIND"):
            Artifact(kind="vibes", locator="somewhere", supplied=True)

    @pytest.mark.parametrize("kind", ["diagram", "prompt", "mockup", "pseudocode", "marketing"])
    def test_presentation_artifacts_never_count_as_evidence(self, kind: str) -> None:
        assert Artifact(kind=kind, locator="deck.pdf", supplied=True).counts_as_evidence is False

    def test_an_unsupplied_implementation_counts_for_nothing(self) -> None:
        art = Artifact(kind="implementation", locator="services/x.py", supplied=False)
        assert art.counts_as_evidence is False


class TestFunctionClassification:
    def test_a_name_with_nothing_behind_it_is_claimed_not_verified(self) -> None:
        assert classify_function([]) is Status.CLAIMED_NOT_VERIFIED

    def test_a_diagram_alone_is_specified_not_implemented(self) -> None:
        arts = [Artifact(kind="diagram", locator="arch.svg", supplied=True)]
        assert classify_function(arts) is Status.SPECIFIED_NOT_IMPLEMENTED

    def test_code_without_a_test_is_only_partially_implemented(self) -> None:
        arts = [Artifact(kind="implementation", locator="services/x.py", supplied=True)]
        assert classify_function(arts) is Status.PARTIALLY_IMPLEMENTED

    def test_code_plus_a_test_is_implemented(self) -> None:
        arts = [
            Artifact(kind="implementation", locator="services/x.py", supplied=True),
            Artifact(kind="test", locator="tests/test_x.py", supplied=True),
        ]
        assert classify_function(arts) is Status.IMPLEMENTED

    def test_a_function_nobody_claims_is_absent(self) -> None:
        assert classify_function([], claimed=False) is Status.ABSENT


class TestQuantity:
    def test_a_number_missing_any_provenance_field_is_refused(self) -> None:
        with pytest.raises(AuditError, match="UNPROVENANCED_NUMBER"):
            Quantity(
                metric="conversion",
                unit="ratio",
                window="",
                source="crm",
                procedure="count",
                owner="sales",
                value=0.3,
                tag=Tag.OBSERVED,
            )

    def test_an_unnamed_number_is_refused_and_says_so_readably(self) -> None:
        """The metric field is the first thing an unprovenanced figure drops."""
        with pytest.raises(AuditError, match=r"<unnamed>=0\.3"):
            Quantity(
                metric="",
                unit="ratio",
                window="2026Q3",
                source="crm",
                procedure="count",
                owner="sales",
                value=0.3,
                tag=Tag.OBSERVED,
            )

    def test_unknown_may_not_carry_a_number(self) -> None:
        """The exact conversion the audit exists to prevent."""
        with pytest.raises(AuditError, match="UNKNOWN_WITH_A_VALUE"):
            Quantity(
                metric="revenue",
                unit="USD",
                window="2026Q3",
                source="guess",
                procedure="none",
                owner="me",
                value=12000.0,
                tag=Tag.UNKNOWN,
            )

    def test_an_absent_value_may_not_claim_a_strong_tag(self) -> None:
        with pytest.raises(AuditError, match="MISSING_VALUE_STRONG_TAG"):
            Quantity(
                metric="cac",
                unit="USD",
                window="2026Q3",
                source="crm",
                procedure="sum",
                owner="sales",
                value=None,
                tag=Tag.OBSERVED,
            )

    def test_a_fully_provenanced_number_survives(self) -> None:
        q = Quantity(
            metric="tests_passing",
            unit="count",
            window="2026-07-29",
            source="pytest",
            procedure="pytest -q",
            owner="engineering",
            value=85.0,
            tag=Tag.OBSERVED,
        )
        assert q.known is True
        assert "85.0 count" in str(q)

    def test_the_unknown_shorthand_prints_what_must_be_measured(self) -> None:
        q = unknown("delivery_hours", "hours", needs="time three pilot engagements")
        assert q.known is False
        assert "UNKNOWN" in str(q)
        assert "time three pilot engagements" in str(q)


class TestArithmetic:
    def test_one_unknown_input_makes_the_result_unknown(self) -> None:
        price = Quantity(
            metric="price",
            unit="USD",
            window="2026-07-29",
            source="site",
            procedure="listed",
            owner="sales",
            value=12000.0,
            tag=Tag.OBSERVED,
        )
        cost = unknown("delivery_cost", "USD", needs="time a pilot")
        result = subtract(price, cost, metric="margin", owner="finance")
        assert result.known is False
        assert "delivery_cost" in result.procedure

    def test_all_known_inputs_produce_a_derived_number(self) -> None:
        def q(metric: str, value: float) -> Quantity:
            return Quantity(
                metric=metric,
                unit="USD",
                window="2026Q3",
                source="ledger",
                procedure="sum",
                owner="finance",
                value=value,
                tag=Tag.OBSERVED,
            )

        result = subtract(q("price", 100.0), q("cost", 40.0), metric="margin", owner="finance")
        assert result.value == 60.0
        assert result.tag is Tag.DERIVED

    def test_subtracting_nothing_is_still_provenanced(self) -> None:
        base = Quantity(
            metric="cash",
            unit="USD",
            window="2026Q3",
            source="bank",
            procedure="statement",
            owner="finance",
            value=10.0,
            tag=Tag.OBSERVED,
        )
        assert subtract(base, metric="cash_copy", owner="finance").value == 10.0
