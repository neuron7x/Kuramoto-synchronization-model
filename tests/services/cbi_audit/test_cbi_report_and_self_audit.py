#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""The renderer must not be able to soften what the ledger computed.

And the self-audit's gate is asserted here, so our own commercial contradictions
sit in our own CI. It opened at FAIL on 2026-07-29 with two CRITICAL findings —
a published price contradicting the published pricing policy, and an offer
describing a workspace that does not exist. Both were closed by changing the
artifacts, not the assertions, and the prior claims are tombstoned rather than
deleted. The gate now reads PASS_WITH_CAVEATS, and the caveats are enumerated.
"""

from __future__ import annotations

from services.cbi_audit.evidence import Status, Tag
from services.cbi_audit.ledger import Audit, ClaimRecord, EvalGate, Verdict
from services.cbi_audit.report import SECTIONS, render
from services.cbi_audit.self_audit import build, contradictions, invariants, main


def _bare_claim(
    *,
    mechanism: str = "stated",
    falsification_test: str = "a test",
    distinct_prediction: str = "a thing happens",
) -> ClaimRecord:
    return ClaimRecord(
        claim_id="X1",
        exact_claim="something is claimed",
        claim_type="product",
        business_decision_supported="whether to ship",
        evidence=(Tag.OBSERVED,),
        mechanism=mechanism,
        implementation=Status.IMPLEMENTED,
        distinct_prediction=distinct_prediction,
        falsification_test=falsification_test,
    )


def _render_bare(claim: ClaimRecord) -> str:
    return render(
        Audit(subject="synthetic", claims=[claim]),
        intent="i",
        verified_state=[],
        mechanism_map=[],
        contradictions=[],
        invariants=[],
        sales_findings=[],
        resource_findings=[],
        risks=[],
    )


def _render_self() -> str:
    audit = build()
    return render(
        audit,
        intent="self",
        verified_state=["a"],
        mechanism_map=["b"],
        contradictions=contradictions(),
        invariants=invariants(),
        sales_findings=["c"],
        resource_findings=["d"],
        risks=["e"],
    )


class TestReport:
    def test_all_seventeen_sections_are_present_and_numbered(self) -> None:
        text = _render_self()
        for index, title in enumerate(SECTIONS, start=1):
            assert f"## {index}. {title}" in text, f"section {index} {title} missing"

    def test_the_contract_has_exactly_seventeen_sections(self) -> None:
        assert len(SECTIONS) == 17

    def test_an_empty_audit_renders_and_still_fails(self) -> None:
        text = render(
            Audit(subject="nothing"),
            intent="i",
            verified_state=[],
            mechanism_map=[],
            contradictions=[],
            invariants=[],
            sales_findings=[],
            resource_findings=[],
            risks=[],
        )
        assert "### FAIL" in text
        assert "NO_CLAIMS" in text

    def test_a_claim_with_no_rival_is_named_as_uncontested(self) -> None:
        """Rendered from a synthetic audit: whether our own claims happen to carry
        rivals today must not decide whether this branch is covered."""
        text = _render_bare(_bare_claim())
        assert "Uncontested is not confirmed" in text

    def test_unconsidered_rival_classes_appear_in_the_report(self) -> None:
        assert "unconsidered rival classes" in _render_self()

    def test_blocking_invariants_are_marked_blocks_not_ok(self) -> None:
        text = _render_self()
        assert "**UNKNOWN** (BLOCKS)" in text

    def test_evidence_required_lists_the_missing_measurements(self) -> None:
        text = _render_self()
        assert "delivery_hours_cost" in text
        assert "operating_outflows" in text

    def test_predictions_are_printed_per_claim_and_the_empty_one_says_none(self) -> None:
        """Both halves matter: a claim that predicts something must print that, and a
        claim that predicts nothing must print NONE. Asserting only the second lets a
        renderer print NONE for everything and still pass."""
        assert "**C1**: every guard mutation is killed by the suite" in _render_self()
        assert (
            "**X1**: NONE — the claim predicts nothing its rivals do not"
            in _render_bare(_bare_claim(distinct_prediction=""))
        )

    def test_missing_data_is_printed_when_present_and_dashed_when_not(self) -> None:
        text = _render_self()
        # Anchored on the cell, not the substring: the price row repeats those names
        # in its variables column, so a blanked missing-data cell would go unnoticed.
        assert "| statement of work |" in text
        assert "| — |" in text  # the pricing-vs-policy row needs no new measurement

    def test_a_mechanismless_claim_is_printed_as_none_stated(self) -> None:
        assert "NONE STATED" in _render_bare(_bare_claim(mechanism=""))

    def test_an_untestable_claim_is_printed_as_unfalsifiable(self) -> None:
        assert "NONE — claim is UNFALSIFIABLE" in _render_bare(_bare_claim(falsification_test=""))


class TestSelfAudit:
    def test_our_own_product_line_passes_only_with_caveats(self) -> None:
        """This assertion moved from FAIL to PASS_WITH_CAVEATS on 2026-07-29, and it
        moved because the product changed, not because the test was relaxed: the offer
        copy was rewritten to describe the facilitated pilot, and GTM.md §4 separated a
        chosen fee from a costed price. Both prior claims are tombstoned below. If this
        line is ever edited without a corresponding change in the artifacts it cites,
        that is the tell."""
        gate, reasons = build().gate()
        assert gate is EvalGate.PASS_WITH_CAVEATS
        assert reasons, "a caveated pass must still enumerate what is open"

    def test_no_claim_is_contradicted_and_none_is_unimplemented(self) -> None:
        audit = build()
        assert audit.by_verdict(Verdict.CONTRADICTED) == ()
        assert audit.by_verdict(Verdict.NOT_IMPLEMENTED) == ()

    def test_the_two_closed_contradictions_are_tombstoned_not_deleted(self) -> None:
        ids = {t.claim_id for t in build().tombstones}
        assert ids == {"C3-v1", "C4-v1"}

    def test_each_tombstone_records_what_would_reopen_it(self) -> None:
        for stone in build().tombstones:
            assert stone.reconsider_when.strip(), stone.claim_id

    def test_the_price_claim_is_now_unknown_not_contradicted(self) -> None:
        """Its cost basis is still unmeasured — which is UNKNOWN, not resolved."""
        assert build().central("C3").verdict is Verdict.UNKNOWN

    def test_the_site_offer_claim_is_partially_supported(self) -> None:
        assert build().central("C4").verdict is Verdict.PARTIALLY_SUPPORTED

    def test_the_engineering_claim_is_the_only_supported_one(self) -> None:
        audit = build()
        supported = [c.claim_id for c in audit.by_verdict(Verdict.SUPPORTED)]
        assert supported == ["C1"]

    def test_no_gap_remains_critical(self) -> None:
        assert build().critical_gaps() == ()

    def test_the_conversion_claim_has_no_evidence_at_all(self) -> None:
        assert build().central("C5").verdict is Verdict.UNKNOWN

    def test_every_financial_invariant_that_cannot_be_evaluated_blocks(self) -> None:
        blocking = [i.name for i in invariants() if i.blocks_release]
        assert "PricingInvariant" in blocking
        assert "CapacityInvariant" in blocking
        assert "RunwayInvariant" in blocking

    def test_six_of_the_fifteen_contradiction_classes_are_live(self) -> None:
        found = {c.contradiction_class for c in contradictions()}
        assert len(found) == 6

    def test_the_script_exits_zero_only_because_no_gate_is_failing(self) -> None:
        """Exit status tracks the gate, so a regression to FAIL breaks the build."""
        assert main() == 0
