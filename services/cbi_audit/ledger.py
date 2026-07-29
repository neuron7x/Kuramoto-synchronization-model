#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Claim ledger, gap register, tombstones, and the eval-gate that closes them.

The auditor's own failure mode is the one it hunts: producing a coherent
narrative from fragmentary evidence. Three structures stop that here.

**A verdict is computed, never chosen.** `ClaimRecord.verdict` is a property
derived from what the claim has — evidence, a mechanism, rivals, a distinct
prediction, a falsification test. There is no setter, so an auditor who likes a
claim cannot promote it.

**Severity is tied to a named consequence.** A `GapRecord` without a stated
consequence is refused, because severity assigned from intuition is a feeling
with a label.

**Rejected claims are kept.** `Tombstone` preserves the claim, the evidence
available at the time, the test that killed it, and the conditions under which
it could be reconsidered. Deleting a dead claim erases the reason it died, and
the same idea returns next quarter wearing a new name.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable

from services.cbi_audit.evidence import AuditError, Status, Tag, weakest


class Verdict(Enum):
    SUPPORTED = "SUPPORTED"
    PARTIALLY_SUPPORTED = "PARTIALLY_SUPPORTED"
    UNTESTED = "UNTESTED"
    NON_IDENTIFIABLE = "NON_IDENTIFIABLE"
    CONTRADICTED = "CONTRADICTED"
    UNFALSIFIABLE = "UNFALSIFIABLE"
    NOT_IMPLEMENTED = "NOT_IMPLEMENTED"
    FINANCIALLY_INCOHERENT = "FINANCIALLY_INCOHERENT"
    UNKNOWN = "UNKNOWN"


class Severity(Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class GapClass(Enum):
    REPRESENTATION = "A_REPRESENTATION"
    MECHANISM = "B_MECHANISM"
    INFERENCE = "C_INFERENCE"
    IDENTIFIABILITY = "D_IDENTIFIABILITY"
    CAUSAL = "E_CAUSAL"
    TEMPORAL = "F_TEMPORAL"
    COUNTERFACTUAL = "G_COUNTERFACTUAL"
    CALIBRATION = "H_CALIBRATION"
    PROCESS_FIDELITY = "I_PROCESS_FIDELITY"
    GENERALIZATION = "J_GENERALIZATION"
    ADAPTATION = "K_ADAPTATION"
    RESOURCE_RATIONALITY = "L_RESOURCE_RATIONALITY"
    ACTION = "M_ACTION"
    GOVERNANCE = "N_GOVERNANCE"
    EVIDENCE = "O_EVIDENCE"
    BUSINESS_TRANSLATION = "P_BUSINESS_TRANSLATION"


@dataclass(frozen=True)
class Rival:
    """A competing explanation of the same observation."""

    id: str
    account: str
    distinct_prediction: str = ""
    failure_condition: str = ""

    @property
    def discriminating(self) -> bool:
        return bool(self.distinct_prediction.strip())

    @property
    def falsifiable(self) -> bool:
        return bool(self.failure_condition.strip())


#: The rival classes a cognitive-product claim must be tested against before it
#: may be called intelligence. Absence of any of these from an audit is itself a
#: finding — see `missing_rival_classes`.
REQUIRED_RIVAL_CLASSES = (
    "retrieval_or_memorization",
    "prompt_induced_role_imitation",
    "shallow_pattern_matching",
    "post_hoc_rationalization",
    "data_leakage",
    "deterministic_business_rule",
    "human_operator_intervention",
    "selection_or_survivorship_bias",
    "measurement_artifact",
    "sales_process_effect",
)


@dataclass
class ClaimRecord:
    """One claim, and everything that would be needed to believe it."""

    claim_id: str
    exact_claim: str
    claim_type: str
    business_decision_supported: str
    evidence: tuple[Tag, ...] = ()
    missing_evidence: tuple[str, ...] = ()
    mechanism: str = ""
    implementation: Status = Status.UNKNOWN
    rivals: tuple[Rival, ...] = ()
    distinct_prediction: str = ""
    falsification_test: str = ""
    contradicted_by: tuple[str, ...] = ()
    financially_incoherent_because: str = ""
    financial_dependency: tuple[str, ...] = ()
    operational_dependency: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.exact_claim.strip():
            raise AuditError("EMPTY_CLAIM: an audit needs the claim in the author's words")
        if not self.business_decision_supported.strip():
            raise AuditError(
                f"NO_BUSINESS_DECISION: {self.claim_id} names no decision it changes; "
                "a capability attached to no decision is a P-class translation gap"
            )

    @property
    def provenance(self) -> Tag:
        return weakest(self.evidence)

    @property
    def missing_rival_classes(self) -> tuple[str, ...]:
        """Rival classes nobody considered. Silence here is not agreement."""
        considered = {r.account for r in self.rivals}
        return tuple(name for name in REQUIRED_RIVAL_CLASSES if name not in considered)

    @property
    def verdict(self) -> Verdict:
        """Computed, never assigned. Checked worst-first so nothing is laundered."""
        if self.contradicted_by:
            return Verdict.CONTRADICTED
        if self.financially_incoherent_because.strip():
            return Verdict.FINANCIALLY_INCOHERENT
        if self.implementation in (Status.ABSENT, Status.SPECIFIED_NOT_IMPLEMENTED):
            return Verdict.NOT_IMPLEMENTED
        if not self.falsification_test.strip():
            return Verdict.UNFALSIFIABLE
        # Two or more live explanations and nothing that separates them.
        live = [r for r in self.rivals if r.discriminating]
        if len(self.rivals) >= 1 and not live:
            return Verdict.NON_IDENTIFIABLE
        if self.provenance is Tag.UNKNOWN:
            return Verdict.UNKNOWN
        if self.provenance in (Tag.SPECULATIVE, Tag.EXTRAPOLATED):
            return Verdict.UNTESTED
        if self.missing_evidence or self.implementation is Status.PARTIALLY_IMPLEMENTED:
            return Verdict.PARTIALLY_SUPPORTED
        return Verdict.SUPPORTED


@dataclass(frozen=True)
class GapRecord:
    """A missing construct, tied to what breaks because it is missing."""

    gap_id: str
    gap_class: GapClass
    affected_claim: str
    missing_construct: str
    consequence: str
    business_impact: str
    falsification_test: str
    minimal_delta: str
    severity: Severity
    missing_data: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.consequence.strip():
            raise AuditError(
                f"UNGROUNDED_SEVERITY: {self.gap_id} is rated {self.severity.value} with no "
                "named consequence; severity from intuition is a feeling with a label"
            )
        if not self.minimal_delta.strip():
            raise AuditError(
                f"NO_DELTA: {self.gap_id} states a problem with no smallest corrective "
                "change; a finding nobody can act on is commentary"
            )


@dataclass(frozen=True)
class Tombstone:
    """A dead claim, kept. The memory of ruins."""

    claim_id: str
    original_claim: str
    evidence_at_the_time: str
    test_performed: str
    failure_result: str
    cause_of_rejection: str
    reconsider_when: str

    def __post_init__(self) -> None:
        for name in ("test_performed", "failure_result", "cause_of_rejection"):
            if not str(getattr(self, name)).strip():
                raise AuditError(
                    f"SILENT_BURIAL: {self.claim_id} was dropped without {name}; a claim "
                    "that dies unrecorded returns next quarter under a new name"
                )


class EvalGate(Enum):
    PASS = "PASS"
    PASS_WITH_CAVEATS = "PASS_WITH_CAVEATS"
    FAIL = "FAIL"


#: Verdicts that kill the audit outright. Each names a way the central claim
#: fails rather than merely lacking support.
_FATAL = frozenset(
    {
        Verdict.CONTRADICTED,
        Verdict.UNFALSIFIABLE,
        Verdict.NON_IDENTIFIABLE,
        Verdict.FINANCIALLY_INCOHERENT,
        Verdict.NOT_IMPLEMENTED,
    }
)


@dataclass
class Audit:
    """The whole audit, whose gate is computed from its own contents."""

    subject: str
    claims: list[ClaimRecord] = field(default_factory=list)
    gaps: list[GapRecord] = field(default_factory=list)
    tombstones: list[Tombstone] = field(default_factory=list)

    def central(self, claim_id: str) -> ClaimRecord:
        for claim in self.claims:
            if claim.claim_id == claim_id:
                return claim
        raise AuditError(f"NO_SUCH_CLAIM: {claim_id}")

    def by_verdict(self, verdict: Verdict) -> tuple[ClaimRecord, ...]:
        return tuple(c for c in self.claims if c.verdict is verdict)

    def critical_gaps(self) -> tuple[GapRecord, ...]:
        return tuple(g for g in self.gaps if g.severity is Severity.CRITICAL)

    def gate(self) -> tuple[EvalGate, tuple[str, ...]]:
        """One verdict plus every reason for it. An audit with no claims FAILs."""
        reasons: list[str] = []
        if not self.claims:
            return EvalGate.FAIL, ("NO_CLAIMS: an audit that examined nothing passes nothing",)

        for claim in self.claims:
            if claim.verdict in _FATAL:
                reasons.append(f"{claim.claim_id}: {claim.verdict.value}")
        for gap in self.critical_gaps():
            reasons.append(f"{gap.gap_id}: CRITICAL {gap.gap_class.value} — {gap.consequence}")
        if reasons:
            return EvalGate.FAIL, tuple(reasons)

        caveats = [
            f"{c.claim_id}: {c.verdict.value}"
            for c in self.claims
            if c.verdict in (Verdict.UNTESTED, Verdict.PARTIALLY_SUPPORTED, Verdict.UNKNOWN)
        ]
        caveats += [
            f"{g.gap_id}: {g.severity.value} — {g.consequence}"
            for g in self.gaps
            if g.severity is Severity.HIGH
        ]
        if caveats:
            return EvalGate.PASS_WITH_CAVEATS, tuple(caveats)
        return EvalGate.PASS, ()


def merge_verdicts(verdicts: Iterable[Verdict]) -> Verdict:
    """Weakest link across an aggregate claim. No verdicts means UNKNOWN."""
    order = [
        Verdict.CONTRADICTED,
        Verdict.FINANCIALLY_INCOHERENT,
        Verdict.NOT_IMPLEMENTED,
        Verdict.UNFALSIFIABLE,
        Verdict.NON_IDENTIFIABLE,
        Verdict.UNKNOWN,
        Verdict.UNTESTED,
        Verdict.PARTIALLY_SUPPORTED,
        Verdict.SUPPORTED,
    ]
    collected = list(verdicts)
    if not collected:
        return Verdict.UNKNOWN
    return min(collected, key=order.index)
