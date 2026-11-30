#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Verdicts are computed. An auditor who likes a claim cannot promote it.

The tests below are ordered the way the gate reasons: worst first. Each one
pins a route by which a bad claim could otherwise arrive at SUPPORTED.
"""

from __future__ import annotations

import pytest

from services.cbi_audit.evidence import AuditError, Status, Tag
from services.cbi_audit.ledger import (
    REQUIRED_RIVAL_CLASSES,
    Audit,
    ClaimRecord,
    EvalGate,
    GapClass,
    GapRecord,
    Rival,
    Severity,
    Tombstone,
    Verdict,
    merge_verdicts,
)


def _claim(
    cid: str = "C1",
    *,
    evidence: tuple[Tag, ...] = (Tag.OBSERVED,),
    implementation: Status = Status.IMPLEMENTED,
    falsification_test: str = "hidden holdout over 20 prospective decisions",
    rivals: tuple[Rival, ...] = (),
    missing_evidence: tuple[str, ...] = (),
    contradicted_by: tuple[str, ...] = (),
    financially_incoherent_because: str = "",
) -> ClaimRecord:
    return ClaimRecord(
        claim_id=cid,
        exact_claim="the system infers buyer intent",
        claim_type="cognitive",
        business_decision_supported="whether to escalate the deal",
        evidence=evidence,
        missing_evidence=missing_evidence,
        mechanism="competing hypotheses over recorded observations",
        implementation=implementation,
        rivals=rivals,
        distinct_prediction="procurement joins the next call",
        falsification_test=falsification_test,
        contradicted_by=contradicted_by,
        financially_incoherent_because=financially_incoherent_because,
    )


class TestClaimConstruction:
    def test_a_claim_with_no_business_decision_is_refused(self) -> None:
        with pytest.raises(AuditError, match="NO_BUSINESS_DECISION"):
            ClaimRecord(
                claim_id="C9",
                exact_claim="the system is intelligent",
                claim_type="cognitive",
                business_decision_supported="   ",
            )

    def test_an_empty_claim_is_refused(self) -> None:
        with pytest.raises(AuditError, match="EMPTY_CLAIM"):
            ClaimRecord(
                claim_id="C9",
                exact_claim="",
                claim_type="cognitive",
                business_decision_supported="anything",
            )


class TestVerdictComputation:
    def test_contradicted_beats_everything_else(self) -> None:
        claim = _claim(contradicted_by=("the log shows a human wrote the answer",))
        assert claim.verdict is Verdict.CONTRADICTED

    def test_financial_incoherence_outranks_a_working_implementation(self) -> None:
        claim = _claim(financially_incoherent_because="price below verified delivery cost")
        assert claim.verdict is Verdict.FINANCIALLY_INCOHERENT

    def test_a_specification_is_not_an_implementation(self) -> None:
        assert _claim(implementation=Status.SPECIFIED_NOT_IMPLEMENTED).verdict is (
            Verdict.NOT_IMPLEMENTED
        )

    def test_a_claim_with_no_falsification_test_is_unfalsifiable(self) -> None:
        assert _claim(falsification_test="  ").verdict is Verdict.UNFALSIFIABLE

    def test_rivals_that_predict_nothing_leave_the_claim_non_identifiable(self) -> None:
        claim = _claim(rivals=(Rival(id="R1", account="retrieval_or_memorization"),))
        assert claim.verdict is Verdict.NON_IDENTIFIABLE

    def test_one_discriminating_rival_lets_the_claim_be_judged_on_evidence(self) -> None:
        claim = _claim(
            rivals=(
                Rival(
                    id="R1",
                    account="retrieval_or_memorization",
                    distinct_prediction="accuracy collapses on unseen accounts",
                    failure_condition="accuracy holds out of distribution",
                ),
            )
        )
        assert claim.verdict is Verdict.SUPPORTED

    def test_speculative_evidence_yields_untested_not_supported(self) -> None:
        assert _claim(evidence=(Tag.SPECULATIVE,)).verdict is Verdict.UNTESTED

    def test_no_evidence_at_all_yields_unknown(self) -> None:
        assert _claim(evidence=()).verdict is Verdict.UNKNOWN

    def test_named_missing_evidence_caps_the_claim_at_partially_supported(self) -> None:
        assert _claim(missing_evidence=("runtime trace",)).verdict is (
            Verdict.PARTIALLY_SUPPORTED
        )

    def test_a_fully_evidenced_claim_reaches_supported(self) -> None:
        assert _claim().verdict is Verdict.SUPPORTED


class TestRivalCoverage:
    def test_unconsidered_rival_classes_are_reported_not_assumed_absent(self) -> None:
        claim = _claim(rivals=(Rival(id="R1", account="data_leakage", distinct_prediction="x"),))
        missing = claim.missing_rival_classes
        assert "retrieval_or_memorization" in missing
        assert "data_leakage" not in missing
        assert len(missing) == len(REQUIRED_RIVAL_CLASSES) - 1

    def test_a_claim_with_no_rivals_is_missing_every_class(self) -> None:
        assert len(_claim().missing_rival_classes) == len(REQUIRED_RIVAL_CLASSES)


class TestGapRecord:
    def test_severity_without_a_consequence_is_refused(self) -> None:
        with pytest.raises(AuditError, match="UNGROUNDED_SEVERITY"):
            GapRecord(
                gap_id="G1",
                gap_class=GapClass.MECHANISM,
                affected_claim="C1",
                missing_construct="belief-state object",
                consequence="",
                business_impact="none stated",
                falsification_test="inspect the schema",
                minimal_delta="add the object",
                severity=Severity.CRITICAL,
            )

    def test_a_gap_with_no_corrective_delta_is_refused(self) -> None:
        with pytest.raises(AuditError, match="NO_DELTA"):
            GapRecord(
                gap_id="G1",
                gap_class=GapClass.MECHANISM,
                affected_claim="C1",
                missing_construct="belief-state object",
                consequence="beliefs cannot be updated",
                business_impact="escalation decisions are unsupported",
                falsification_test="inspect the schema",
                minimal_delta="   ",
                severity=Severity.HIGH,
            )


class TestTombstone:
    @pytest.mark.parametrize(
        "field", ["test_performed", "failure_result", "cause_of_rejection"]
    )
    def test_a_claim_may_not_be_buried_silently(self, field: str) -> None:
        kwargs: dict[str, str] = {
            "claim_id": "C4",
            "original_claim": "the model predicts churn",
            "evidence_at_the_time": "one retrospective sample",
            "test_performed": "prospective holdout",
            "failure_result": "no better than base rate",
            "cause_of_rejection": "outcome leakage",
            "reconsider_when": "a prospective sample of 200 exists",
        }
        kwargs[field] = "  "
        with pytest.raises(AuditError, match="SILENT_BURIAL"):
            Tombstone(**kwargs)

    def test_a_fully_recorded_tombstone_survives(self) -> None:
        stone = Tombstone(
            claim_id="C4",
            original_claim="the model predicts churn",
            evidence_at_the_time="one retrospective sample",
            test_performed="prospective holdout",
            failure_result="no better than base rate",
            cause_of_rejection="outcome leakage",
            reconsider_when="a prospective sample of 200 exists",
        )
        assert stone.cause_of_rejection == "outcome leakage"


class TestGate:
    def test_an_audit_that_examined_nothing_fails(self) -> None:
        gate, reasons = Audit(subject="empty").gate()
        assert gate is EvalGate.FAIL
        assert "NO_CLAIMS" in reasons[0]

    def test_one_fatal_verdict_fails_the_whole_audit(self) -> None:
        audit = Audit(subject="x", claims=[_claim("C1"), _claim("C2", falsification_test="")])
        gate, reasons = audit.gate()
        assert gate is EvalGate.FAIL
        assert any("C2" in r for r in reasons)

    def test_a_critical_gap_fails_even_when_every_claim_is_supported(self) -> None:
        audit = Audit(
            subject="x",
            claims=[_claim("C1")],
            gaps=[
                GapRecord(
                    gap_id="G1",
                    gap_class=GapClass.GOVERNANCE,
                    affected_claim="C1",
                    missing_construct="rollback path",
                    consequence="an irreversible action cannot be undone",
                    business_impact="regulatory exposure",
                    falsification_test="attempt a rollback in staging",
                    minimal_delta="add a reversal endpoint",
                    severity=Severity.CRITICAL,
                )
            ],
        )
        assert audit.gate()[0] is EvalGate.FAIL

    def test_untested_claims_downgrade_to_caveats_not_failure(self) -> None:
        audit = Audit(subject="x", claims=[_claim("C1"), _claim("C2", evidence=(Tag.SPECULATIVE,))])
        gate, reasons = audit.gate()
        assert gate is EvalGate.PASS_WITH_CAVEATS
        assert any("UNTESTED" in r for r in reasons)

    def test_a_high_gap_is_a_caveat(self) -> None:
        audit = Audit(
            subject="x",
            claims=[_claim("C1")],
            gaps=[
                GapRecord(
                    gap_id="G2",
                    gap_class=GapClass.CALIBRATION,
                    affected_claim="C1",
                    missing_construct="prospective calibration",
                    consequence="confidence scores are unvalidated",
                    business_impact="over-trust in the ranking",
                    falsification_test="calibration curve over 100 predictions",
                    minimal_delta="log predictions before outcomes",
                    severity=Severity.HIGH,
                )
            ],
        )
        assert audit.gate()[0] is EvalGate.PASS_WITH_CAVEATS

    def test_everything_supported_and_no_gaps_passes_cleanly(self) -> None:
        gate, reasons = Audit(subject="x", claims=[_claim("C1")]).gate()
        assert (gate, reasons) == (EvalGate.PASS, ())

    def test_lookup_of_a_missing_claim_is_refused(self) -> None:
        with pytest.raises(AuditError, match="NO_SUCH_CLAIM"):
            Audit(subject="x", claims=[_claim("C1")]).central("C7")


class TestMergeVerdicts:
    def test_the_aggregate_takes_the_worst_component(self) -> None:
        assert merge_verdicts([Verdict.SUPPORTED, Verdict.CONTRADICTED]) is Verdict.CONTRADICTED
        assert merge_verdicts([Verdict.SUPPORTED, Verdict.UNTESTED]) is Verdict.UNTESTED

    def test_merging_nothing_is_unknown_not_supported(self) -> None:
        assert merge_verdicts([]) is Verdict.UNKNOWN
