#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Evidence protocol v2 runner — G0..G9, one markdown artifact, no self-hash.

Usage::

    python -m tools.evidence_protocol.run --config protocol.json --out report.md
    python -m tools.evidence_protocol.run --config protocol.json --out report.md --reproduce
    python -m tools.evidence_protocol.run --verify report.md

Exit codes:
  0  report written (or verified) — every gate recorded
  1  the run halted fail-closed (bad config, containment breach, ledger hole)
  2  ``--verify`` found the payload digest does not match the report bytes
  4  invocation error

The runner never upgrades a status on its own authority. Every ANCHORED in the
output traces to a commit SHA plus either a GitLab job record or an isolated
local reproduction whose stdout, stderr and environment are hashed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from tools.evidence_protocol import SCHEMA_VERSION
from tools.evidence_protocol.config import (
    CandidateSpec,
    ClaimSpec,
    ConfigError,
    ProtocolConfig,
    load_config,
    utc_now,
)
from tools.evidence_protocol.freeze import render_report, verify_report
from tools.evidence_protocol.injection import InjectionAction, decide, scan_text
from tools.evidence_protocol.ledger import GateLedger, GateStatus, Role
from tools.evidence_protocol.reconcile import (
    CandidateReconciliation,
    GitFacts,
    reconcile_candidate,
    repository_facts,
)
from tools.evidence_protocol.sandbox import CommandSource, probe_network_isolation, reproduce
from tools.evidence_protocol.status import (
    CIRecord,
    Claim,
    ClaimAssessment,
    EvidenceStatus,
    LocalRun,
    Metric,
    ProvenanceFacts,
    ReconcileVerdict,
    assess,
    publishable,
    weakest,
)

EXIT_OK = 0
EXIT_HALT = 1
EXIT_VERIFY_FAILED = 2
EXIT_USAGE = 4


def _emit(text: str) -> None:
    sys.stdout.write(text if text.endswith("\n") else text + "\n")


def _now_iso() -> str:
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if epoch and epoch.isdigit():
        return datetime.fromtimestamp(int(epoch), tz=timezone.utc).isoformat()
    return utc_now().isoformat()


def _format_number(value: float) -> list[str]:
    """Byte-level shapes a number may take inside an artifact."""
    shapes = {repr(value)}
    if float(value).is_integer():
        shapes.add(str(int(value)))
    else:
        shapes.add(f"{value}")
    return sorted(shapes)


def locate_metrics(artifact_text: str, claim: ClaimSpec) -> tuple[str, ...]:
    """Names of claimed metrics whose value does not occur in the artifact.

    This is the cut in the false-ANCHORED chain: a report that does not contain
    the number cannot be the evidence for the number, no matter how green the
    command that produced it exited.
    """
    unlocated: list[str] = []
    for metric in claim.metrics:
        found = any(
            re.search(rf"(?<![0-9.]){re.escape(shape)}(?![0-9])", artifact_text)
            for shape in _format_number(metric.value)
        )
        if not found:
            unlocated.append(metric.name)
    return tuple(unlocated)


@dataclass(frozen=True)
class CandidateResult:
    repo_id: str
    path: str
    need_id: str
    reconciliation: CandidateReconciliation
    artifact_sha256: str | None
    injection: tuple[str, ...]
    excluded_by: str | None
    local_run: LocalRun | None
    assessments: tuple[ClaimAssessment, ...]

    @property
    def aggregate_status(self) -> EvidenceStatus:
        return weakest([item.evidence_status for item in self.assessments])


def _ci_record(raw: dict[str, Any] | None) -> CIRecord | None:
    """Build a CI record from a job mapping (e.g. ``glab api .../jobs/<id>``)."""
    if raw is None:
        return None
    try:
        return CIRecord(
            pipeline_id=int(raw.get("pipeline_id", 0)),
            job_id=int(raw.get("job_id", 0)),
            commit_sha=str(raw.get("commit_sha", "")),
            command=str(raw.get("command", "")),
            exit_code=int(raw.get("exit_code", 1)),
            artifact_sha256=(
                str(raw["artifact_sha256"]) if raw.get("artifact_sha256") is not None else None
            ),
            artifact_inspected=bool(raw.get("artifact_inspected", False)),
            validator=str(raw.get("validator", "repository_authority")),
        )
    except (TypeError, ValueError):
        return None


def _to_claim(spec: ClaimSpec) -> Claim:
    return Claim(
        id=spec.id,
        text=spec.text,
        mechanism=spec.mechanism,
        fail_mode=spec.fail_mode,
        metrics=tuple(
            Metric(name=metric.name, value=metric.value, metric_type=metric.metric_type)
            for metric in spec.metrics
        ),
    )


def _excluded_by(candidate: CandidateSpec, exclusions: tuple[str, ...]) -> str | None:
    haystack = " ".join((candidate.path, *candidate.tags)).lower()
    for token in exclusions:
        if token.lower() in haystack:
            return token
    return None


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


class Halt(RuntimeError):
    """Raised when the run must stop with its ledger intact."""

    def __init__(self, gate: str, reason: str) -> None:
        super().__init__(f"{gate}: {reason}")
        self.gate = gate
        self.reason = reason


def run_protocol(
    config: ProtocolConfig,
    *,
    fetch: bool = True,
    do_reproduce: bool = False,
    clock: Any = None,
) -> tuple[str, GateLedger, list[CandidateResult]]:
    """Execute G0..G9 and return (markdown report, ledger, results)."""
    tick = clock if clock is not None else _now_iso
    ledger = GateLedger(tick)
    now = utc_now()

    ledger.record(
        "G0",
        GateStatus.PASS,
        evidence=_digest(json.dumps(sorted(spec.id for spec in config.repositories))),
        role=Role.SCANNER,
    )

    facts_by_repo: dict[str, GitFacts] = {}
    fetch_failures: list[str] = []
    for spec in config.repositories:
        facts = repository_facts(spec, fetch=fetch)
        facts_by_repo[spec.id] = facts
        if facts.fetch_error:
            fetch_failures.append(spec.id)
    ledger.record(
        "G1",
        GateStatus.PASS if not fetch_failures else GateStatus.PARTIAL,
        evidence=_digest(
            json.dumps(
                {repo: facts_by_repo[repo].local_commit_sha or "" for repo in sorted(facts_by_repo)}
            )
        ),
        role=Role.SCANNER,
        blocker=",".join(sorted(fetch_failures)),
    )

    reconciliations: dict[tuple[str, str], CandidateReconciliation] = {}
    conflicts: list[str] = []
    for spec in config.repositories:
        for candidate in spec.candidates:
            result = reconcile_candidate(spec, candidate.path, facts_by_repo[spec.id])
            reconciliations[(spec.id, candidate.path)] = result
            if result.verdict is ReconcileVerdict.CONFLICT:
                conflicts.append(f"{spec.id}:{candidate.path}")
            if result.path_escape:
                ledger.record(
                    "G2",
                    GateStatus.HALT,
                    evidence="",
                    role=Role.SCANNER,
                    blocker=f"REJECTED_PATH_ESCAPE:{spec.id}:{candidate.path}",
                )
                raise Halt("G2", f"REJECTED_PATH_ESCAPE:{spec.id}:{candidate.path}")
    ledger.record(
        "G2",
        GateStatus.PASS_WITH_CONFLICTS if conflicts else GateStatus.PASS,
        evidence=_digest(
            json.dumps(
                {
                    f"{key[0]}:{key[1]}": value.local_blob_sha or ""
                    for key, value in sorted(reconciliations.items())
                }
            )
        ),
        role=Role.SCANNER,
        blocker=",".join(sorted(conflicts)),
    )

    # --- G3 extraction ---------------------------------------------------
    extracted: dict[tuple[str, str], tuple[str | None, str, tuple[str, ...]]] = {}
    for spec in config.repositories:
        for candidate in spec.candidates:
            path = spec.local_root / candidate.path
            try:
                raw = path.read_bytes()
            except OSError:
                extracted[(spec.id, candidate.path)] = ("", "", ())
                continue
            text = raw.decode("utf-8", errors="replace")
            finding = scan_text(text)
            action = decide(finding, on_execution_path=False, containment_violated=False)
            if action is InjectionAction.HALT_PIPELINE:  # pragma: no cover - defence in depth
                ledger.record(
                    "G3",
                    GateStatus.HALT,
                    evidence="",
                    role=Role.EXTRACTOR,
                    blocker=f"INJECTION_ON_EXECUTION_PATH:{spec.id}:{candidate.path}",
                )
                raise Halt("G3", "INJECTION_ON_EXECUTION_PATH")
            extracted[(spec.id, candidate.path)] = (
                hashlib.sha256(raw).hexdigest(),
                text,
                finding.patterns,
            )
    rejected = [key for key, value in extracted.items() if value[2]]
    ledger.record(
        "G3",
        GateStatus.PASS_WITH_CONFLICTS if rejected else GateStatus.PASS,
        evidence=_digest(
            json.dumps(
                {f"{key[0]}:{key[1]}": value[0] for key, value in sorted(extracted.items())}
            )
        ),
        role=Role.EXTRACTOR,
        blocker=",".join(sorted(f"{repo}:{path}" for repo, path in rejected)),
    )

    # --- G4 reproduction -------------------------------------------------
    runs: dict[tuple[str, str], LocalRun] = {}
    blocked: list[str] = []
    probe = probe_network_isolation() if do_reproduce else None
    if do_reproduce:
        for spec in config.repositories:
            for candidate in spec.candidates:
                if candidate.reproduction is None:
                    continue
                commit = facts_by_repo[spec.id].local_commit_sha
                if not commit:
                    blocked.append(f"{spec.id}:{candidate.path}:NO_COMMIT")
                    continue
                timeout = config.budget.command_timeout(utc_now())
                run = reproduce(
                    spec.local_root,
                    commit,
                    candidate.reproduction.command,
                    source=CommandSource(candidate.reproduction.source),
                    timeout_seconds=timeout,
                    probe=probe,
                )
                runs[(spec.id, candidate.path)] = run
                if run.blocked_reason or run.timed_out or run.exit_code != 0:
                    # G4 asks whether the command ran, not whether it anchors.
                    # Anchoring is decided in status.py, on isolation evidence.
                    blocked.append(f"{spec.id}:{candidate.path}")
    ledger.record(
        "G4",
        GateStatus.PASS if do_reproduce and not blocked else GateStatus.PARTIAL,
        evidence=_digest(
            json.dumps(
                {f"{key[0]}:{key[1]}": value.stdout_sha256 for key, value in sorted(runs.items())}
            )
        ),
        role=Role.CRITIC,
        blocker=",".join(sorted(blocked))
        if blocked
        else ("" if do_reproduce else "REPRODUCTION_NOT_REQUESTED"),
    )

    # --- G5 claim boundary ------------------------------------------------
    results: list[CandidateResult] = []
    for spec in config.repositories:
        for candidate in spec.candidates:
            key = (spec.id, candidate.path)
            reconciliation = reconciliations[key]
            artifact_digest, text, injection_patterns = extracted[key]
            # An unreadable candidate has no digest at all — not an empty one.
            artifact_sha = artifact_digest or None
            run = runs.get(key)
            # A computed metric may live in the command's output rather than in
            # the file on disk; the digest of that output is what binds it.
            searchable = text if run is None else text + "\n" + run.stdout_excerpt
            assessments: list[ClaimAssessment] = []
            for claim_spec in candidate.claims:
                facts = ProvenanceFacts(
                    commit_sha=reconciliation.git.local_commit_sha,
                    artifact_sha256=artifact_sha,
                    reconcile_verdict=reconciliation.verdict,
                    ci_record=_ci_record(candidate.ci_record),
                    local_run=run,
                    path_escape=reconciliation.path_escape,
                    injection_suspected=bool(injection_patterns),
                    unlocated_metrics=locate_metrics(searchable, claim_spec),
                )
                assessments.append(assess(_to_claim(claim_spec), facts))
            results.append(
                CandidateResult(
                    repo_id=spec.id,
                    path=candidate.path,
                    need_id=candidate.need_id,
                    reconciliation=reconciliation,
                    artifact_sha256=artifact_sha,
                    injection=injection_patterns,
                    excluded_by=_excluded_by(candidate, config.exclusion_filter),
                    local_run=run,
                    assessments=tuple(assessments),
                )
            )
    ledger.record(
        "G5",
        GateStatus.PASS,
        evidence=_digest(
            json.dumps(
                [
                    f"{item.repo_id}:{item.path}:{assessment.claim_id}:{assessment.claim_boundary.value}"
                    for item in results
                    for assessment in item.assessments
                ]
            )
        ),
        role=Role.CRITIC,
    )

    excluded = [f"{item.repo_id}:{item.path}" for item in results if item.excluded_by]
    ledger.record(
        "G6",
        GateStatus.PASS,
        evidence=_digest(json.dumps(sorted(excluded))),
        role=Role.CRITIC,
        blocker=",".join(sorted(excluded)),
    )

    ranked = rank(results)
    ledger.record(
        "G7",
        GateStatus.PASS,
        evidence=_digest(json.dumps([f"{item.repo_id}:{item.path}" for item in ranked])),
        role=Role.AUDITOR,
    )

    # The body is composed before G8/G9 so their evidence digests refer to
    # something that already exists. The ledger table is prepended afterwards:
    # hashing a document that contains the hash of itself is BLOCKER-1, and it
    # is not reintroduced here through the back door.
    body = render_body(config, facts_by_repo, ranked, now)
    budget_status = "exceeded" if config.budget.exceeded(utc_now()) else "met"
    ledger.record(
        "G8",
        GateStatus.PASS,
        evidence=hashlib.sha256(body.encode("utf-8")).hexdigest()[:16],
        role=Role.AUDITOR,
    )
    ledger.record(
        "G9",
        GateStatus.PASS if budget_status == "met" else GateStatus.FAIL,
        evidence=_digest(budget_status),
        role=Role.AUDITOR,
        blocker="" if budget_status == "met" else "BUDGET_EXCEEDED",
    )
    ledger.assert_complete()

    payload = render_header(config, ranked) + ledger.render_markdown() + body
    report = render_report(
        payload,
        generated_at=tick(),
        deadline=config.budget.deadline.isoformat(),
        budget_status=budget_status,
    )
    return report, ledger, ranked


_RANK_KEY = {
    EvidenceStatus.ANCHORED_CI: 0,
    EvidenceStatus.ANCHORED_LOCAL: 1,
    EvidenceStatus.EXTRAPOLATED: 2,
    EvidenceStatus.SPECULATIVE: 3,
    EvidenceStatus.CONFLICT: 4,
    EvidenceStatus.UNKNOWN: 5,
}


def rank(results: list[CandidateResult]) -> list[CandidateResult]:
    """Deterministic: strongest provenance first, ties broken by identity."""
    return sorted(
        results,
        key=lambda item: (
            1 if item.excluded_by else 0,
            _RANK_KEY[item.aggregate_status],
            item.repo_id,
            item.path,
        ),
    )


def render_header(config: ProtocolConfig, results: list[CandidateResult]) -> str:
    return "\n".join(
        [
            "# EVIDENCE REPORT",
            "",
            f"schema: {SCHEMA_VERSION}",
            f"repositories: {len(config.repositories)}",
            f"candidates: {len(results)}",
            "",
            "",
        ]
    )


def render_body(
    config: ProtocolConfig,
    facts_by_repo: dict[str, GitFacts],
    results: list[CandidateResult],
    now: datetime,
) -> str:
    lines: list[str] = [
        "## RECONCILIATION",
        "",
        "| repo | gitlab_project | remote_ref | local_head | remote_head | ancestry | fetch |",
        "|---|---|---|---|---|---|---|",
    ]
    for spec in config.repositories:
        facts = facts_by_repo[spec.id]
        lines.append(
            f"| {spec.id} | {spec.gitlab_project} | {spec.remote_ref} | "
            f"{(facts.local_commit_sha or '—')[:12]} | {(facts.remote_commit_sha or '—')[:12]} | "
            f"{facts.ancestry.value} | {'ERROR' if facts.fetch_error else 'ok'} |"
        )
    lines += [
        "",
        "## CANDIDATES",
        "",
        "| repo | path | need | blob_local | blob_remote | dirty | kind | verdict |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for item in results:
        rec = item.reconciliation
        lines.append(
            f"| {item.repo_id} | {item.path} | {item.need_id} | {(rec.local_blob_sha or '—')[:12]} | "
            f"{(rec.remote_blob_sha or '—')[:12]} | {'yes' if rec.dirty else 'no'} | "
            f"{rec.path_kind.value} | {rec.verdict.value} |"
        )
    lines += [
        "",
        "## CLAIMS",
        "",
        "| repo | path | claim | evidence_status | claim_boundary | reproduction | independence | publishable | reasons |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for item in results:
        for assessment in item.assessments:
            lines.append(
                f"| {item.repo_id} | {item.path} | {assessment.claim_id} | "
                f"{assessment.evidence_status.value} | {assessment.claim_boundary.value} | "
                f"{assessment.reproduction_status.value} | {assessment.independence.value} | "
                f"{'yes' if publishable(assessment) else 'no'} | "
                f"{'; '.join(assessment.reasons)} |"
            )
    lines += [
        "",
        "## BOUNDARY",
        "",
        "* `ANCHORED_*` grades provenance only. It never asserts the claim is complete.",
        "* `EXECUTION_ISOLATED_SAME_AUTHORITY` is the ceiling for CI evidence: the",
        "  pipeline, the tests and the thresholds share an author with the code.",
        "  Independent replication requires a validator outside that authority.",
        "* One runtime produced every gate row; role separation is declarative.",
        f"* Wall-clock reference: {now.isoformat()}",
        "",
    ]
    return "\n" + "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evidence protocol v2 runner")
    parser.add_argument("--config", type=Path, help="protocol config (JSON, or YAML with PyYAML)")
    parser.add_argument("--out", type=Path, help="path of the markdown report to write")
    parser.add_argument(
        "--verify", type=Path, help="verify the payload digest of an existing report"
    )
    parser.add_argument("--no-fetch", action="store_true", help="skip git fetch (offline)")
    parser.add_argument(
        "--reproduce", action="store_true", help="run declared reproduction commands"
    )
    args = parser.parse_args(argv)

    if args.verify is not None:
        try:
            data = args.verify.read_bytes()
        except OSError as exc:
            _emit(f"VERIFY_UNREADABLE: {exc}")
            return EXIT_USAGE
        ok, computed, declared = verify_report(data)
        _emit(f"computed: {computed}\ndeclared: {declared}\nmatch: {ok}")
        return EXIT_OK if ok else EXIT_VERIFY_FAILED

    if args.config is None or args.out is None:
        _emit("USAGE: --config <file> --out <file> | --verify <file>")
        return EXIT_USAGE

    try:
        config = load_config(args.config)
    except ConfigError as exc:
        _emit(f"G0 HALT: {exc}")
        return EXIT_HALT

    try:
        report, ledger, results = run_protocol(
            config, fetch=not args.no_fetch, do_reproduce=args.reproduce
        )
    except Halt as halt:
        _emit(f"{halt.gate} HALT: {halt.reason}")
        return EXIT_HALT

    args.out.write_text(report, encoding="utf-8")
    anchored = sum(
        1 for item in results for assessment in item.assessments if publishable(assessment)
    )
    total = sum(len(item.assessments) for item in results)
    _emit(
        f"report: {args.out}\ngates: {len(ledger.records)}/10\n"
        f"claims: {total}\npublishable: {anchored}"
    )
    return EXIT_OK


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
