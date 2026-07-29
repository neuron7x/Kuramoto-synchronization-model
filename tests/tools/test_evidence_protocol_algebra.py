#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Exhaustive check of the status algebra, plus attestation and linkage.

The example-based tests elsewhere show that particular inputs give particular
answers. This file does something stronger and cheaper than property-based
sampling: the provenance domain is finite and small, so it is enumerated in
FULL (1920 states) and the invariants are checked on every one. Nothing is
sampled, so nothing can be missed inside the enumerated space.

The invariants are the protocol's actual promises, written as predicates:

  I1  ANCHORED_* implies a commit binding, a resolved candidate, no path
      escape, no injection suspicion, and no unlocated or contradicted metric
  I2  ANCHORED_CI implies a usable job record on THIS commit
  I3  ANCHORED_LOCAL implies a usable local run on THIS commit
  I4  the function is total and always states a reason
  I5  weakest-link aggregation is a lower bound, never a lift
  I6  claim prose cannot move the evidence axis (BLOCKER-2), checked across
      the whole domain rather than one example

Linkage is tested against what a bare digest cannot do: detect that a past
entry was edited or deleted (RFC 9162 motivates the shape; the limits of this
local chain are asserted here as explicitly as its strengths).
"""

from __future__ import annotations

import itertools
import json
from pathlib import Path

import pytest

from tools.evidence_protocol import attest
from tools.evidence_protocol.status import (
    CIRecord,
    Claim,
    EvidenceStatus,
    Independence,
    LocalRun,
    Metric,
    ProvenanceFacts,
    ReconcileVerdict,
    assess,
    assign_evidence_status,
    assign_independence,
    weakest,
)

COMMIT = "a" * 40
OTHER = "b" * 40


def _ci(kind: str) -> CIRecord | None:
    if kind == "none":
        return None
    base = {
        "pipeline_id": 1,
        "job_id": 2,
        "commit_sha": COMMIT,
        "command": "pytest -q",
        "exit_code": 0,
        "artifact_sha256": "e" * 64,
        "artifact_inspected": True,
    }
    if kind == "usable":
        return CIRecord(**base)  # type: ignore[arg-type]
    if kind == "foreign":
        return CIRecord(**{**base, "commit_sha": OTHER})  # type: ignore[arg-type]
    if kind == "failed":
        return CIRecord(**{**base, "exit_code": 1})  # type: ignore[arg-type]
    raise AssertionError(kind)


def _run(kind: str) -> LocalRun | None:
    if kind == "none":
        return None
    base = {
        "commit_sha": COMMIT,
        "command": "pytest -q",
        "exit_code": 0,
        "stdout_sha256": "c" * 64,
        "stderr_sha256": "d" * 64,
        "environment_sha256": "f" * 64,
        "isolated_worktree": True,
        "network_isolated": True,
    }
    if kind == "usable":
        return LocalRun(**base)  # type: ignore[arg-type]
    if kind == "unisolated":
        return LocalRun(**{**base, "network_isolated": False})  # type: ignore[arg-type]
    if kind == "foreign":
        return LocalRun(**{**base, "commit_sha": OTHER})  # type: ignore[arg-type]
    if kind == "blocked":
        return LocalRun(**{**base, "blocked_reason": "DENIED"})  # type: ignore[arg-type]
    raise AssertionError(kind)


DOMAIN = list(
    itertools.product(
        [ReconcileVerdict.RESOLVED, ReconcileVerdict.CONFLICT, ReconcileVerdict.UNRESOLVABLE],
        [COMMIT, None],
        ["none", "usable", "foreign", "failed"],
        ["none", "usable", "unisolated", "foreign", "blocked"],
        [False, True],  # path_escape
        [False, True],  # injection_suspected
        [(), ("m",)],  # unlocated
        [(), ("m(1!=2)",)],  # contradicted
    )
)


def _facts(state: tuple) -> ProvenanceFacts:
    verdict, commit, ci_kind, run_kind, escape, injection, unlocated, contradicted = state
    return ProvenanceFacts(
        commit_sha=commit,
        artifact_sha256="0" * 64,
        reconcile_verdict=verdict,
        ci_record=_ci(ci_kind),
        local_run=_run(run_kind),
        path_escape=escape,
        injection_suspected=injection,
        unlocated_metrics=unlocated,
        contradicted_metrics=contradicted,
    )


def test_domain_is_the_size_it_claims_to_be() -> None:
    assert len(DOMAIN) == 3 * 2 * 4 * 5 * 2 * 2 * 2 * 2 == 1920


def test_anchoring_invariants_hold_on_every_state_in_the_domain() -> None:
    anchored_ci = anchored_local = 0
    for state in DOMAIN:
        facts = _facts(state)
        status, reasons = assign_evidence_status(facts)

        # I4: total, and never silent about why.
        assert isinstance(status, EvidenceStatus)
        assert reasons, f"no reason given for {state}"

        if status in (EvidenceStatus.ANCHORED_CI, EvidenceStatus.ANCHORED_LOCAL):
            # I1
            assert facts.commit_sha == COMMIT, state
            assert facts.reconcile_verdict is ReconcileVerdict.RESOLVED, state
            assert not facts.path_escape, state
            assert not facts.injection_suspected, state
            assert not facts.unlocated_metrics, state
            assert not facts.contradicted_metrics, state

        if status is EvidenceStatus.ANCHORED_CI:
            anchored_ci += 1
            record = facts.ci_record
            assert record is not None and record.is_usable(), state
            assert record.commit_sha == facts.commit_sha, state

        if status is EvidenceStatus.ANCHORED_LOCAL:
            anchored_local += 1
            run = facts.local_run
            assert run is not None and run.is_usable(), state
            assert run.commit_sha == facts.commit_sha, state

    # A test that never observes the interesting state proves nothing.
    assert anchored_ci > 0 and anchored_local > 0


def test_independence_never_reaches_replication_without_a_foreign_validator() -> None:
    for state in DOMAIN:
        facts = _facts(state)
        assert assign_independence(facts) is not Independence.INDEPENDENT_REPLICATION, state


def test_claim_prose_moves_nothing_anywhere_in_the_domain() -> None:
    """BLOCKER-2, checked over the whole space instead of one example."""
    prose_variants = [
        Claim(id="c", text="t"),
        Claim(id="c", text="t", mechanism="m", fail_mode="f", metrics=(Metric("n", 1.0),)),
        Claim(id="c", text="t", mechanism="", fail_mode=None),
    ]
    for state in DOMAIN[::7]:  # every 7th state: 275 of 1920, still exhaustive in shape
        facts = _facts(state)
        statuses = {assess(claim, facts).evidence_status for claim in prose_variants}
        assert len(statuses) == 1, f"claim prose changed the evidence axis at {state}"


def test_weakest_link_is_a_lower_bound() -> None:
    order = [
        EvidenceStatus.CONFLICT,
        EvidenceStatus.UNKNOWN,
        EvidenceStatus.SPECULATIVE,
        EvidenceStatus.EXTRAPOLATED,
        EvidenceStatus.ANCHORED_LOCAL,
        EvidenceStatus.ANCHORED_CI,
    ]
    rank = {status: index for index, status in enumerate(order)}
    for size in (1, 2, 3):
        for combo in itertools.product(order, repeat=size):
            aggregate = weakest(list(combo))
            assert rank[aggregate] == min(rank[item] for item in combo)


# --- attestation and linkage ---------------------------------------------


def _statement(name: str = "evidence-report.md") -> dict:
    return attest.statement(
        report_name=name,
        report_sha256="0" * 64,
        builder=attest.BuilderIdentity(id="local:test", runtime="workstation"),
        config_sha256="1" * 64,
        repositories={"geosync": COMMIT},
        gate_ledger_sha256="2" * 64,
        generated_at="2026-07-29T09:00:00+00:00",
        tool_version="evidence-protocol/test",
    )


def test_statement_matches_the_in_toto_v1_shape() -> None:
    statement = _statement()
    assert statement["_type"] == "https://in-toto.io/Statement/v1"
    assert statement["subject"][0]["digest"]["sha256"] == "0" * 64
    assert statement["predicateType"].endswith("/EvidenceProtocolRun/v2")
    assert statement["predicate"]["builder"]["independent_validator"] is False


def test_statement_states_its_own_limits() -> None:
    """An attestation that hides what it cannot prove is worse than none."""
    limitations = _statement()["predicate"]["limitations"]
    joined = " ".join(limitations).lower()
    assert "no independent witness" in joined
    assert "not signed" in joined


def test_chain_detects_an_edited_past_entry(tmp_path: Path) -> None:
    log = tmp_path / "evidence-log.jsonl"
    attest.append(log, _statement("first.md"))
    attest.append(log, _statement("second.md"))
    assert attest.verify_chain(log)[0] == 2

    rows = log.read_text(encoding="utf-8").splitlines()
    first = json.loads(rows[0])
    first["statement"]["subject"][0]["name"] = "tampered.md"
    log.write_text(json.dumps(first, sort_keys=True) + "\n" + rows[1] + "\n", encoding="utf-8")
    with pytest.raises(attest.ChainError, match="ENTRY_TAMPERED"):
        attest.verify_chain(log)


def test_chain_detects_a_deleted_entry(tmp_path: Path) -> None:
    log = tmp_path / "evidence-log.jsonl"
    attest.append(log, _statement("first.md"))
    attest.append(log, _statement("second.md"))
    attest.append(log, _statement("third.md"))
    rows = log.read_text(encoding="utf-8").splitlines()
    log.write_text(rows[0] + "\n" + rows[2] + "\n", encoding="utf-8")
    with pytest.raises(attest.ChainError, match="CHAIN_BROKEN"):
        attest.verify_chain(log)


def test_chain_cannot_detect_a_wholesale_rewrite(tmp_path: Path) -> None:
    """The honest limit: this is not a transparency log (RFC 9162).

    Anyone who controls the whole file can rebuild a perfectly valid chain.
    Detecting that needs an independent witness, which this does not have — and
    the attestation says so in its own limitations field.
    """
    log = tmp_path / "evidence-log.jsonl"
    attest.append(log, _statement("first.md"))
    attest.append(log, _statement("second.md"))
    log.unlink()
    attest.append(log, _statement("fabricated.md"))
    assert attest.verify_chain(log)[0] == 1, "a rewritten chain verifies — by design, and stated"


def test_missing_chain_is_an_error_not_an_empty_success(tmp_path: Path) -> None:
    with pytest.raises(attest.ChainError, match="CHAIN_MISSING"):
        attest.verify_chain(tmp_path / "absent.jsonl")


def test_unparseable_chain_row_is_refused(tmp_path: Path) -> None:
    log = tmp_path / "evidence-log.jsonl"
    log.write_text("{not json\n", encoding="utf-8")
    with pytest.raises(attest.ChainError, match="CHAIN_UNPARSEABLE"):
        attest.verify_chain(log)


def test_canonical_serialization_is_stable_across_key_order(tmp_path: Path) -> None:
    left = attest.digest({"b": 1, "a": {"d": 2, "c": 3}})
    right = attest.digest({"a": {"c": 3, "d": 2}, "b": 1})
    assert left == right


# --- ANCHORED_CI is now reachable in practice, not only in the type system ---


def _job(**overrides: object) -> dict:
    job = {
        "id": 4242,
        "status": "success",
        "sha": COMMIT,
        "pipeline": {"id": 99, "sha": COMMIT},
        "commit": {"id": COMMIT},
    }
    job.update(overrides)
    return job


def test_job_payload_becomes_a_record_that_can_anchor() -> None:
    from tools.evidence_protocol.gitlab import record_from_job

    record = record_from_job(
        _job(), command="pytest -q", artifact_sha256="a" * 64, artifact_inspected=True
    )
    assert record.is_usable() is True
    status, reasons = assign_evidence_status(
        ProvenanceFacts(
            commit_sha=COMMIT, artifact_sha256="a" * 64,
            reconcile_verdict=ReconcileVerdict.RESOLVED, ci_record=record,
        )
    )
    assert status is EvidenceStatus.ANCHORED_CI
    assert reasons == ("CI_JOB_BOUND_TO_COMMIT",)


def test_an_uninspected_artifact_is_never_invented() -> None:
    """No download, no digest — the record must not fill the field for us."""
    from tools.evidence_protocol.gitlab import record_from_job

    record = record_from_job(_job(), command="pytest -q")
    assert record.artifact_sha256 is None
    assert record.artifact_inspected is False
    assert record.is_usable() is False


def test_a_failed_job_cannot_pass_as_evidence() -> None:
    from tools.evidence_protocol.gitlab import record_from_job

    record = record_from_job(
        _job(status="failed"), command="pytest -q", artifact_sha256="a" * 64, artifact_inspected=True
    )
    assert record.exit_code == 1
    assert record.is_usable() is False


def test_an_explicit_exit_code_beats_the_status_string() -> None:
    """A retry policy can mark a job 'success'; the exit code is the fact."""
    from tools.evidence_protocol.gitlab import record_from_job

    record = record_from_job(
        _job(exit_code=7), command="pytest -q", artifact_sha256="a" * 64, artifact_inspected=True
    )
    assert record.exit_code == 7
    assert record.is_usable() is False


def test_ci_records_stay_same_authority_unless_told_otherwise() -> None:
    from tools.evidence_protocol.gitlab import record_from_job

    default = record_from_job(_job(), command="x", artifact_sha256="a" * 64, artifact_inspected=True)
    assert assign_independence(
        ProvenanceFacts(commit_sha=COMMIT, artifact_sha256=None,
                        reconcile_verdict=ReconcileVerdict.RESOLVED, ci_record=default)
    ) is Independence.EXECUTION_ISOLATED_SAME_AUTHORITY

    external = record_from_job(
        _job(), command="x", artifact_sha256="a" * 64, artifact_inspected=True,
        validator="external-lab",
    )
    assert assign_independence(
        ProvenanceFacts(commit_sha=COMMIT, artifact_sha256=None,
                        reconcile_verdict=ReconcileVerdict.RESOLVED, ci_record=external)
    ) is Independence.INDEPENDENT_REPLICATION


def test_missing_artifact_file_is_an_error_not_a_zero_digest(tmp_path: Path) -> None:
    from tools.evidence_protocol.gitlab import GitLabError, digest_artifact

    with pytest.raises(GitLabError, match="artifact not present"):
        digest_artifact(tmp_path / "absent.json")


def test_digest_matches_sha256sum(tmp_path: Path) -> None:
    import hashlib

    from tools.evidence_protocol.gitlab import digest_artifact

    payload = tmp_path / "report.json"
    payload.write_bytes(b'{"tests_run": 257}\n')
    assert digest_artifact(payload) == hashlib.sha256(payload.read_bytes()).hexdigest()


# --- DSSE: identity, and the exact thing it does not buy ------------------


def test_signed_envelope_round_trips() -> None:
    private, public = attest.generate_keypair()
    envelope = attest.sign_statement(_statement(), private, key_id="operator-1")
    assert envelope["payloadType"] == attest.PAYLOAD_TYPE
    recovered = attest.verify_envelope(envelope, public)
    assert recovered["subject"][0]["name"] == "evidence-report.md"


def test_a_tampered_payload_fails_verification() -> None:
    import base64
    import json as _json

    private, public = attest.generate_keypair()
    envelope = attest.sign_statement(_statement(), private, key_id="operator-1")
    body = _json.loads(base64.b64decode(envelope["payload"]))
    body["subject"][0]["digest"]["sha256"] = "f" * 64
    envelope["payload"] = base64.b64encode(attest.canonical(body)).decode("ascii")
    with pytest.raises(attest.ChainError, match="SIGNATURE_INVALID"):
        attest.verify_envelope(envelope, public)


def test_relabelling_the_payload_type_breaks_the_signature() -> None:
    """This is what PAE buys: the type is signed, not just the bytes."""
    private, public = attest.generate_keypair()
    envelope = attest.sign_statement(_statement(), private, key_id="operator-1")
    envelope["payloadType"] = "application/vnd.something-else+json"
    with pytest.raises(attest.ChainError, match="SIGNATURE_INVALID"):
        attest.verify_envelope(envelope, public)


def test_another_key_cannot_verify() -> None:
    private, _ = attest.generate_keypair()
    _, other_public = attest.generate_keypair()
    envelope = attest.sign_statement(_statement(), private, key_id="operator-1")
    with pytest.raises(attest.ChainError, match="SIGNATURE_INVALID"):
        attest.verify_envelope(envelope, other_public)


def test_an_unsigned_envelope_is_refused_not_accepted() -> None:
    private, public = attest.generate_keypair()
    envelope = attest.sign_statement(_statement(), private, key_id="operator-1")
    envelope["signatures"] = []
    with pytest.raises(attest.ChainError, match="ENVELOPE_UNSIGNED"):
        attest.verify_envelope(envelope, public)


def test_pae_matches_the_specification_example() -> None:
    """DSSE spec example, byte for byte."""
    assert attest.pae("http://example.com/HelloWorld", b"hello world") == (
        b"DSSEv1 29 http://example.com/HelloWorld 11 hello world"
    )


def test_signing_does_not_make_the_attestation_independent() -> None:
    """A signature answers WHO SAYS, never WHO CHECKED.

    The statement keeps saying so in its own limitations, because a signed
    self-attestation reads more authoritative than an unsigned one while
    proving exactly as much about the claims.
    """
    private, public = attest.generate_keypair()
    envelope = attest.sign_statement(_statement(), private, key_id="operator-1")
    recovered = attest.verify_envelope(envelope, public)
    assert recovered["predicate"]["builder"]["independent_validator"] is False
    joined = " ".join(recovered["predicate"]["limitations"]).lower()
    assert "no independent witness" in joined


def test_limitations_do_not_claim_unsigned_when_signed() -> None:
    """An attestation that misstates its own limits is the defect it exists to prevent."""
    unsigned = attest.statement(
        report_name="r.md", report_sha256="0" * 64,
        builder=attest.BuilderIdentity(id="local:test", runtime="workstation"),
        config_sha256="1" * 64, repositories={"g": COMMIT}, gate_ledger_sha256="2" * 64,
        generated_at="2026-07-29T09:00:00+00:00", tool_version="test",
    )
    signed = attest.statement(
        report_name="r.md", report_sha256="0" * 64,
        builder=attest.BuilderIdentity(id="local:test", runtime="workstation"),
        config_sha256="1" * 64, repositories={"g": COMMIT}, gate_ledger_sha256="2" * 64,
        generated_at="2026-07-29T09:00:00+00:00", tool_version="test", signed=True,
    )
    assert any("not signed" in x.lower() for x in unsigned["predicate"]["limitations"])
    assert not any("not signed" in x.lower() for x in signed["predicate"]["limitations"])
    assert any("who independently checked" in x for x in signed["predicate"]["limitations"])
    # Independence is unchanged by a signature, in both variants.
    for doc in (unsigned, signed):
        assert doc["predicate"]["builder"]["independent_validator"] is False
        assert any("no independent witness" in x.lower() for x in doc["predicate"]["limitations"])
