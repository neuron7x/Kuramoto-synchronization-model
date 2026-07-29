#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Teeth for Delta-2: the two axes cannot contaminate each other.

Every test here is written so that removing the corresponding rule in
``tools/evidence_protocol/status.py`` turns it red. The v1 audit's four
blocking findings are represented as executable predicates, not prose.
"""

from __future__ import annotations

import itertools

import pytest

from tools.evidence_protocol.falsifier import FalsifierResolution, Resolution
from tools.evidence_protocol.status import (
    CIRecord,
    Claim,
    ClaimBoundary,
    EvidenceStatus,
    Independence,
    LocalRun,
    Metric,
    ProvenanceFacts,
    ReconcileVerdict,
    ReproductionStatus,
    assess,
    assign_claim_boundary,
    assign_evidence_status,
    assign_independence,
    publishable,
    weakest,
)

COMMIT = "a" * 40

RESOLVED = FalsifierResolution(
    falsifier_id="tests/x.py::test_y",
    falsifier=Resolution.RESOLVED,
    mechanism_ref="tools/x.py",
    mechanism=Resolution.RESOLVED,
)
DANGLING = FalsifierResolution(
    falsifier_id="tests/gone.py::test_y",
    falsifier=Resolution.DANGLING,
    mechanism_ref="tools/x.py",
    mechanism=Resolution.RESOLVED,
)


def usable_local_run(**overrides: object) -> LocalRun:
    fields: dict[str, object] = {
        "commit_sha": COMMIT,
        "command": "python -m pytest -q",
        "exit_code": 0,
        "stdout_sha256": "b" * 64,
        "stderr_sha256": "c" * 64,
        "environment_sha256": "d" * 64,
        "isolated_worktree": True,
        "network_isolated": True,
    }
    fields.update(overrides)
    return LocalRun(**fields)  # type: ignore[arg-type]


def usable_ci_record(**overrides: object) -> CIRecord:
    fields: dict[str, object] = {
        "pipeline_id": 12,
        "job_id": 34,
        "commit_sha": COMMIT,
        "command": "python -m pytest -q",
        "exit_code": 0,
        "artifact_sha256": "e" * 64,
        "artifact_inspected": True,
    }
    fields.update(overrides)
    return CIRecord(**fields)  # type: ignore[arg-type]


def facts(**overrides: object) -> ProvenanceFacts:
    fields: dict[str, object] = {
        "commit_sha": COMMIT,
        "artifact_sha256": "f" * 64,
        "reconcile_verdict": ReconcileVerdict.RESOLVED,
    }
    fields.update(overrides)
    return ProvenanceFacts(**fields)  # type: ignore[arg-type]


# --- BLOCKER-2 ------------------------------------------------------------


def test_claim_content_cannot_move_the_evidence_axis() -> None:
    """A reproduced, hashed run stays ANCHORED whatever the prose says."""
    provenance = facts(local_run=usable_local_run())
    statuses = set()
    for mechanism, fail_mode, metrics in itertools.product(
        [None, "", "resource-bounded runtime reconfiguration"],
        [None, "", "coverage below 0.90 fails the gate"],
        [(), (Metric("test_count", 257.0),)],
    ):
        claim = Claim(
            id="C",
            text="257 tests pass",
            mechanism=mechanism,
            fail_mode=fail_mode,
            metrics=metrics,
        )
        statuses.add(assess(claim, provenance).evidence_status)
    assert statuses == {EvidenceStatus.ANCHORED_LOCAL}, (
        "BLOCKER-2 REGRESSION: claim completeness changed the provenance grade; "
        f"observed {sorted(status.value for status in statuses)}"
    )


def test_incomplete_claim_can_still_be_anchored() -> None:
    """The pair (ANCHORED_LOCAL, INCOMPLETE) must be expressible."""
    assessment = assess(
        Claim(id="C", text="it works"),
        facts(local_run=usable_local_run()),
    )
    assert assessment.evidence_status is EvidenceStatus.ANCHORED_LOCAL
    assert assessment.claim_boundary is ClaimBoundary.INCOMPLETE
    assert not publishable(assessment)


def test_boundary_ignores_provenance_inputs() -> None:
    complete = Claim(
        id="C",
        text="branch coverage is 99%",
        mechanism="pytest --cov with branch measurement",
        fail_mode="coverage below the ratchet fails CI",
        metrics=(Metric("branch_coverage_percent", 99.0, metric_type="branch"),),
    )
    boundary, reasons = assign_claim_boundary(complete, RESOLVED)
    assert boundary is ClaimBoundary.COMPLETE
    assert reasons == ()


# --- BLOCKER-4 ------------------------------------------------------------


def test_ci_is_isolation_never_independence() -> None:
    assert assign_independence(facts(ci_record=usable_ci_record())) is (
        Independence.EXECUTION_ISOLATED_SAME_AUTHORITY
    ), "BLOCKER-4 REGRESSION: a same-authority pipeline was graded as independent"


def test_independent_replication_requires_a_foreign_validator() -> None:
    record = usable_ci_record(validator="external-lab")
    assert assign_independence(facts(ci_record=record)) is Independence.INDEPENDENT_REPLICATION


def test_no_ci_record_is_self_attested() -> None:
    assert assign_independence(facts(local_run=usable_local_run())) is Independence.SELF_ATTESTED


# --- ANCHORED preconditions (D13, Delta-5) --------------------------------


@pytest.mark.parametrize(
    ("override", "expected_reason"),
    [
        ({"stdout_sha256": ""}, "ARTIFACT_IDENTIFIED_NOT_REPRODUCED"),
        ({"network_isolated": False}, "NETWORK_NOT_ISOLATED"),
        ({"isolated_worktree": False}, "WORKTREE_NOT_ISOLATED"),
        ({"exit_code": 1}, "REPRODUCTION_EXIT_1"),
        ({"timed_out": True}, "REPRODUCTION_TIMED_OUT"),
        ({"blocked_reason": "DENIED_TOKEN:curl"}, "REPRODUCTION_BLOCKED:DENIED_TOKEN:curl"),
    ],
)
def test_local_anchoring_needs_every_link(override: dict[str, object], expected_reason: str) -> None:
    status, reasons = assign_evidence_status(facts(local_run=usable_local_run(**override)))
    assert status is not EvidenceStatus.ANCHORED_LOCAL
    assert expected_reason in reasons


def test_local_run_on_another_commit_does_not_anchor() -> None:
    status, reasons = assign_evidence_status(facts(local_run=usable_local_run(commit_sha="9" * 40)))
    assert status is EvidenceStatus.EXTRAPOLATED
    assert "REPRODUCTION_COMMIT_MISMATCH" in reasons


def test_ci_job_on_another_commit_does_not_anchor() -> None:
    status, reasons = assign_evidence_status(facts(ci_record=usable_ci_record(commit_sha="9" * 40)))
    assert status is EvidenceStatus.EXTRAPOLATED
    assert "CI_COMMIT_MISMATCH" in reasons


def test_uninspected_ci_artifact_does_not_anchor() -> None:
    status, _ = assign_evidence_status(facts(ci_record=usable_ci_record(artifact_inspected=False)))
    assert status is EvidenceStatus.EXTRAPOLATED


# --- the false-ANCHORED chain from the v1 audit ---------------------------


def test_artifact_without_the_claimed_number_cannot_anchor_it() -> None:
    """README claim -> nearby report -> exit 0 -> ANCHORED is cut here."""
    status, reasons = assign_evidence_status(
        facts(ci_record=usable_ci_record(), unlocated_metrics=("test_count",))
    )
    assert status is EvidenceStatus.SPECULATIVE
    assert reasons == ("METRIC_NOT_IN_ARTIFACT:test_count",)


# --- reconciliation feeds the axis, it does not bypass it -----------------


def test_candidate_conflict_beats_every_other_signal() -> None:
    status, _ = assign_evidence_status(
        facts(reconcile_verdict=ReconcileVerdict.CONFLICT, ci_record=usable_ci_record())
    )
    assert status is EvidenceStatus.CONFLICT


def test_unresolvable_provenance_is_unknown_not_speculative() -> None:
    status, _ = assign_evidence_status(facts(reconcile_verdict=ReconcileVerdict.UNRESOLVABLE))
    assert status is EvidenceStatus.UNKNOWN


def test_missing_commit_binding_is_unknown() -> None:
    status, _ = assign_evidence_status(facts(commit_sha=None))
    assert status is EvidenceStatus.UNKNOWN


def test_path_escape_is_a_conflict_not_a_note() -> None:
    status, reasons = assign_evidence_status(facts(path_escape=True))
    assert status is EvidenceStatus.CONFLICT
    assert reasons == ("PATH_ESCAPE",)


# --- D15 ------------------------------------------------------------------


def test_untyped_coverage_number_is_incomplete() -> None:
    claim = Claim(
        id="C",
        text="99% coverage",
        mechanism="pytest --cov",
        fail_mode="below ratchet fails",
        metrics=(Metric("coverage_percent", 99.0),),
    )
    boundary, reasons = assign_claim_boundary(claim, RESOLVED)
    assert boundary is ClaimBoundary.INCOMPLETE
    assert any(reason.startswith("UNTYPED_METRIC:") for reason in reasons)


def test_typed_coverage_number_is_complete() -> None:
    claim = Claim(
        id="C",
        text="99% branch coverage",
        mechanism="pytest --cov --cov-branch",
        fail_mode="below ratchet fails",
        metrics=(Metric("coverage_percent", 99.0, metric_type="branch"),),
    )
    assert assign_claim_boundary(claim, RESOLVED)[0] is ClaimBoundary.COMPLETE


# --- D11 + aggregation ----------------------------------------------------


def test_per_claim_verdicts_do_not_share_a_status() -> None:
    strong = assess(
        Claim(
            id="metric",
            text="257 tests",
            mechanism="pytest run",
            fail_mode="a failing test fails the gate",
            metrics=(Metric("test_count", 257.0),),
        ),
        facts(local_run=usable_local_run()),
    )
    weak = assess(
        Claim(id="causal", text="the runtime reconfigures itself per task"),
        facts(local_run=usable_local_run(), unlocated_metrics=("topology_changes",)),
    )
    assert strong.evidence_status is EvidenceStatus.ANCHORED_LOCAL
    assert weak.evidence_status is EvidenceStatus.SPECULATIVE
    assert weakest([strong.evidence_status, weak.evidence_status]) is EvidenceStatus.SPECULATIVE


def test_weakest_of_empty_is_unknown() -> None:
    assert weakest([]) is EvidenceStatus.UNKNOWN


def test_reproduction_axis_without_any_run_is_not_reproduced() -> None:
    assessment = assess(Claim(id="C", text="x"), facts())
    assert assessment.reproduction_status is ReproductionStatus.NOT_REPRODUCED


def test_reproduction_axis_records_a_ci_job() -> None:
    assessment = assess(Claim(id="C", text="x"), facts(ci_record=usable_ci_record()))
    assert assessment.reproduction_status is ReproductionStatus.CI_RECORDED


def test_reproduction_axis_reports_blocked_separately() -> None:
    assessment = assess(
        Claim(id="C", text="x"),
        facts(local_run=usable_local_run(blocked_reason="DENIED_TOKEN:curl")),
    )
    assert assessment.reproduction_status is ReproductionStatus.BLOCKED
    assert assessment.evidence_status is EvidenceStatus.EXTRAPOLATED


# --- substance of the completeness axis (A6, measured 2026-07-29) ---------


def test_placeholder_prose_no_longer_reads_as_complete() -> None:
    """v2.0 called mechanism='x', fail_mode='y' COMPLETE. That was shape, not substance."""
    claim = Claim(
        id="C",
        text="t",
        mechanism="x",
        fail_mode="y",
        metrics=(Metric("n", 1.0),),
    )
    boundary, reasons = assign_claim_boundary(claim, None)
    assert boundary is ClaimBoundary.INCOMPLETE
    assert "FALSIFIER_UNRESOLVED" in reasons


def test_dangling_falsifier_blocks_completeness() -> None:
    claim = Claim(
        id="C",
        text="t",
        mechanism="pytest run",
        fail_mode="a failing test fails the gate",
        metrics=(Metric("n", 1.0),),
        falsifier_id="tests/gone.py::test_y",
        mechanism_ref="tools/x.py",
    )
    boundary, reasons = assign_claim_boundary(claim, DANGLING)
    assert boundary is ClaimBoundary.INCOMPLETE
    assert "FALSIFIER_DANGLING" in reasons


def test_unresolved_mechanism_reference_blocks_completeness() -> None:
    claim = Claim(
        id="C",
        text="t",
        mechanism="pytest run",
        fail_mode="a failing test fails the gate",
        metrics=(Metric("n", 1.0),),
        falsifier_id="tests/x.py::test_y",
    )
    resolution = FalsifierResolution(
        falsifier_id="tests/x.py::test_y",
        falsifier=Resolution.RESOLVED,
        mechanism_ref=None,
        mechanism=Resolution.NOT_DECLARED,
    )
    boundary, reasons = assign_claim_boundary(claim, resolution)
    assert boundary is ClaimBoundary.INCOMPLETE
    assert "MECHANISM_REF_NOT_DECLARED" in reasons


def test_contradicted_metric_is_counter_evidence_not_silence() -> None:
    status, reasons = assign_evidence_status(
        facts(ci_record=usable_ci_record(), contradicted_metrics=("tests_run(3.0!=257.0)",))
    )
    assert status is EvidenceStatus.SPECULATIVE
    assert reasons[0].startswith("METRIC_CONTRADICTED")
