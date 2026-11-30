#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Deterministic bootstrap physics scoring oracle.

This is not a rank generator. It is a fail-closed repository evidence scanner.
It scores only visible carriers: files, tests, artifacts, CI evidence, and
blockers. Full PR-gate evidence is still required before any final physical
rank claim.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TARGET_INTERVAL = [88.0, 92.0]
# Weakest-axis floor. NASA-STD-7009A composes model-credibility factors by their
# minimum, not their average: a composite claim may not outrank the weakest
# evidence supporting it. 70.0 is the lowest per-metric bar any axis declares in
# its own `threshold` field, so the floor asserts nothing stronger than the
# metrics already ask of themselves.
AXIS_FLOOR = 70.0


@dataclass(frozen=True)
class Metric:
    id: str
    weight: float
    score: float
    metric: str
    measurement_fn: str
    threshold: str
    failure_condition: str
    status: str
    evidence: tuple[str, ...]

    @property
    def weighted_score(self) -> float:
        return round(self.weight * self.score, 4)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "weight": self.weight,
            "score": self.score,
            "weighted_score": self.weighted_score,
            "metric": self.metric,
            "measurement_fn": self.measurement_fn,
            "threshold": self.threshold,
            "failure_condition": self.failure_condition,
            "status": self.status,
            "evidence": list(self.evidence),
        }


def exists(path: str) -> bool:
    return (ROOT / path).exists()


def text(path: str) -> str:
    candidate = ROOT / path
    if not candidate.exists() or not candidate.is_file():
        return ""
    return candidate.read_text(encoding="utf-8", errors="replace")


def contains(path: str, *needles: str) -> bool:
    body = text(path)
    return all(needle in body for needle in needles)


def json_file(path: str) -> dict[str, Any]:
    candidate = ROOT / path
    if not candidate.exists() or not candidate.is_file():
        return {}
    try:
        payload = json.loads(candidate.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def git_value(*args: str) -> str:
    try:
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()
    except Exception:
        return "UNKNOWN"


def _scored_commit_sha() -> str:
    """Commit being scored: ``$GITHUB_SHA`` then ``git rev-parse HEAD`` (else "")."""
    env_sha = os.environ.get("GITHUB_SHA", "").strip()
    if env_sha:
        return env_sha
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        return out.stdout.strip()
    except Exception:
        return ""


def ci_status() -> dict[str, bool]:
    evidence = json_file("artifacts/physics_validation/ci_evidence_summary.json")
    workflows = evidence.get("workflow_runs", [])
    # BLOCK-CI-001: count a workflow only if its evidence is bound to the scored
    # commit (head_sha == HEAD). Stale evidence copied from another PR is ignored.
    head_sha = _scored_commit_sha()
    successes = {
        str(item.get("name", ""))
        for item in workflows
        if item.get("status") == "completed"
        and item.get("conclusion") == "success"
        and bool(head_sha)
        and str(item.get("head_sha", "")) == head_sha
    }
    required_physics = {
        "Physics Invariants",
        "Physics Kernel Gate",
        "Physics Reliability Gate",
        "Commit Acceptor Gate",
        "Repo Integrity Gate",
    }
    release_gate = evidence.get("release_gate", {})
    return {
        "artifact_present": bool(evidence),
        "physics_runtime_green": required_physics <= successes,
        "full_pr_gate_green": bool(release_gate.get("pr_gate_success")),
    }


def invariant_execution() -> dict[str, Any]:
    """Measured invariant execution evidence (tools/invariant_execution_evidence.py).

    Fail-closed: the artifact counts only when it was produced for the scored
    commit *and* its own attestation was accepted. A stale, foreign-commit, or
    unattested artifact yields zero coverage — existence of the file is not
    evidence that any invariant test ran.
    """
    payload = json_file("artifacts/physics_validation/invariant_execution_evidence.json")
    attestation = payload.get("attestation", {})
    accepted = bool(attestation.get("accepted")) if isinstance(attestation, dict) else False
    bound = str(payload.get("commit", "")) == _scored_commit_sha() and bool(payload)
    summary = payload.get("summary", {}) if isinstance(payload.get("summary"), dict) else {}
    coverage = float(summary.get("p0_green_coverage", 0.0)) if accepted and bound else 0.0
    return {
        "artifact_present": bool(payload),
        "accepted": accepted and bound,
        "p0_green_coverage": coverage,
        "p0_declaration_coverage": (
            float(summary.get("p0_declaration_coverage", 0.0)) if bound else 0.0
        ),
        "unbacked_p0": len(summary.get("unbacked_p0", []) or []) if bound else 0,
        "red_p0": len(summary.get("red_p0", []) or []) if bound else 0,
    }


def build_metrics() -> list[Metric]:
    geosync_core = exists("docs/physics/geosync_core.md")
    t1_code = exists("core/kuramoto/kuramoto_ricci_engine.py")
    t1_tests = exists("tests/unit/physics/test_T1_kuramoto_ricci_boundary.py")
    claim_ledger = exists("docs/audit/claim_ledger.md")
    file_inventory = exists("docs/audit/file_inventory.md")
    units_table = exists("docs/physics/units_table.md")
    dimensional_test = exists("tests/physics/test_dimensional_homogeneity.py")
    convergence_test = exists("tests/physics/test_convergence.py")
    invariant_test = exists("tests/physics/test_invariants.py")
    null_test = exists("tests/physics/test_geosync_nulls.py")
    uq_plan = exists("docs/physics/uq_plan.md")
    uq_test = exists("tests/physics/test_uq_smoke.py")
    uq_artifact = exists("artifacts/physics_validation/uq_summary.json")
    replication_test = exists("tests/physics/test_replication.py")
    replication_artifact = exists("artifacts/physics_validation/replication_summary.json")
    reference_solver = exists("reproducibility/reference_solvers/geosync_kuramoto_numpy.py")
    ricci_test = exists("tests/physics/test_ricci_bridge.py")
    ricci_artifact = exists("artifacts/physics_validation/ricci_bridge_summary.json")
    interface_doc = exists("docs/physics/interface_contracts.md")
    interface_test = exists("tests/physics/test_interface_contracts.py")
    manifest = exists("reproducibility/manifest.json")
    traceability = exists("docs/physics/equation_traceability.md")
    ci = ci_status()
    ci_artifact = ci["artifact_present"]
    physics_ci = ci["physics_runtime_green"]

    has_rhs = contains(
        "core/kuramoto/kuramoto_ricci_engine.py",
        "kuramoto_ricci_rhs",
        "phase_transition_boundary",
        "order_parameter",
    )
    has_nulls = contains(
        "tests/unit/physics/test_T1_kuramoto_ricci_boundary.py",
        "test_negative_control_zero_coupling_phases_drift_apart",
        "test_negative_control_omega_nonzero_potential_can_increase",
    )
    has_boundary_tests = contains(
        "tests/unit/physics/test_T1_kuramoto_ricci_boundary.py",
        "test_phase_transition_boundary_complete_graph",
        "test_INV_KR1_subcritical_phi_negative_yields_low_R",
        "test_INV_KR1_supercritical_phi_positive_yields_high_R",
    )

    numerical_score = (
        86.0
        if physics_ci and convergence_test and replication_test
        else 82.0
        if t1_code and t1_tests and convergence_test and replication_test
        else 0.0
    )
    invariant_score = (
        88.0
        if physics_ci and t1_tests and has_boundary_tests and invariant_test
        else 80.0
        if t1_tests and has_boundary_tests and invariant_test
        else 0.0
    )
    falsifiability_score = (
        86.0
        if physics_ci and has_nulls and null_test and claim_ledger and ricci_test
        else 82.0
        if has_nulls and null_test and claim_ledger and ricci_test
        else 0.0
    )
    baseline_score = (
        85.0
        if physics_ci and null_test and ricci_artifact
        else 82.0
        if null_test and ricci_artifact
        else 0.0
    )
    uq_score = (
        74.0
        if physics_ci and uq_plan and uq_test and uq_artifact
        else 72.0
        if uq_plan and uq_test and uq_artifact
        else 0.0
    )
    reproducibility_score = (
        83.0
        if physics_ci and manifest and reference_solver and replication_artifact
        else 78.0
        if manifest and reference_solver and replication_artifact
        else 0.0
    )
    interface_score = (
        78.0
        if physics_ci and interface_doc and interface_test
        else 70.0
        if interface_doc and interface_test
        else 0.0
    )

    # S_traceability is MEASURED, not asserted: the score is the fraction of P0
    # invariants whose declared tests actually executed green under an
    # attestation bound to this commit. Carrier documents are a precondition,
    # never the evidence itself — an unattested run scores 0 regardless of how
    # many ledger/inventory/traceability files exist.
    invariant_exec = invariant_execution()
    carriers_present = bool(ci_artifact and claim_ledger and file_inventory and traceability)
    traceability_score = (
        round(100.0 * invariant_exec["p0_green_coverage"], 1) if carriers_present else 0.0
    )
    if not carriers_present:
        traceability_status = "FAIL_MISSING_CARRIERS"
    elif not invariant_exec["accepted"]:
        traceability_status = "FAIL_NO_ATTESTED_EXECUTION_EVIDENCE"
    elif invariant_exec["red_p0"]:
        traceability_status = "FAIL_P0_INVARIANT_TESTS_RED"
    else:
        traceability_status = "MEASURED_EXECUTION_EVIDENCE"

    return [
        Metric(
            "S_math_object",
            0.12,
            75.0 if geosync_core and t1_code and has_rhs and traceability else 0.0,
            "canonical mathematical object has equation/code carriers",
            "exists(docs/physics/geosync_core.md) and contains(T1 code symbols)",
            ">= 90 for final rank",
            "no single canonical object or missing RHS/boundary/order parameter code",
            "PARTIAL_PASS_TRACEABLE" if geosync_core and t1_code and has_rhs else "FAIL",
            ("docs/physics/geosync_core.md", "core/kuramoto/kuramoto_ricci_engine.py"),
        ),
        Metric(
            "S_dimensional_consistency",
            0.10,
            70.0 if units_table and dimensional_test else 0.0,
            "units declared and dimension tests present",
            "docs/physics/units_table.md and tests/physics/test_dimensional_homogeneity.py",
            ">= 85 for final rank",
            "range guards are mistaken for dimensional analysis",
            "PARTIAL_PASS_NO_TYPED_UNITS" if units_table and dimensional_test else "FAIL",
            ("docs/physics/units_table.md", "tests/physics/test_dimensional_homogeneity.py"),
        ),
        Metric(
            "S_numerical_stability",
            0.12,
            numerical_score,
            "trajectory implementation plus convergence and replication gates",
            "T1 trajectory, dt refinement, independent NumPy reference, CI evidence ledger",
            ">= 85 for final rank",
            "solver fabricates physics or dt refinement is not measured",
            (
                "RUNTIME_PARTIAL_PASS_PR_GATE_REQUIRED"
                if physics_ci
                else "PARTIAL_PASS_RUNTIME_REQUIRED"
            ),
            (
                "tests/physics/test_convergence.py",
                "tests/physics/test_replication.py",
                "artifacts/physics_validation/ci_evidence_summary.json",
            ),
        ),
        Metric(
            "S_invariant_preservation",
            0.12,
            invariant_score,
            "R bounds, boundary behavior, homogeneous potential, determinism",
            "static carriers plus physics CI evidence ledger",
            ">= 90 for final rank",
            "R outside [0,1], invalid Phi/Kc, non-finite theta, silent repair",
            (
                "RUNTIME_PARTIAL_PASS_PR_GATE_REQUIRED"
                if physics_ci
                else "PARTIAL_PASS_RUNTIME_REQUIRED"
            ),
            (
                "tests/unit/physics/test_T1_kuramoto_ricci_boundary.py",
                "tests/physics/test_invariants.py",
                "artifacts/physics_validation/ci_evidence_summary.json",
            ),
        ),
        Metric(
            "S_falsifiability",
            0.14,
            falsifiability_score,
            "nulls, H0/H1, negative controls, Ricci bridge smoke tests",
            "T1 negative controls plus dedicated null/Ricci tests and CI evidence ledger",
            ">= 90 for final rank",
            "positive signal survives K=0/shuffle/randomized nulls",
            (
                "RUNTIME_PARTIAL_PASS_PR_GATE_REQUIRED"
                if physics_ci
                else "PARTIAL_PASS_RUNTIME_REQUIRED"
            ),
            (
                "tests/physics/test_geosync_nulls.py",
                "tests/physics/test_ricci_bridge.py",
                "artifacts/physics_validation/ci_evidence_summary.json",
            ),
        ),
        Metric(
            "S_baseline_models",
            0.10,
            baseline_score,
            "explicit null model factory coverage",
            "K=0, phase shuffle, randomized omega, matched ER, Ricci bridge smoke",
            ">= 85 for final rank",
            "null model suite does not cover shuffled phases, ER graph, omega randomization",
            (
                "RUNTIME_PARTIAL_PASS_PR_GATE_REQUIRED"
                if physics_ci
                else "PARTIAL_PASS_RUNTIME_REQUIRED"
            ),
            (
                "tests/physics/test_geosync_nulls.py",
                "artifacts/physics_validation/ricci_bridge_summary.json",
            ),
        ),
        Metric(
            "S_UQ",
            0.08,
            uq_score,
            "uncertainty source, UQ smoke test, and artifact",
            "docs/physics/uq_plan.md, tests/physics/test_uq_smoke.py, uq_summary.json",
            ">= 70 for final rank",
            "confidence interval exists without prior/IC/noise/tolerance model",
            "RUNTIME_PARTIAL_PASS_PR_GATE_REQUIRED" if physics_ci else "SOURCE_DECLARED_ONLY",
            (
                "docs/physics/uq_plan.md",
                "tests/physics/test_uq_smoke.py",
                "artifacts/physics_validation/ci_evidence_summary.json",
            ),
        ),
        Metric(
            "S_reproducibility",
            0.08,
            reproducibility_score,
            "manifest, command, seed, reference solver, generated artifacts",
            "reproducibility manifest plus independent reference solver artifact plus CI evidence ledger",
            ">= 85 for final rank",
            "artifact cannot be rerun from commit and command",
            (
                "RUNTIME_PARTIAL_PASS_PR_GATE_REQUIRED"
                if physics_ci
                else "PARTIAL_PASS_CI_LOGS_REQUIRED"
            ),
            (
                "reproducibility/manifest.json",
                "reproducibility/reference_solvers/geosync_kuramoto_numpy.py",
                "artifacts/physics_validation/ci_evidence_summary.json",
            ),
        ),
        Metric(
            "S_interface_contracts",
            0.08,
            interface_score,
            "shape/unit/range/sampling contracts across subsystem boundaries",
            "docs/physics/interface_contracts.md, tests/physics/test_interface_contracts.py, CI evidence ledger",
            ">= 80 for final rank",
            "consumer accepts hidden or untyped conversion",
            (
                "RUNTIME_PARTIAL_PASS_PR_GATE_REQUIRED"
                if physics_ci
                else "PARTIAL_PASS_RUNTIME_REQUIRED"
            ),
            (
                "docs/physics/interface_contracts.md",
                "tests/physics/test_interface_contracts.py",
                "artifacts/physics_validation/ci_evidence_summary.json",
            ),
        ),
        Metric(
            "S_traceability",
            0.06,
            traceability_score,
            "fraction of P0 invariants whose declared tests actually ran green",
            "tools/invariant_execution_evidence.py --run --write (attested to HEAD)",
            ">= 85 for final rank",
            "carrier documents exist but no attested run proves any invariant test executed",
            traceability_status,
            (
                "docs/audit/claim_ledger.md",
                "docs/physics/equation_traceability.md",
                "artifacts/physics_validation/invariant_execution_evidence.json",
            ),
        ),
    ]


def decide_verdict(*, s_total: float, weakest_meets_floor: bool, blocker_count: int) -> str:
    """Release verdict from three independent conditions.

    Kept as a pure function so each condition is falsifiable on its own. The
    floor check is deliberately redundant with ``BLOCK-WEAKEST-AXIS-001``: in
    ``build_score`` a sub-floor axis also raises that blocker, so either guard
    alone would produce today's answer. Redundancy is the point — this function
    still refuses a pass on a sub-floor axis even if blocker emission is ever
    changed or bypassed, and that independence is what the unit tests pin.
    """
    if s_total < TARGET_INTERVAL[0]:
        return "FAIL_BELOW_TARGET_BLOCKED_FOR_VALIDATION"
    if not weakest_meets_floor:
        return "FAIL_BELOW_TARGET_BLOCKED_FOR_VALIDATION"
    if blocker_count:
        return "FAIL_BELOW_TARGET_BLOCKED_FOR_VALIDATION"
    return "PASS_TARGET_INTERVAL"


def build_score() -> dict[str, Any]:
    metrics = build_metrics()
    weights_sum = round(sum(metric.weight for metric in metrics), 6)
    s_total = round(sum(metric.weighted_score for metric in metrics), 2)
    ci = ci_status()
    blockers = []
    if not ci["physics_runtime_green"]:
        blockers.append(
            {
                "id": "BLOCK-CI-001",
                "severity": "HIGH",
                "reason": "new physics tests and artifacts require CI or local pytest proof",
                "required_action": "run the physics validation commands and persist logs",
            }
        )
    if not ci["full_pr_gate_green"]:
        blockers.append(
            {
                "id": "BLOCK-PR-GATE-001",
                "severity": "HIGH",
                "reason": "repository-level PR Gate is not fully green for the recorded physics lane",
                "required_action": "close repo-policy and deterministic fast-test failures before rank promotion",
            }
        )
    invariant_exec = invariant_execution()
    if not invariant_exec["accepted"]:
        blockers.append(
            {
                "id": "BLOCK-INV-EXEC-001",
                "severity": "HIGH",
                "reason": (
                    "no attested invariant-test execution bound to the scored commit; "
                    "declared carriers are not proof that any invariant test ran"
                ),
                "required_action": ("python tools/invariant_execution_evidence.py --run --write"),
            }
        )
    elif invariant_exec["p0_green_coverage"] < 0.90 or invariant_exec["red_p0"]:
        blockers.append(
            {
                "id": "BLOCK-INV-EXEC-002",
                "severity": "HIGH",
                "reason": (
                    "P0 invariant green coverage "
                    f"{invariant_exec['p0_green_coverage']:.3f} < 0.90 "
                    f"({invariant_exec['unbacked_p0']} P0 invariants declare no test, "
                    f"{invariant_exec['red_p0']} have failing tests)"
                ),
                "required_action": (
                    "declare a falsifying test for every P0 invariant and keep it green"
                ),
            }
        )
    blockers.extend(
        [
            {
                "id": "BLOCK-RICCI-001",
                "severity": "HIGH",
                "reason": "Ricci bridge has smoke tests but no full market graph provenance audit",
                "required_action": "validate graph construction, curvature estimator, and matched nulls",
            },
            {
                "id": "BLOCK-BNSYN-MFN-001",
                "severity": "HIGH",
                "reason": "BN-Syn and MFN+ source trees are not present in this GeoSync branch",
                "required_action": "attach immutable source refs before validating those subsystems",
            },
        ]
    )
    # Weakest-axis composition (NASA-STD-7009A credibility-assessment rule: a
    # composite may not exceed its weakest supporting factor). A weighted sum
    # alone lets a 0.0 axis hide behind nine strong ones — S_total 72.72 with
    # S_traceability at 0.0 is exactly that failure mode. The floor is a
    # SEPARATE, independently falsifiable release condition, not a re-weighting.
    weakest = min(metrics, key=lambda metric: metric.score)
    weakest_axis = {
        "id": weakest.id,
        "score": weakest.score,
        "status": weakest.status,
        "floor": AXIS_FLOOR,
        "meets_floor": weakest.score >= AXIS_FLOOR,
    }
    if not weakest_axis["meets_floor"]:
        blockers.append(
            {
                "id": "BLOCK-WEAKEST-AXIS-001",
                "severity": "HIGH",
                "reason": (
                    f"weakest axis {weakest.id} scores {weakest.score} "
                    f"< floor {AXIS_FLOOR}; a weighted total cannot outrank its "
                    "weakest supporting evidence axis"
                ),
                "required_action": f"raise {weakest.id} to at least {AXIS_FLOOR}",
            }
        )
    verdict = decide_verdict(
        s_total=s_total,
        weakest_meets_floor=bool(weakest_axis["meets_floor"]),
        blocker_count=len(blockers),
    )
    return {
        "schema_version": "2026.06.18",
        "status": "BOOTSTRAP_STATIC_SMOKE_AND_CI_EVIDENCE",
        "score_type": "evidence_oracle_with_partial_ci_not_release_proof",
        "commit": git_value("rev-parse", "HEAD"),
        "branch": git_value("branch", "--show-current"),
        "target_interval": TARGET_INTERVAL,
        "S_total": s_total,
        "weights_sum": weights_sum,
        "metrics": [metric.as_dict() for metric in metrics],
        "blockers": blockers,
        "weakest_axis": weakest_axis,
        "verdict": verdict,
    }


def write_outputs(score: dict[str, Any]) -> None:
    out_dir = ROOT / "artifacts" / "physics_validation"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "baseline_score.json").write_text(
        json.dumps(score, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    lines = [
        "# GeoSync Physics Validation Verdict",
        "",
        "Status: GENERATED_BY_tools/physics_score.py",
        f"Score type: `{score['score_type']}`",
        f"S_total: `{score['S_total']}`",
        f"Target interval: `{score['target_interval'][0]}-{score['target_interval'][1]}`",
        f"Verdict: `{score['verdict']}`",
        "",
        "## Blockers",
        "",
    ]
    for blocker in score["blockers"]:
        lines.append(
            f"- `{blocker['id']}` / {blocker['severity']}: "
            f"{blocker['reason']} Required action: {blocker['required_action']}"
        )
    lines.extend(
        [
            "",
            "## Metric table",
            "",
            "| metric | weight | score | weighted | status |",
            "|---|---:|---:|---:|---|",
        ]
    )
    for metric in score["metrics"]:
        lines.append(
            f"| `{metric['id']}` | {metric['weight']} | {metric['score']} | "
            f"{metric['weighted_score']} | {metric['status']} |"
        )
    lines.extend(
        [
            "",
            "## Final decision",
            "",
            "Physical rank claim is forbidden until the target interval is reached "
            "by a computed score and all HIGH blockers are closed.",
        ]
    )
    (ROOT / "VERDICT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compute GeoSync bootstrap physics validation score."
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="write baseline_score.json and VERDICT.md",
    )
    args = parser.parse_args()
    score = build_score()
    if args.write:
        write_outputs(score)
    print(json.dumps(score, indent=2, sort_keys=True))
    return 0 if score["weights_sum"] == 1.0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
