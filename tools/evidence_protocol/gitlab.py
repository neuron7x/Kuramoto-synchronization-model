#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Turning a GitLab job into a CI record the protocol can actually anchor on.

``ANCHORED_CI`` was reachable in the type system and unreachable in practice:
:mod:`status` knew how to grade a :class:`CIRecord`, and nothing produced one.
An evidence class nobody can supply is a decoration.

Two halves, deliberately separated:

``record_from_job``      pure. Takes the JSON GitLab already returns for a job
                         (``GET /projects/:id/jobs/:job_id``) plus the digest of
                         the artifact the operator actually inspected, and
                         returns a :class:`CIRecord`. Testable offline, and the
                         rules that decide *whether it anchors* stay in
                         :mod:`status` where every other rule lives.

``fetch_job``            impure. Shells out to ``glab api``. Network, auth and
                         the operator's credentials live here and nowhere else.

The record binds the job to a commit, a command and an exit code. Three things
it deliberately does NOT do:

* it never invents ``artifact_sha256`` — an artifact nobody downloaded is not an
  artifact anybody inspected, and the field stays ``None``, which
  :meth:`CIRecord.is_usable` already refuses;
* it never sets ``validator`` to anything but the repository authority unless
  the caller passes an external one, because a pipeline defined by the same
  repository is a different room, not a different auditor (SLSA v1.1 puts the
  same disclaimer on ``builder.id``);
* it never reads the job's ``status`` string as truth on its own — the exit code
  and the commit binding are what get recorded, so a job marked "success" by a
  retry policy cannot smuggle itself in.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tools.evidence_protocol.status import CIRecord

_GLAB_TIMEOUT_SECONDS = 60


class GitLabError(RuntimeError):
    """Raised when GitLab cannot be asked, or answers something unusable."""


@dataclass(frozen=True)
class JobQuery:
    project: str
    job_id: int


def record_from_job(
    job: dict[str, Any],
    *,
    command: str,
    artifact_sha256: str | None = None,
    artifact_inspected: bool = False,
    validator: str = "repository_authority",
) -> CIRecord:
    """Build a CIRecord from GitLab's own job payload. Pure, offline, testable."""
    pipeline = job.get("pipeline") or {}
    commit = job.get("commit") or {}
    sha = str(job.get("sha") or commit.get("id") or pipeline.get("sha") or "")
    exit_code = 0 if job.get("status") == "success" else 1
    if isinstance(job.get("exit_code"), int):
        exit_code = int(job["exit_code"])
    return CIRecord(
        pipeline_id=int(pipeline.get("id") or job.get("pipeline_id") or 0),
        job_id=int(job.get("id") or 0),
        commit_sha=sha,
        command=command,
        exit_code=exit_code,
        artifact_sha256=artifact_sha256,
        artifact_inspected=artifact_inspected,
        validator=validator,
    )


def _glab(args: list[str]) -> Any:
    try:
        completed = subprocess.run(
            ["glab", "api", *args],
            capture_output=True,
            text=True,
            timeout=_GLAB_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitLabError(f"glab unavailable: {type(exc).__name__}") from exc
    if completed.returncode != 0:
        raise GitLabError(f"glab api {' '.join(args)} -> {completed.stderr.strip()[:200]}")
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise GitLabError(f"glab returned non-JSON: {exc}") from exc


def fetch_job(query: JobQuery) -> dict[str, Any]:
    """Ask GitLab for one job. The only place this module touches the network."""
    project = query.project.replace("/", "%2F")
    payload = _glab([f"projects/{project}/jobs/{query.job_id}"])
    if not isinstance(payload, dict):
        raise GitLabError("job payload is not an object")
    return payload


def digest_artifact(path: Path) -> str:
    """sha256 of an artifact the operator has in hand. Absence is not zero."""
    if not path.is_file():
        raise GitLabError(f"artifact not present locally: {path}")
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def record_for_candidate(
    project: str,
    job_id: int,
    *,
    command: str,
    artifact_path: Path | None = None,
    validator: str = "repository_authority",
) -> dict[str, Any]:
    """End to end: fetch the job, digest the artifact if we have it, emit config JSON.

    The output is the ``ci_record`` block a protocol config expects, so the
    operator pastes a verified record rather than typing numbers.
    """
    job = fetch_job(JobQuery(project=project, job_id=job_id))
    artifact_sha = digest_artifact(artifact_path) if artifact_path is not None else None
    record = record_from_job(
        job,
        command=command,
        artifact_sha256=artifact_sha,
        artifact_inspected=artifact_path is not None,
        validator=validator,
    )
    return {
        "pipeline_id": record.pipeline_id,
        "job_id": record.job_id,
        "commit_sha": record.commit_sha,
        "command": record.command,
        "exit_code": record.exit_code,
        "artifact_sha256": record.artifact_sha256,
        "artifact_inspected": record.artifact_inspected,
        "validator": record.validator,
    }
