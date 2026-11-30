#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Invariant execution evidence: registry claim -> declared test -> EXECUTED -> GREEN.

Why this exists
---------------
`tools/physics_evidence_matrix.py` proves an invariant *declares* a test file and
that the path exists. Existence is not evidence: an empty file with the right
name scores identically to a suite that actually falsifies the physics. This
module closes that gap by scoring only what a test runner *actually executed*,
which is the ACM "Results Reproduced" bar rather than "Artifact Available".

Evidence chain, four links, each independently falsifiable::

    declared   invariant has a `tests:` carrier in the registry
    present    every declared path exists on disk
    executed   every declared path appears in a JUnit report bound to HEAD
    green      those files ran >= 1 non-skipped test with 0 failures/errors

Fail-closed rules (a missing link never scores):
  * no attestation, or attestation whose `commit` != HEAD -> zero executed/green
  * attestation whose recorded `junit_sha256` != the JUnit file digest -> zero
    (the report was swapped after the run was attested)
  * a file whose tests are all `skipped` is NOT green; a skip is the absence of
    evidence, not evidence of absence

Determinism: no wall clock. `generated_at` comes from ``SOURCE_DATE_EPOCH`` when
set (Reproducible Builds convention), else from the HEAD commit timestamp, so
re-running on the same commit yields a byte-identical artifact.

Usage::

    python tools/invariant_execution_evidence.py --run      # execute + attest
    python tools/invariant_execution_evidence.py            # score existing
    python tools/invariant_execution_evidence.py --write    # persist artifact

Exit codes: 0 scored, 1 registry empty/unreadable, 2 evidence rejected
(fail-closed), 4 invocation error.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
_VALIDATOR_PATH = ROOT / ".claude" / "physics" / "validate_tests.py"


def _load_validator() -> ModuleType:
    """Load the physics validator by path, without mutating ``sys.path``.

    ``sys.path.insert`` is process-global: it silently changes resolution for
    every later import in the interpreter, which is why the import-architecture
    ratchet (G-IMPORT-ARCH) fails closed on new path mutations. A file-location
    spec binds exactly one module and leaves the search path untouched.
    """
    cached = sys.modules.get("validate_tests")
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location("validate_tests", _VALIDATOR_PATH)
    loader = getattr(spec, "loader", None)
    if loader is None:  # pragma: no cover - unreachable for a real file
        raise ImportError(f"cannot load the physics validator from {_VALIDATOR_PATH}")
    module = importlib.util.module_from_spec(spec)
    # Registered BEFORE exec: decorators such as @dataclass resolve their own
    # module through sys.modules[cls.__module__], so a module executed while
    # unregistered raises AttributeError. A normal import registers too — what
    # stays untouched here is the search path.
    sys.modules["validate_tests"] = module
    try:
        loader.exec_module(module)
    except BaseException:
        del sys.modules["validate_tests"]
        raise
    return module


EVIDENCE_DIR = ROOT / "artifacts" / "physics_validation"
JUNIT_PATH = EVIDENCE_DIR / "invariant_junit.xml"
ATTESTATION_PATH = EVIDENCE_DIR / "invariant_execution_attestation.json"
OUTPUT_PATH = EVIDENCE_DIR / "invariant_execution_evidence.json"

SCHEMA_VERSION = "2026.07.25"
_TEST_PATH_RE = re.compile(r"[A-Za-z0-9_./-]+\.py")


@dataclass(frozen=True)
class InvariantEvidence:
    """Per-invariant evidence chain. Every boolean is measured, never asserted."""

    id: str
    priority: str
    declared_tests: tuple[str, ...]
    missing_paths: tuple[str, ...]
    executed_files: tuple[str, ...]
    unexecuted_files: tuple[str, ...]
    tests_run: int
    tests_failed: int
    tests_skipped: int

    @property
    def declared(self) -> bool:
        return bool(self.declared_tests)

    @property
    def present(self) -> bool:
        return self.declared and not self.missing_paths

    @property
    def executed(self) -> bool:
        return self.present and not self.unexecuted_files and self.tests_run > 0

    @property
    def green(self) -> bool:
        # A skip is not evidence: require at least one test that actually ran.
        ran_not_skipped = self.tests_run - self.tests_skipped
        return self.executed and self.tests_failed == 0 and ran_not_skipped > 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "priority": self.priority,
            "declared_tests": list(self.declared_tests),
            "missing_paths": list(self.missing_paths),
            "executed_files": list(self.executed_files),
            "unexecuted_files": list(self.unexecuted_files),
            "tests_run": self.tests_run,
            "tests_failed": self.tests_failed,
            "tests_skipped": self.tests_skipped,
            "declared": self.declared,
            "present": self.present,
            "executed": self.executed,
            "green": self.green,
        }


@dataclass
class JUnitReport:
    """Per-test-file aggregation of a JUnit XML report."""

    files: dict[str, dict[str, int]] = field(default_factory=dict)

    @property
    def empty(self) -> bool:
        return not self.files


def head_sha() -> str:
    """Commit under evidence: ``$GITHUB_SHA``/``$CI_COMMIT_SHA`` then git HEAD."""
    for env_key in ("GITHUB_SHA", "CI_COMMIT_SHA"):
        value = os.environ.get(env_key, "").strip()
        if value:
            return value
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


def deterministic_timestamp() -> str:
    """Reproducible timestamp: SOURCE_DATE_EPOCH, else the HEAD commit date."""
    epoch = os.environ.get("SOURCE_DATE_EPOCH", "").strip()
    if epoch.isdigit():
        return epoch
    try:
        out = subprocess.run(
            ["git", "log", "-1", "--format=%ct"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        return out.stdout.strip()
    except Exception:
        return ""


def sha256_file(path: Path) -> str:
    if not path.exists() or not path.is_file():
        return ""
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def declared_test_paths(raw: str | None) -> tuple[str, ...]:
    """Extract .py paths from a registry ``tests:`` value (scalar or inline list)."""
    if not raw:
        return ()
    return tuple(dict.fromkeys(_TEST_PATH_RE.findall(str(raw))))


def load_registry() -> dict[str, dict[str, str]]:
    """Load the canonical invariant registry via the physics validator loader."""
    registry: dict[str, dict[str, str]] = _load_validator().load_invariants()
    return registry


def parse_junit(path: Path) -> JUnitReport:
    """Aggregate a JUnit XML report per source test file.

    pytest records ``file`` on each ``<testcase>``; when absent the dotted
    ``classname`` is converted back to a path. Unparseable reports yield an
    empty report, which is fail-closed by construction.
    """
    report = JUnitReport()
    if not path.exists() or not path.is_file():
        return report
    try:
        tree = ET.parse(path)
    except ET.ParseError:
        return report
    for case in tree.iter("testcase"):
        source = case.get("file")
        if not source:
            classname = case.get("classname", "")
            if not classname:
                continue
            parts = classname.split(".")
            for cut in range(len(parts), 0, -1):
                candidate = "/".join(parts[:cut]) + ".py"
                if (ROOT / candidate).exists():
                    source = candidate
                    break
            if not source:
                continue
        bucket = report.files.setdefault(source, {"run": 0, "failed": 0, "skipped": 0, "errors": 0})
        bucket["run"] += 1
        if case.find("failure") is not None:
            bucket["failed"] += 1
        if case.find("error") is not None:
            bucket["errors"] += 1
            bucket["failed"] += 1
        if case.find("skipped") is not None:
            bucket["skipped"] += 1
    return report


def attestation_status(
    attestation_path: Path = ATTESTATION_PATH,
    junit_path: Path = JUNIT_PATH,
) -> dict[str, Any]:
    """Validate the run attestation. Any doubt resolves to ``accepted: False``."""
    status: dict[str, Any] = {
        "accepted": False,
        "reason": "",
        "commit": "",
        "expected_commit": head_sha(),
        "junit_sha256": "",
        "recorded_junit_sha256": "",
        "command": "",
    }
    if not attestation_path.exists():
        status["reason"] = "NO_ATTESTATION"
        return status
    try:
        payload = json.loads(attestation_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        status["reason"] = "ATTESTATION_UNPARSEABLE"
        return status
    if not isinstance(payload, dict):
        status["reason"] = "ATTESTATION_NOT_AN_OBJECT"
        return status

    status["commit"] = str(payload.get("commit", ""))
    status["command"] = str(payload.get("command", ""))
    status["recorded_junit_sha256"] = str(payload.get("junit_sha256", ""))
    status["junit_sha256"] = sha256_file(junit_path)

    if not status["expected_commit"]:
        status["reason"] = "HEAD_UNRESOLVABLE"
        return status
    if status["commit"] != status["expected_commit"]:
        status["reason"] = "COMMIT_MISMATCH"
        return status
    if not status["junit_sha256"]:
        status["reason"] = "JUNIT_MISSING"
        return status
    if status["recorded_junit_sha256"] != status["junit_sha256"]:
        status["reason"] = "JUNIT_DIGEST_MISMATCH"
        return status
    status["accepted"] = True
    status["reason"] = "ACCEPTED"
    return status


def build_evidence(
    registry: dict[str, dict[str, str]],
    report: JUnitReport,
    evidence_accepted: bool,
) -> list[InvariantEvidence]:
    """Join registry claims to executed test results. Unaccepted evidence -> zero."""
    rows: list[InvariantEvidence] = []
    for invariant_id, block in registry.items():
        declared = declared_test_paths(block.get("tests"))
        missing = tuple(path for path in declared if not (ROOT / path).exists())
        executed: list[str] = []
        unexecuted: list[str] = []
        run = failed = skipped = 0
        if evidence_accepted:
            for path in declared:
                bucket = report.files.get(path)
                if bucket is None:
                    unexecuted.append(path)
                    continue
                executed.append(path)
                run += bucket["run"]
                failed += bucket["failed"]
                skipped += bucket["skipped"]
        else:
            unexecuted = list(declared)
        rows.append(
            InvariantEvidence(
                id=invariant_id,
                priority=str(block.get("priority", "UNSPECIFIED")),
                declared_tests=declared,
                missing_paths=missing,
                executed_files=tuple(executed),
                unexecuted_files=tuple(unexecuted),
                tests_run=run,
                tests_failed=failed,
                tests_skipped=skipped,
            )
        )
    return rows


def summarize(rows: list[InvariantEvidence]) -> dict[str, Any]:
    """Coverage ratios per priority tier plus the P0 headline numbers."""

    def ratio(numerator: int, denominator: int) -> float:
        return round(numerator / denominator, 4) if denominator else 0.0

    tiers: dict[str, Any] = {}
    for tier in sorted({row.priority for row in rows}):
        subset = [row for row in rows if row.priority == tier]
        total = len(subset)
        tiers[tier] = {
            "total": total,
            "declared": sum(1 for row in subset if row.declared),
            "present": sum(1 for row in subset if row.present),
            "executed": sum(1 for row in subset if row.executed),
            "green": sum(1 for row in subset if row.green),
            "declaration_coverage": ratio(sum(1 for row in subset if row.declared), total),
            "execution_coverage": ratio(sum(1 for row in subset if row.executed), total),
            "green_coverage": ratio(sum(1 for row in subset if row.green), total),
        }
    total_all = len(rows)
    return {
        "invariants_total": total_all,
        "by_priority": tiers,
        "p0_green_coverage": tiers.get("P0", {}).get("green_coverage", 0.0),
        "p0_declaration_coverage": tiers.get("P0", {}).get("declaration_coverage", 0.0),
        "green_total": sum(1 for row in rows if row.green),
        "unbacked_p0": sorted(row.id for row in rows if row.priority == "P0" and not row.declared),
        "red_p0": sorted(
            row.id for row in rows if row.priority == "P0" and row.declared and row.tests_failed > 0
        ),
    }


def build_report() -> dict[str, Any]:
    registry = load_registry()
    attestation = attestation_status()
    report = parse_junit(JUNIT_PATH) if attestation["accepted"] else JUnitReport()
    rows = build_evidence(registry, report, attestation["accepted"])
    summary = summarize(rows)
    return {
        "schema_version": SCHEMA_VERSION,
        "commit": head_sha(),
        "generated_at": deterministic_timestamp(),
        "attestation": attestation,
        "junit_files_seen": len(report.files),
        "summary": summary,
        "invariants": [row.as_dict() for row in rows],
    }


def run_declared_tests(python: str) -> int:
    """Execute every declared test path once, then attest the JUnit report."""
    registry = load_registry()
    targets = sorted(
        {
            path
            for block in registry.values()
            for path in declared_test_paths(block.get("tests"))
            if (ROOT / path).exists()
        }
    )
    if not targets:
        print("no declared test paths exist; nothing to execute", file=sys.stderr)
        return 2
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    command = [
        python,
        "-m",
        "pytest",
        *targets,
        "-q",
        "-p",
        "no:randomly",
        f"--junit-xml={JUNIT_PATH}",
    ]
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    completed = subprocess.run(command, cwd=ROOT, env=env)
    attestation = {
        "schema_version": SCHEMA_VERSION,
        "commit": head_sha(),
        "generated_at": deterministic_timestamp(),
        "command": " ".join(command),
        "junit_sha256": sha256_file(JUNIT_PATH),
        "pytest_returncode": completed.returncode,
        "declared_test_paths": targets,
    }
    ATTESTATION_PATH.write_text(
        json.dumps(attestation, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return completed.returncode


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Score invariants by executed test evidence, fail-closed."
    )
    parser.add_argument(
        "--run",
        action="store_true",
        help="execute all declared invariant tests and write a run attestation",
    )
    parser.add_argument("--write", action="store_true", help="persist the evidence artifact")
    parser.add_argument(
        "--python",
        default=sys.executable,
        help="interpreter used for --run (default: current)",
    )
    parser.add_argument(
        "--require-accepted",
        action="store_true",
        help="exit 2 when the attestation is not accepted (CI gate mode)",
    )
    args = parser.parse_args()

    if args.run:
        run_declared_tests(args.python)

    report = build_report()
    if not report["invariants"]:
        print("invariant registry is empty or unreadable", file=sys.stderr)
        return 1
    if args.write:
        EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
        OUTPUT_PATH.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    print(json.dumps(report["summary"], indent=2, sort_keys=True))
    if args.require_accepted and not report["attestation"]["accepted"]:
        print(
            f"evidence rejected: {report['attestation']['reason']}",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
