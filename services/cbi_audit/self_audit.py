#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""The auditor turned on its own product line, as a runnable script.

This is the first customer and the hardest one: every record below describes the
CDI product, the storefront that sells it, and the commercial model behind both.
Nothing here is written to make the result come out well — the gate is computed
from the records, so the only way to change the verdict is to change the facts.

Run it:

    python -m services.cbi_audit.self_audit

The output is the seventeen-section contract. It currently returns FAIL, and the
reasons are printed with it.
"""

from __future__ import annotations

from typing import Callable

from services.cbi_audit.evidence import Quantity, Status, Tag, unknown
from services.cbi_audit.financial import (
    Contradiction,
    ContradictionClass,
    attribution_invariant,
    capacity_invariant,
    pricing_invariant,
    runway_invariant,
)
from services.cbi_audit.ledger import (
    Audit,
    ClaimRecord,
    GapClass,
    GapRecord,
    Rival,
    Severity,
    Tombstone,
)
from services.cbi_audit.report import render

SUBJECT = "NEURON7X — Cognitive Decision Intelligence offer + storefront (2026-07-29)"


def _measured(metric: str, value: float, unit: str, source: str, procedure: str) -> Quantity:
    return Quantity(
        metric=metric,
        unit=unit,
        window="2026-07-29",
        source=source,
        procedure=procedure,
        owner="engineering",
        value=value,
        tag=Tag.OBSERVED,
    )


def _claims_core() -> list[ClaimRecord]:
    return [
        ClaimRecord(
            claim_id="C1",
            exact_claim=(
                "the CDI core refuses unfalsifiable hypotheses, backdated predictions "
                "and unevidenced outcomes"
            ),
            claim_type="engineering",
            business_decision_supported="whether the packet may be trusted as a record",
            evidence=(Tag.OBSERVED,),
            mechanism="constructors raise CDIError; 85 tests; 23/23 logic mutants killed",
            implementation=Status.IMPLEMENTED,
            rivals=(
                Rival(
                    id="C1R1",
                    account="shallow_pattern_matching",
                    distinct_prediction=("a mutation of any guard survives the suite"),
                    failure_condition="mutation probe reports a survivor",
                ),
                Rival(
                    id="C1R2",
                    account="measurement_artifact",
                    distinct_prediction="the probe finds zero mutants to make",
                    failure_condition="mutant population is 0",
                ),
            ),
            distinct_prediction="every guard mutation is killed by the suite",
            falsification_test=(
                "python tools/mutation_probe.py services/cdi/<module>.py "
                "--tests tests/services/cdi --only-logic"
            ),
        ),
        ClaimRecord(
            claim_id="C2",
            exact_claim=(
                "the site offer: 'several competing models of a person or team, each tied "
                "to facts... predictions are logged BEFORE the event — accuracy is measured'"
            ),
            claim_type="product",
            business_decision_supported="whether a buyer should pay for the pilot",
            evidence=(Tag.OBSERVED, Tag.UNKNOWN),
            missing_evidence=(
                "any delivered engagement",
                "any measured accuracy on a customer's decisions",
            ),
            mechanism="library exists; the delivery around it is human facilitation",
            implementation=Status.PARTIALLY_IMPLEMENTED,
            rivals=(
                Rival(
                    id="C2R1",
                    account="sales_process_effect",
                    distinct_prediction=(
                        "Arm B — one written sentence of expectation, no system — improves "
                        "traceability as much as Arm A"
                    ),
                    failure_condition="Arm A and Arm B are indistinguishable on M2/M3",
                ),
                Rival(
                    id="C2R2",
                    account="human_operator_intervention",
                    distinct_prediction=(
                        "quality collapses when the facilitator does not author the hypotheses"
                    ),
                    failure_condition="INV-7 fires: facilitator authored >= 50% of Arm A",
                ),
            ),
            distinct_prediction=(
                "Arm A shows higher hypothesis diversity and traceability than Arm B"
            ),
            falsification_test="the two-arm pilot in services/cdi/spec/PILOT_PROTOCOL.md",
        ),
    ]


def _claims_offer() -> list[ClaimRecord]:
    return [
        ClaimRecord(
            claim_id="C3",
            exact_claim=(
                "the CDI pilot fee is $12,000 / 150,000 UAH, published as a chosen fee "
                "and explicitly not as a cost-derived price"
            ),
            claim_type="financial",
            business_decision_supported="what to charge and whether to sign",
            evidence=(Tag.OBSERVED, Tag.UNKNOWN),
            missing_evidence=("delivery_hours_cost", "sales_cost_per_won_deal"),
            mechanism=(
                "a commercial decision recorded at index.html:1358 and reconciled in "
                "spec/GTM.md §4, which separates a chosen fee from a costed price"
            ),
            implementation=Status.IMPLEMENTED,
            rivals=(
                Rival(
                    id="C3R1",
                    account="deterministic_business_rule",
                    distinct_prediction=("delivery cost lands above the fee once a pilot is timed"),
                    failure_condition="a timed delivery comes in under the fee",
                ),
            ),
            distinct_prediction="one timed delivery costs less than 12,000 USD",
            falsification_test="time one full T1 delivery and compare against the fee",
            financial_dependency=("delivery_hours", "hourly_cost", "sales_cost"),
        ),
        ClaimRecord(
            claim_id="C4",
            exact_claim=(
                "the site offer is a facilitated, analyst-led pilot — 3 decision types, "
                "20+ cases, 6 weeks — and states that the platform does not exist yet"
            ),
            claim_type="product",
            business_decision_supported="what the buyer receives after payment",
            evidence=(Tag.OBSERVED,),
            mechanism="facilitated sessions over services/cdi; the copy says so in both locales",
            implementation=Status.IMPLEMENTED,
            missing_evidence=("a delivered engagement",),
            rivals=(
                Rival(
                    id="C4R1",
                    account="deterministic_business_rule",
                    distinct_prediction="a checklist reproduces the same packets",
                    failure_condition="the checklist matches on hypothesis diversity",
                ),
            ),
            distinct_prediction="a buyer can log in and run a case unaided",
            falsification_test="attempt the flow described on the site with no facilitator",
        ),
    ]


def _claims_market() -> list[ClaimRecord]:
    return [
        ClaimRecord(
            claim_id="C5",
            exact_claim="the storefront converts visitors into pilot buyers",
            claim_type="business",
            business_decision_supported="whether to keep investing in the site",
            evidence=(),
            missing_evidence=("traffic", "sessions", "enquiries", "conversion"),
            mechanism="a static page with a checkout that routes to Telegram/email",
            implementation=Status.IMPLEMENTED,
            rivals=(
                Rival(
                    id="C5R1",
                    account="selection_or_survivorship_bias",
                    distinct_prediction="enquiries arrive only from already-known contacts",
                    failure_condition="an enquiry arrives from an unattributable source",
                ),
            ),
            distinct_prediction="enquiries per 100 sessions is above zero",
            falsification_test="instrument sessions and enquiries for 30 days",
        ),
        ClaimRecord(
            claim_id="C6",
            exact_claim=(
                "the HaluEval replication (QA 0.9475 vs ChatGPT 0.626) evidences the "
                "cognitive capability being sold"
            ),
            claim_type="scientific",
            business_decision_supported="whether the buyer should believe the CDI claim",
            evidence=(Tag.ANCHORED, Tag.EXTRAPOLATED),
            missing_evidence=(
                "any link between hallucination-detection accuracy and decision quality"
            ),
            mechanism="a replication on a public benchmark, reproduced 2026-07-25",
            implementation=Status.IMPLEMENTED,
            rivals=(
                Rival(
                    id="C6R1",
                    account="measurement_artifact",
                    distinct_prediction=(
                        "the margin collapses under a different aggregation "
                        "(whole/any/every shifts 0.948 -> 0.936)"
                    ),
                    failure_condition="the margin is stable across aggregations",
                ),
                Rival(
                    id="C6R2",
                    account="data_leakage",
                    distinct_prediction="the score drops on a held-out private set",
                    failure_condition="the score holds on unseen data",
                ),
            ),
            distinct_prediction="CDI packets are more accurate because of this result",
            falsification_test=(
                "measure decision traceability with and without the detector; a benchmark "
                "score that does not move the decision metric is not evidence for C2"
            ),
        ),
    ]


def _gaps_commercial() -> list[GapRecord]:
    return [
        GapRecord(
            gap_id="G1",
            gap_class=GapClass.EVIDENCE,
            affected_claim="C3",
            missing_construct="a measured delivery cost behind the published fee",
            missing_data=("delivery_hours", "hourly_cost", "sales_cost_per_won_deal"),
            consequence=(
                "the fee/policy contradiction is closed — GTM.md §4 now separates a chosen "
                "fee from a costed price — but whether the fee covers delivery is still "
                "unmeasured, so PricingInvariant cannot be evaluated"
            ),
            business_impact="a signed pilot may cost more to deliver than it earns",
            falsification_test="time one full pilot and compare against 12,000",
            minimal_delta="time one T1 delivery end to end and record the arithmetic",
            severity=Severity.HIGH,
        ),
        GapRecord(
            gap_id="G2",
            gap_class=GapClass.BUSINESS_TRANSLATION,
            affected_claim="C4",
            missing_construct="a written statement of work behind the rewritten offer",
            missing_data=("a written statement of work for T1",),
            consequence=(
                "the copy now describes the facilitated pilot and says the platform does "
                "not exist, so the expectation gap is closed at the point of sale; what "
                "remains is that no signed scope document exists to hold either side to it"
            ),
            business_impact="scope drift during delivery, with nothing to point at",
            falsification_test="hand the site copy to a buyer and ask what they expect to receive",
            minimal_delta="write the two-page T1 statement of work",
            severity=Severity.HIGH,
        ),
        GapRecord(
            gap_id="G3",
            gap_class=GapClass.CALIBRATION,
            affected_claim="C2",
            missing_construct="any prospective accuracy measurement",
            missing_data=("registered predictions from a real engagement",),
            consequence=(
                "'accuracy is measured, not asserted' is itself asserted; zero predictions "
                "have been registered outside the test suite"
            ),
            business_impact="the central differentiator is unevidenced at the point of sale",
            falsification_test="run 20 predictions to resolution and publish the counts",
            minimal_delta="run the first pilot on our own sales pipeline and publish the ledger",
            severity=Severity.HIGH,
        ),
    ]


def _gaps_method() -> list[GapRecord]:
    return [
        GapRecord(
            gap_id="G4",
            gap_class=GapClass.RESOURCE_RATIONALITY,
            affected_claim="C2",
            missing_construct="a baseline comparison",
            missing_data=("Arm B results",),
            consequence=(
                "if one written sentence of expectation captures most of the gain, the "
                "hypothesis board is unjustified cost"
            ),
            business_impact="we may be selling architecture where a habit would do",
            falsification_test="Arm B of the pilot protocol",
            minimal_delta="run Arm B first — it is cheaper than the product it might refute",
            severity=Severity.HIGH,
        ),
        GapRecord(
            gap_id="G5",
            gap_class=GapClass.GOVERNANCE,
            affected_claim="C2",
            missing_construct="contract language behind the now-enforced domain scope",
            missing_data=("prohibited-use clause",),
            consequence=(
                "build_packet now demands a named decision domain and refuses a BLOCKED "
                "one, so a hiring-shaped case cannot be produced by accident — the "
                "residual risk is a customer who names a permitted domain and applies "
                "the output elsewhere, which code cannot see"
            ),
            business_impact="regulatory exposure the pricing does not carry",
            falsification_test=(
                "attempt a hiring-shaped case: build_packet raises BLOCKED_DOMAIN "
                "(tests/services/cdi/test_cdi_policy.py::TestDomainScope)"
            ),
            minimal_delta="write the prohibited-use clause into the T1 statement of work",
            severity=Severity.MEDIUM,
        ),
        GapRecord(
            gap_id="G6",
            gap_class=GapClass.IDENTIFIABILITY,
            affected_claim="C6",
            missing_construct="a link from benchmark score to decision outcome",
            missing_data=("paired decision-quality measurements",),
            consequence=(
                "a strong benchmark result is being used as evidence for a different claim"
            ),
            business_impact="the strongest asset on the site supports the wrong proposition",
            falsification_test="measure decision traceability with and without the detector",
            minimal_delta="label the finding as an engineering result, not product evidence",
            severity=Severity.MEDIUM,
        ),
    ]


def _tombstones() -> list[Tombstone]:
    return [
        Tombstone(
            claim_id="C3-v1",
            original_claim="the CDI pilot is worth $12,000 / 150,000 UAH",
            evidence_at_the_time="a number typed into index.html:1358",
            test_performed="read the site and spec/GTM.md §4 side by side",
            failure_result=(
                "the site published a price while the pricing policy said every price was "
                "UNKNOWN; both were published, so one was false to any buyer who read both"
            ),
            cause_of_rejection=(
                "a chosen fee and a cost-derived price were being asserted as the same "
                "object; only the second requires a measurement, and neither document said "
                "which one it meant"
            ),
            reconsider_when=(
                "one T1 delivery has been timed end to end, at which point the fee can be "
                "restated as cost-covering or not"
            ),
        ),
        Tombstone(
            claim_id="C4-v1",
            original_claim=(
                "the offer is a system that predicts the next move and updates or discards "
                "models after an answer"
            ),
            evidence_at_the_time="the offer copy as published until 2026-07-29",
            test_performed="attempt the described flow with no facilitator present",
            failure_result="there is nothing to log into; no service, database or UI exists",
            cause_of_rejection=(
                "T2 capability was being sold while only T1 could be delivered; the copy "
                "described a workspace the roadmap had not reached"
            ),
            reconsider_when="the workspace exists and a buyer can run a case unaided",
        ),
    ]


def build() -> Audit:
    """Every record traces to a file, a command output, or an explicit UNKNOWN."""
    claims = _claims_core() + _claims_offer() + _claims_market()
    gaps = _gaps_commercial() + _gaps_method()
    tombstones = _tombstones()

    return Audit(subject=SUBJECT, claims=claims, gaps=gaps, tombstones=tombstones)


def invariants() -> list:
    """Financial invariants over the real offer. Most return UNKNOWN, and block."""
    price = _measured(
        "cdi_pilot_price", 12000.0, "USD", "index.html:1358", "read the published offer"
    )
    return [
        pricing_invariant(
            price,
            unknown("delivery_hours_cost", "USD", needs="time one full pilot delivery"),
            unknown("sales_cost_per_won_deal", "USD", needs="track hours from first contact"),
        ),
        capacity_invariant(
            unknown("committed_delivery_load", "hours", needs="count signed engagements"),
            unknown("available_capacity", "hours", needs="one operator's weekly hours"),
        ),
        runway_invariant(
            unknown("opening_cash", "USD", needs="bank balance"),
            unknown("collected_cash", "USD", needs="payments received"),
            unknown("operating_outflows", "USD", needs="monthly costs"),
        ),
        attribution_invariant(
            baseline_defined=True,  # Arm B is defined in PILOT_PROTOCOL.md
            counterfactual_defined=False,
            owner_named=False,
            window_named=True,
        ),
    ]


def contradictions() -> list[Contradiction]:
    return [
        Contradiction(
            contradiction_class=ContradictionClass.PRICE_COST,
            variables=("cdi_pilot_price", "delivery_hours_cost", "sales_cost_per_won_deal"),
            supplied_evidence="index.html:1358 lists 12000 USD / 150000 UAH",
            missing_data=("delivery_hours_cost", "sales_cost_per_won_deal"),
            violated_invariant="PricingInvariant (UNKNOWN — cannot be evaluated)",
            business_consequence="the offer may be sold below the cost of delivering it",
            corrective_requirement="time one delivery end to end before the next quote",
        ),
        Contradiction(
            contradiction_class=ContradictionClass.PRICING_POSITIONING,
            variables=("published_price", "GTM.md pricing policy"),
            supplied_evidence="site publishes 12000; spec/GTM.md §4 says every price is UNKNOWN",
            missing_data=(),
            violated_invariant="internal consistency between two published artifacts",
            business_consequence="one of the two documents is false to any buyer who reads both",
            corrective_requirement="reconcile: remove the number or retire the policy",
        ),
        Contradiction(
            contradiction_class=ContradictionClass.PILOT_PRODUCTION,
            variables=("site offer copy", "T1 delivery capability"),
            supplied_evidence="site describes a system that updates models; only T1 exists",
            missing_data=("statement of work",),
            violated_invariant="Product–Service consistency",
            business_consequence="expectation gap surfaces during delivery, after payment",
            corrective_requirement="describe the facilitated pilot in the words of the pilot",
        ),
        Contradiction(
            contradiction_class=ContradictionClass.PRODUCT_SERVICE,
            variables=("scalable software framing", "human facilitation delivery"),
            supplied_evidence="offer sits in a software catalogue; delivery is analyst hours",
            missing_data=("repeatability evidence", "automation coverage"),
            violated_invariant="margin structure of a service sold as a product",
            business_consequence="margin assumptions from software do not survive contact",
            corrective_requirement="price and staff it as a service until automation exists",
        ),
        Contradiction(
            contradiction_class=ContradictionClass.CAPACITY,
            variables=("committed_delivery_load", "available_capacity"),
            supplied_evidence="one operator; six offers published simultaneously",
            missing_data=("committed_delivery_load", "available_capacity"),
            violated_invariant="CapacityInvariant (UNKNOWN — cannot be evaluated)",
            business_consequence="two simultaneous wins may exceed deliverable capacity",
            corrective_requirement="state a concurrency limit on the offer page",
        ),
        Contradiction(
            contradiction_class=ContradictionClass.VALUE_MEASUREMENT,
            variables=("claimed decision improvement", "baseline", "attribution"),
            supplied_evidence="Arm B baseline is designed; no counterfactual, no named owner",
            missing_data=("decision owner", "counterfactual"),
            violated_invariant="AttributionInvariant (UNKNOWN)",
            business_consequence="value delivered cannot be attributed to the product",
            corrective_requirement="name the decision owner and the observation window per pilot",
        ),
    ]


def main(*, emit: Callable[[str], object] = print) -> int:
    audit = build()
    text = render(
        audit,
        intent=(
            "Decide whether the NEURON7X Cognitive Decision Intelligence offer, as published "
            "and as implemented, can be sold, delivered and paid for without a contradiction."
        ),
        verified_state=[
            "services/cdi/ implements the state model, registry, action gate and packet "
            "(OBSERVED: 85 tests pass; mypy --strict clean; 23/23 logic mutants killed)",
            "services/cdi/spec/ contains 14 specification documents (OBSERVED: files exist)",
            "index.html:1358 publishes the CDI pilot at 12000 USD / 150000 UAH (OBSERVED)",
            "services/cdi/spec/GTM.md §4 states every price is UNKNOWN (OBSERVED)",
            "no HTTP service, no database, no UI for CDI exists (OBSERVED: absent from repo)",
            "zero pilots, zero customers, zero registered predictions outside tests (OBSERVED)",
            "traffic, enquiries and conversion for the storefront: UNKNOWN (not instrumented)",
        ],
        mechanism_map=[
            "representation — Hypothesis/LatentEstimate/Observation: IMPLEMENTED",
            "state estimation — bind() sets supporting/contradicting: PARTIAL, no belief update",
            "memory — tombstones retained in-process only; no persistence: SPECIFIED_NOT_IMPLEMENTED",
            "inference — classify() over registered predictions: IMPLEMENTED, ordinal not Bayesian",
            "planning — absent; no action generation, only a supplied candidate: ABSENT",
            "decision — decide() gate ABSTAIN/ASK/RECOMMEND: IMPLEMENTED",
            "learning — nothing adapts from outcomes: ABSENT by design, stated in POLICY_MODEL.md",
            "adaptation — absent",
            "metacognition — abstention and UNKNOWN marking: IMPLEMENTED; no compute allocation",
            "theory of mind — competing latent goals per actor: IMPLEMENTED as representation, "
            "with no forward model, so goal inference stays SPECULATIVE by the inverse-planning rule",
            "communication/pragmatics — is_speech separates said from believed: IMPLEMENTED",
            "resource rationality — question burden 1-5 supplied by the operator: PARTIAL, "
            "no expected-value-of-information computation",
            "governance — requires_approval, no self-approval: IMPLEMENTED in the packet; "
            "no approval storage, no rollback, no audit export: SPECIFIED_NOT_IMPLEMENTED",
        ],
        contradictions=contradictions(),
        invariants=invariants(),
        sales_findings=[
            "twelve pipeline stages are defined with falsifiable exits (GTM.md) — no opportunity "
            "has yet traversed them, so stage-transition rates are UNKNOWN",
            "no empirical stage-transition data exists; therefore no close probability may be "
            "assigned to any opportunity",
            "economic buyer, champion and procurement path: UNKNOWN for every listed offer",
            "delivery capacity is one operator; six offers are published concurrently with no "
            "stated concurrency limit",
            "cash timing is unmodelled: no distinction on the site between booked and collected",
        ],
        resource_findings=[
            "the hypothesis board costs analyst minutes per decision; the cheaper baseline "
            "(one written expectation, Arm B) has never been run, so the marginal value of the "
            "architecture over the habit is UNKNOWN",
            "the core is stdlib-only and runs in milliseconds; compute cost is not the constraint",
            "the binding cost is human: hypothesis authoring and outcome recording",
            "an expensive apparatus is currently applied to zero decisions, which is the worst "
            "possible resource-rationality position: full cost, zero decision coverage",
        ],
        risks=[
            "CRITICAL — published price contradicts published pricing policy (G1)",
            "CRITICAL — sold capability (T2) exceeds deliverable capability (T1) (G2)",
            "HIGH — the differentiator 'accuracy is measured' has zero measurements (G3)",
            "HIGH — the cheap baseline that could refute the product has not been run (G4)",
            "HIGH — no control against out-of-scope use in hiring or lending (G5)",
            "MEDIUM — the strongest published result supports a different claim (G6)",
            "MEDIUM — single-operator capacity with six concurrent offers",
        ],
    )
    emit(text)
    gate, _ = audit.gate()
    return 0 if gate.value != "FAIL" else 1


if __name__ == "__main__":  # pragma: no cover - script entry
    raise SystemExit(main())
