#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Delta-2: three orthogonal axes, and the end of "CI is independent".

v1 had a single ladder. On it, a test report that was really executed and
really hashed could be pushed down to SPECULATIVE because its prose lacked the
word "mechanism" — content grading silently overwriting provenance grading
(BLOCKER-2). Two different questions were being answered by one variable:

  evidence_status      is this artifact really what it says it is?
  claim_boundary       is it enough for the sentence I want to publish?

They are separated here *structurally*, not by convention:
``assign_evidence_status`` accepts :class:`ProvenanceFacts` and cannot reach
claim text at all; ``assign_claim_boundary`` accepts a :class:`Claim` and
cannot reach a commit SHA. Neither can drift into the other's job, because
neither is handed the other's inputs.

A third axis records what actually happened to the code
(:class:`ReproductionStatus`), and a fourth records who checked
(:class:`Independence`) — which is where BLOCKER-4 dies. A GitLab job is a
different *execution context*, not a different *authority*: the pipeline, the
tests and the thresholds are all authored by the same party as the code. CI
therefore tops out at ``EXECUTION_ISOLATED_SAME_AUTHORITY``.
``INDEPENDENT_REPLICATION`` is reachable only when an attestation names a
validator outside the repository's authority.

D11: a candidate carries one assessment *per claim*, so an anchored metric and
an unevidenced causal story never share a verdict.
D15: a coverage number without its metric type is not a measurement.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from tools.evidence_protocol.falsifier import FalsifierResolution, Resolution


class EvidenceStatus(Enum):
    """How well the artifact's provenance is pinned. Nothing about content."""

    ANCHORED_CI = "ANCHORED_CI"
    ANCHORED_LOCAL = "ANCHORED_LOCAL"
    EXTRAPOLATED = "EXTRAPOLATED"
    SPECULATIVE = "SPECULATIVE"
    CONFLICT = "CONFLICT"
    UNKNOWN = "UNKNOWN"


class ClaimBoundary(Enum):
    """Whether the claim is self-sufficient. Nothing about provenance."""

    COMPLETE = "COMPLETE"
    INCOMPLETE = "INCOMPLETE"


class ReproductionStatus(Enum):
    CI_RECORDED = "CI_RECORDED"
    LOCALLY_REPRODUCED = "LOCALLY_REPRODUCED"
    NOT_REPRODUCED = "NOT_REPRODUCED"
    BLOCKED = "BLOCKED"


class Independence(Enum):
    """Who produced the evidence, relative to who wrote the code."""

    SELF_ATTESTED = "SELF_ATTESTED"
    EXECUTION_ISOLATED_SAME_AUTHORITY = "EXECUTION_ISOLATED_SAME_AUTHORITY"
    INDEPENDENT_REPLICATION = "INDEPENDENT_REPLICATION"


class ReconcileVerdict(Enum):
    """Result of Delta-3 reconciliation, consumed here as a provenance fact."""

    RESOLVED = "RESOLVED"
    CONFLICT = "CONFLICT"
    UNRESOLVABLE = "UNRESOLVABLE"


# Weakest-link ordering: a bundle is never stronger than its weakest member.
_STATUS_STRENGTH: dict[EvidenceStatus, int] = {
    EvidenceStatus.CONFLICT: 0,
    EvidenceStatus.UNKNOWN: 1,
    EvidenceStatus.SPECULATIVE: 2,
    EvidenceStatus.EXTRAPOLATED: 3,
    EvidenceStatus.ANCHORED_LOCAL: 4,
    EvidenceStatus.ANCHORED_CI: 5,
}

_COVERAGE_METRIC_TYPES = frozenset({"branch", "line", "statement", "combined"})


@dataclass(frozen=True)
class CIRecord:
    """A GitLab job, reduced to the fields that can be checked byte-wise."""

    pipeline_id: int
    job_id: int
    commit_sha: str
    command: str
    exit_code: int
    artifact_sha256: str | None
    artifact_inspected: bool
    validator: str = "repository_authority"

    def is_usable(self) -> bool:
        return (
            self.pipeline_id > 0
            and self.job_id > 0
            and bool(self.commit_sha)
            and bool(self.command)
            and self.exit_code == 0
            and bool(self.artifact_sha256)
            and self.artifact_inspected
        )


@dataclass(frozen=True)
class LocalRun:
    """A reproduction attempt, reduced to the same kind of checkable fields."""

    commit_sha: str
    command: str
    exit_code: int
    stdout_sha256: str
    stderr_sha256: str
    environment_sha256: str
    isolated_worktree: bool
    network_isolated: bool
    timed_out: bool = False
    blocked_reason: str | None = None
    stdout_excerpt: str = ""
    """Bounded copy of stdout, kept so a *computed* metric can be located.

    The digest above stays the authority; this is a convenience window over the
    same bytes. When the command's output is where the number lives (a counter
    script, a coverage summary), a protocol that only reads files on disk would
    call a genuinely measured claim unlocatable.
    """
    stdout_truncated: bool = False

    def is_usable(self) -> bool:
        """D13: an executed command with unhashed output is not evidence."""
        return (
            bool(self.commit_sha)
            and self.exit_code == 0
            and not self.timed_out
            and self.blocked_reason is None
            and bool(self.stdout_sha256)
            and bool(self.stderr_sha256)
            and bool(self.environment_sha256)
            and self.isolated_worktree
            and self.network_isolated
        )


@dataclass(frozen=True)
class ProvenanceFacts:
    """Everything the evidence axis is allowed to see. No claim text here."""

    commit_sha: str | None
    artifact_sha256: str | None
    reconcile_verdict: ReconcileVerdict
    ci_record: CIRecord | None = None
    local_run: LocalRun | None = None
    path_escape: bool = False
    injection_suspected: bool = False
    contradicted_metrics: tuple[str, ...] = ()
    """Metrics whose value the artifact states DIFFERENTLY from the claim.

    Absence is missing evidence; contradiction is counter-evidence. Collapsing
    the two would let an artifact that refutes a claim read like one that is
    merely silent about it.
    """
    unlocated_metrics: tuple[str, ...] = ()
    """Metric names the claim asserts that the artifact's bytes do not contain.

    This is the byte-level break in the false-ANCHORED chain from the v1 audit
    (README claim -> nearby report -> exit 0 -> ANCHORED): an artifact that does
    not carry the number cannot anchor a claim about that number. It is a
    measurement over the artifact, not a judgement about prose.
    """


@dataclass(frozen=True)
class Metric:
    """A number with the schema that makes it mean one thing (D15)."""

    name: str
    value: float
    metric_type: str | None = None

    def is_typed(self) -> bool:
        if "coverage" not in self.name.lower():
            return True
        return self.metric_type in _COVERAGE_METRIC_TYPES


@dataclass(frozen=True)
class Claim:
    """One publishable sentence, decomposed. No provenance fields here."""

    id: str
    text: str
    mechanism: str | None = None
    fail_mode: str | None = None
    metrics: tuple[Metric, ...] = ()
    mechanism_ref: str | None = None
    """Path or command the mechanism prose refers to — checked, not read."""
    falsifier_id: str | None = None
    """pytest node id that must be collectible for the claim to be COMPLETE."""


@dataclass(frozen=True)
class ClaimAssessment:
    """D11: per-claim verdict, so one weak claim cannot demote a strong one."""

    claim_id: str
    evidence_status: EvidenceStatus
    claim_boundary: ClaimBoundary
    reproduction_status: ReproductionStatus
    independence: Independence
    reasons: tuple[str, ...] = field(default_factory=tuple)


def assign_evidence_status(facts: ProvenanceFacts) -> tuple[EvidenceStatus, tuple[str, ...]]:
    """Grade provenance only. Content is not an input and cannot be one."""
    reasons: list[str] = []

    if facts.path_escape:
        return EvidenceStatus.CONFLICT, ("PATH_ESCAPE",)
    if facts.reconcile_verdict is ReconcileVerdict.CONFLICT:
        return EvidenceStatus.CONFLICT, ("CANDIDATE_CONTENT_DIVERGED",)
    if facts.reconcile_verdict is ReconcileVerdict.UNRESOLVABLE:
        return EvidenceStatus.UNKNOWN, ("PROVENANCE_UNRESOLVABLE",)
    if facts.injection_suspected:
        # Delta-7: reject this candidate, do not halt the run.
        return EvidenceStatus.SPECULATIVE, ("INJECTION_SUSPECTED",)
    if not facts.commit_sha:
        return EvidenceStatus.UNKNOWN, ("NO_COMMIT_BINDING",)
    if facts.contradicted_metrics:
        return EvidenceStatus.SPECULATIVE, (
            "METRIC_CONTRADICTED:" + ",".join(sorted(facts.contradicted_metrics)),
        )
    if facts.unlocated_metrics:
        return EvidenceStatus.SPECULATIVE, (
            "METRIC_NOT_IN_ARTIFACT:" + ",".join(sorted(facts.unlocated_metrics)),
        )

    ci = facts.ci_record
    if ci is not None and ci.is_usable():
        if ci.commit_sha == facts.commit_sha:
            return EvidenceStatus.ANCHORED_CI, ("CI_JOB_BOUND_TO_COMMIT",)
        reasons.append("CI_COMMIT_MISMATCH")

    run = facts.local_run
    if run is not None:
        if run.is_usable() and run.commit_sha == facts.commit_sha:
            return EvidenceStatus.ANCHORED_LOCAL, ("REPRODUCED_IN_ISOLATED_WORKTREE",)
        if run.blocked_reason:
            reasons.append(f"REPRODUCTION_BLOCKED:{run.blocked_reason}")
        elif run.timed_out:
            reasons.append("REPRODUCTION_TIMED_OUT")
        elif run.exit_code != 0:
            reasons.append(f"REPRODUCTION_EXIT_{run.exit_code}")
        elif not run.network_isolated:
            reasons.append("NETWORK_NOT_ISOLATED")
        elif not run.isolated_worktree:
            reasons.append("WORKTREE_NOT_ISOLATED")
        elif run.commit_sha != facts.commit_sha:
            reasons.append("REPRODUCTION_COMMIT_MISMATCH")

    if facts.artifact_sha256:
        reasons.append("ARTIFACT_IDENTIFIED_NOT_REPRODUCED")
        return EvidenceStatus.EXTRAPOLATED, tuple(reasons)

    reasons.append("NO_ARTIFACT_DIGEST")
    return EvidenceStatus.SPECULATIVE, tuple(reasons)


def assign_claim_boundary(
    claim: Claim, resolution: FalsifierResolution | None = None
) -> tuple[ClaimBoundary, tuple[str, ...]]:
    """Grade content only. A commit SHA is not an input and cannot be one.

    ``resolution`` carries the outcome of resolving the claim's mechanism
    reference and falsifier node (see :mod:`falsifier`). It is content-side
    evidence — whether the claim is *decomposed into something runnable* — and
    never says whether that runnable thing passed.
    """
    missing: list[str] = []
    if not (claim.mechanism or "").strip():
        missing.append("NO_MECHANISM")
    if not claim.metrics:
        missing.append("NO_METRIC")
    else:
        untyped = [metric.name for metric in claim.metrics if not metric.is_typed()]
        if untyped:
            missing.append("UNTYPED_METRIC:" + ",".join(sorted(untyped)))
    if not (claim.fail_mode or "").strip():
        missing.append("NO_FAIL_MODE")
    if resolution is None:
        missing.append("FALSIFIER_UNRESOLVED")
    else:
        if resolution.falsifier is not Resolution.RESOLVED:
            missing.append(f"FALSIFIER_{resolution.falsifier.value}")
        if resolution.mechanism is not Resolution.RESOLVED:
            missing.append(f"MECHANISM_REF_{resolution.mechanism.value}")
    if missing:
        return ClaimBoundary.INCOMPLETE, tuple(missing)
    return ClaimBoundary.COMPLETE, ()


def assign_reproduction_status(facts: ProvenanceFacts) -> ReproductionStatus:
    run = facts.local_run
    if run is not None:
        if run.blocked_reason or run.timed_out:
            return ReproductionStatus.BLOCKED
        if run.is_usable():
            return ReproductionStatus.LOCALLY_REPRODUCED
    ci = facts.ci_record
    if ci is not None and ci.is_usable():
        return ReproductionStatus.CI_RECORDED
    return ReproductionStatus.NOT_REPRODUCED


def assign_independence(facts: ProvenanceFacts) -> Independence:
    """BLOCKER-4: CI buys isolation, never independence."""
    ci = facts.ci_record
    if ci is not None and ci.is_usable():
        if ci.validator and ci.validator != "repository_authority":
            return Independence.INDEPENDENT_REPLICATION
        return Independence.EXECUTION_ISOLATED_SAME_AUTHORITY
    return Independence.SELF_ATTESTED


def assess(
    claim: Claim, facts: ProvenanceFacts, resolution: FalsifierResolution | None = None
) -> ClaimAssessment:
    """Compose the axes without letting either overwrite the other."""
    evidence_status, evidence_reasons = assign_evidence_status(facts)
    boundary, boundary_reasons = assign_claim_boundary(claim, resolution)
    return ClaimAssessment(
        claim_id=claim.id,
        evidence_status=evidence_status,
        claim_boundary=boundary,
        reproduction_status=assign_reproduction_status(facts),
        independence=assign_independence(facts),
        reasons=tuple(evidence_reasons) + tuple(boundary_reasons),
    )


def weakest(statuses: list[EvidenceStatus]) -> EvidenceStatus:
    """Aggregate by weakest link — a bundle cannot outrank its worst member."""
    if not statuses:
        return EvidenceStatus.UNKNOWN
    return min(statuses, key=lambda status: _STATUS_STRENGTH[status])


def publishable(assessment: ClaimAssessment) -> bool:
    """The only place the two axes meet: publishing needs both to hold."""
    anchored = assessment.evidence_status in (
        EvidenceStatus.ANCHORED_CI,
        EvidenceStatus.ANCHORED_LOCAL,
    )
    return anchored and assessment.claim_boundary is ClaimBoundary.COMPLETE
