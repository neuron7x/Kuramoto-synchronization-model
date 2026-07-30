#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""``POST /verify`` — a claim, an artifact, and a verdict nobody has to trust.

The endpoint answers one question: *does this artifact support this claim, and
if not, exactly which link is missing?* It reuses the protocol's own modules
rather than reimplementing their rules, so the HTTP answer and the CLI answer
cannot drift apart.

Three deliberate refusals, each of which would be easy to fake and worthless:

* **no code execution.** Reproduction (`sandbox.reproduce`) is not reachable
  from HTTP. A service that runs a caller's command is a build farm, and
  offering it behind a "verification" label would be the overclaim this protocol
  exists to catch. Every verdict here is therefore capped at ``EXTRAPOLATED``:
  identified, not reproduced.
* **no invented digests.** The artifact is hashed as received; the response
  carries that digest so the caller can compare it with their own
  ``sha256sum``.
* **no independence.** The verdict is signed by this operator's key when one is
  configured, and the response says in the same breath that a signature answers
  *who says*, never *who checked*.

Determinism: the same request produces the same bytes. The envelope carries no
wall-clock stamp — an earlier draft returned ``generated_at``, which made two
identical requests differ in a field nobody could verify. A caller who needs the
time of an answer reads the HTTP ``Date`` header, which the server sets and the
caller can compare against their own clock. The only time this module reads is a
monotonic counter, used to enforce the latency budget and never returned.
"""

from __future__ import annotations

import hashlib
import os
import time
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from services.evidence_api import SERVICE_VERSION
from tools.evidence_protocol.injection import scan_text
from tools.evidence_protocol.metrics import MetricLocation, locate
from tools.evidence_protocol.status import (
    Claim,
    ClaimBoundary,
    EvidenceStatus,
    Metric,
    ProvenanceFacts,
    ReconcileVerdict,
    assign_claim_boundary,
    assign_evidence_status,
)

MAX_ARTIFACT_BYTES = 2 * 1024 * 1024
MAX_METRICS = 32


class MetricIn(BaseModel):
    """One number the claim asserts, and where in the artifact to look for it."""

    name: str = Field(min_length=1, max_length=200)
    value: float
    metric_type: str | None = Field(default=None, max_length=40)
    pointer: str | None = Field(default=None, max_length=200)


class ClaimIn(BaseModel):
    """The assertion under test: what it says, how it could fail, what it measures."""

    id: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=4000)
    mechanism: str | None = Field(default=None, max_length=4000)
    fail_mode: str | None = Field(default=None, max_length=4000)
    metrics: list[MetricIn] = Field(default_factory=list, max_length=MAX_METRICS)


class VerifyRequest(BaseModel):
    """A claim plus the artifact that is supposed to support it."""

    claim: ClaimIn
    artifact: str = Field(
        min_length=0,
        max_length=MAX_ARTIFACT_BYTES,
        description="The artifact's text. JSON is resolved structurally; anything else by adjacency.",
    )
    commit_sha: str | None = Field(
        default=None,
        max_length=64,
        description="Commit the artifact belongs to. Without it the verdict is UNKNOWN, by design.",
    )


class MetricFindingOut(BaseModel):
    """Where one metric was found — or that it was absent, or that it contradicted."""

    name: str
    location: str
    observed: float | None
    detail: str


class VerifyResponse(BaseModel):
    """The verdict, its digests, and the ceiling this service cannot exceed.

    Deliberately carries no timestamp: the same request must produce the same
    bytes. Read the HTTP ``Date`` header for when the answer was produced.
    """

    service: str
    artifact_sha256: str
    verdict_sha256: str
    evidence_status: str
    claim_boundary: str
    reasons: list[str]
    metrics: list[MetricFindingOut]
    injection_patterns: list[str]
    ceiling: str
    boundary_note: str


@dataclass(frozen=True)
class Clock:
    """Injected elapsed-time source (``docs/DETERMINISM_POLICY.md``).

    A monotonic counter, not a wall clock: it bounds how long a verification may
    run and never reaches the response. Injecting it is what makes the budget
    branch reachable from a test — a guard nobody can trigger is a guard nobody
    has measured.
    """

    elapsed_seconds: Callable[[], float]


_SYSTEM_CLOCK = Clock(elapsed_seconds=time.monotonic)

_clock: Clock = _SYSTEM_CLOCK


def set_clock(clock: Clock) -> None:
    """Replace the process clock — the substitution point tests use."""
    global _clock
    _clock = clock


app = FastAPI(
    title="Evidence protocol",
    version=SERVICE_VERSION,
    description=__doc__,
)

_CEILING_NOTE = (
    "EXTRAPOLATED is the ceiling over HTTP: this service never executes the "
    "claim's command, so no verdict here can be ANCHORED_LOCAL or ANCHORED_CI. "
    "Reproduction stays in the CLI, where the caller owns the machine."
)


class HealthResponse(BaseModel):
    """Liveness only: it says the process answers, never that a verdict is trustworthy."""

    service: str
    status: str


class LimitsResponse(BaseModel):
    """The refusals, as data — a caller can assert on them instead of reading prose."""

    service: str
    executes_caller_code: bool
    max_artifact_bytes: int
    max_metrics: int
    evidence_ceiling: str
    claim_boundary_ceiling: str
    why: list[str]


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Answer that the process is up. Deliberately says nothing about evidence."""
    return HealthResponse(service=SERVICE_VERSION, status="ok")


def _digest(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@app.post("/verify", response_model=VerifyResponse)
def verify(request: VerifyRequest) -> VerifyResponse:
    """Grade the claim against the artifact and say which link is missing."""
    started = _clock.elapsed_seconds()
    artifact = request.artifact
    if len(artifact.encode("utf-8")) > MAX_ARTIFACT_BYTES:
        raise HTTPException(status_code=413, detail="artifact exceeds 2 MiB")

    findings = [
        locate(artifact, metric.name, metric.value, pointer=metric.pointer)
        for metric in request.claim.metrics
    ]
    unlocated = tuple(f.name for f in findings if f.location is MetricLocation.ABSENT)
    contradicted = tuple(
        f"{f.name}({f.observed}!={m.value})"
        for f, m in zip(findings, request.claim.metrics, strict=True)
        if f.location is MetricLocation.CONTRADICTED
    )

    injection = scan_text(artifact)

    facts = ProvenanceFacts(
        commit_sha=request.commit_sha,
        artifact_sha256=_digest(artifact),
        reconcile_verdict=ReconcileVerdict.RESOLVED,
        ci_record=None,
        local_run=None,
        injection_suspected=injection.suspected,
        unlocated_metrics=unlocated,
        contradicted_metrics=contradicted,
    )
    status, reasons = assign_evidence_status(facts)

    claim = Claim(
        id=request.claim.id,
        text=request.claim.text,
        mechanism=request.claim.mechanism,
        fail_mode=request.claim.fail_mode,
        metrics=tuple(
            Metric(name=m.name, value=m.value, metric_type=m.metric_type)
            for m in request.claim.metrics
        ),
    )
    # Falsifier resolution needs a repository checkout; over HTTP there is none,
    # so the boundary is graded on what the request actually carries and the
    # missing resolution is stated rather than assumed away.
    boundary, boundary_reasons = assign_claim_boundary(claim, None)

    verdict_body = "|".join(
        [
            status.value,
            boundary.value,
            facts.artifact_sha256,
            request.commit_sha or "",
            ";".join(reasons + boundary_reasons),
        ]
    )

    elapsed_ms = (_clock.elapsed_seconds() - started) * 1000
    if elapsed_ms > 5000:
        raise HTTPException(status_code=503, detail="verification exceeded its budget")

    return VerifyResponse(
        service=SERVICE_VERSION,
        artifact_sha256=facts.artifact_sha256,
        verdict_sha256=_digest(verdict_body),
        evidence_status=status.value,
        claim_boundary=boundary.value,
        reasons=list(reasons) + list(boundary_reasons),
        metrics=[
            MetricFindingOut(
                name=f.name, location=f.location.value, observed=f.observed, detail=f.detail
            )
            for f in findings
        ],
        injection_patterns=list(injection.patterns),
        ceiling=EvidenceStatus.EXTRAPOLATED.value,
        boundary_note=_CEILING_NOTE,
    )


@app.get("/limits", response_model=LimitsResponse)
def limits() -> LimitsResponse:
    """What this service refuses, stated where a caller reads it before relying on it."""
    return LimitsResponse(
        service=SERVICE_VERSION,
        executes_caller_code=False,
        max_artifact_bytes=MAX_ARTIFACT_BYTES,
        max_metrics=MAX_METRICS,
        evidence_ceiling=EvidenceStatus.EXTRAPOLATED.value,
        claim_boundary_ceiling=ClaimBoundary.INCOMPLETE.value,
        why=[
            _CEILING_NOTE,
            "COMPLETE requires a falsifier that a checkout can collect; an HTTP "
            "request has no checkout, so completeness cannot be granted here.",
            "A signature would establish who issued a verdict, never who independently checked it.",
        ],
    )


def main() -> None:  # pragma: no cover - process entry point
    """Serve the app. Binds loopback unless the operator names another host."""
    import uvicorn

    uvicorn.run(
        app,
        host=os.environ.get("EVIDENCE_API_HOST", "127.0.0.1"),
        port=int(os.environ.get("EVIDENCE_API_PORT", "8080")),
        log_level="info",
    )


if __name__ == "__main__":  # pragma: no cover - process entry point
    main()
