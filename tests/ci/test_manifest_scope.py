# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab); MIT
"""REL-002 — prove the two manifest gates have distinct, non-substitutable scopes.

G-ROOT-MANIFEST (check_root_manifest.py) cold-verifies the root MANIFEST.sha256
over every tracked file. G-ARTIFACT-MANIFESTS (check_manifest_hashes.py) only
covers files literally named ``manifest.json``. A PASS of the artifact gate must
not be readable as root-manifest integrity — that was the historical semantic gap
(root manifest drifted 138 commits with no gate red).
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ROOT_GATE = Path("scripts/ci/check_root_manifest.py")
GENERATOR = Path("scripts/ci/generate_manifest.py")


def _load(mod_path: str):
    spec = importlib.util.spec_from_file_location("m", ROOT / mod_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def test_gates_have_distinct_ids() -> None:
    root_gate = _load("scripts/ci/check_root_manifest.py")
    artifact_gate = _load("scripts/ci/check_manifest_hashes.py")
    assert root_gate.GATE_ID == "G-ROOT-MANIFEST"
    assert artifact_gate.GATE_ID == "G-ARTIFACT-MANIFESTS"
    assert root_gate.GATE_ID != artifact_gate.GATE_ID


def test_artifact_gate_scope_structurally_excludes_root_manifest() -> None:
    # the artifact gate discovers only manifest.json files; it can never open the
    # root MANIFEST.sha256, so its PASS is not evidence of root integrity
    art = _load("scripts/ci/check_manifest_hashes.py")
    discovered = art._discover_manifest_paths()
    assert discovered, "expected at least one manifest.json in the tree"
    assert all(p.name == "manifest.json" for p in discovered)
    assert all(p.name != "MANIFEST.sha256" for p in discovered)


def _isolated_git_env() -> dict[str, str]:
    """Keep inherited hook variables from directing Git back to the caller."""
    return {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}


@pytest.fixture(scope="module")
def committed_snapshot(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """Check committed source and manifest bytes together in a detached checkout."""
    snapshot = tmp_path_factory.mktemp("root-manifest") / "snapshot"
    env = _isolated_git_env()
    subprocess.run(
        ["git", "worktree", "add", "--quiet", "--detach", str(snapshot), "HEAD"],
        check=True,
        cwd=ROOT,
        env=env,
    )
    try:
        yield snapshot
    finally:
        subprocess.run(
            ["git", "worktree", "remove", "--force", str(snapshot)],
            check=True,
            cwd=ROOT,
            env=env,
        )


def _run_root_gate(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(root / ROOT_GATE)],
        cwd=root,
        env=_isolated_git_env(),
        capture_output=True,
        text=True,
    )


def test_root_gate_passes_on_clean_tree(committed_snapshot: Path) -> None:
    r = _run_root_gate(committed_snapshot)
    assert r.returncode == 0, f"root gate should pass on clean tree:\n{r.stdout}\n{r.stderr}"
    assert "G-ROOT-MANIFEST" in r.stdout


def test_root_gate_detects_single_byte_drift(committed_snapshot: Path) -> None:
    target = committed_snapshot / "docs" / "RELEASE_GATES.md"
    original = target.read_bytes()
    try:
        target.write_bytes(bytes([original[0] ^ 1]) + original[1:])
        r = _run_root_gate(committed_snapshot)
        assert r.returncode == 1, r.stdout + r.stderr
        assert "1 mismatch, 0 uncovered" in r.stdout
        assert "./docs/RELEASE_GATES.md" in r.stdout
    finally:
        target.write_bytes(original)

    restored = _run_root_gate(committed_snapshot)
    assert restored.returncode == 0, restored.stdout + restored.stderr


def test_pre_push_rejects_live_drift_before_running_tests(tmp_path: Path) -> None:
    """The wrapper checks dirty source with the real gate before test setup."""
    env = _isolated_git_env()
    env["LOCAL_GATE_ROOT"] = str(tmp_path)
    env["PATH"] = os.pathsep.join((str(Path(sys.executable).parent), env.get("PATH", os.defpath)))
    for directory in ("scripts/ci", "tests/ci", "docs"):
        (tmp_path / directory).mkdir(parents=True)
    for path in (ROOT_GATE, GENERATOR):
        shutil.copyfile(ROOT / path, tmp_path / path)
    baseline = tmp_path / "scripts/ci/check_local_gate_baseline.py"
    baseline.write_text('print("test session reached")\n', encoding="utf-8")
    (tmp_path / "docs/LOCAL_GATE_BASELINE.json").write_text("{}\n", encoding="utf-8")
    tracked = tmp_path / "tracked.txt"
    tracked.write_bytes(b"clean\n")
    for argv in (
        ["git", "init", "-q", "--template="],
        ["git", "add", "."],
        [sys.executable, str(tmp_path / GENERATOR)],
    ):
        subprocess.run(argv, cwd=tmp_path, env=env, check=True, capture_output=True, text=True)

    tracked.write_bytes(b"Clean\n")
    result = subprocess.run(
        ["bash", str(ROOT / "scripts/ci/local_gate.sh")],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert "1 mismatch, 0 uncovered" in result.stdout
    assert "./tracked.txt" in result.stdout
    assert "test session reached" not in result.stdout
