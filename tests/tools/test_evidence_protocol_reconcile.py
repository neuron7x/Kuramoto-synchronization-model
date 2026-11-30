#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Teeth for Delta-3: divergent HEADs are not, by themselves, a conflict.

Every scenario below is built from real git objects in a temporary directory —
a local work tree and a bare "remote" — because the defect being falsified
(BLOCKER-3) only exists in the interaction between two real refs.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from tools.evidence_protocol.config import RepositorySpec
from tools.evidence_protocol.reconcile import (
    Ancestry,
    PathKind,
    classify_path,
    contained,
    reconcile_candidate,
    repository_facts,
)
from tools.evidence_protocol.status import ReconcileVerdict

CANDIDATE = "report.json"


def git(root: Path, *args: str) -> str:
    env = dict(os.environ)
    env.update(
        {
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.invalid",
            "GIT_AUTHOR_DATE": "2026-01-01T00:00:00+00:00",
            "GIT_COMMITTER_DATE": "2026-01-01T00:00:00+00:00",
        }
    )
    completed = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
        env=env,
    )
    return completed.stdout.strip()


@pytest.fixture()
def repo_pair(tmp_path: Path) -> tuple[RepositorySpec, Path]:
    """A local work tree tracking a bare remote, both with one commit."""
    remote = tmp_path / "remote.git"
    local = tmp_path / "local"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(remote)], check=True, capture_output=True)
    subprocess.run(["git", "init", "-b", "main", str(local)], check=True, capture_output=True)
    (local / CANDIDATE).write_text('{"test_count": 257}\n', encoding="utf-8")
    git(local, "add", CANDIDATE)
    git(local, "commit", "-m", "seed")
    git(local, "remote", "add", "origin", str(remote))
    git(local, "push", "-q", "origin", "main")
    spec = RepositorySpec(
        id="fixture",
        local_root=local,
        gitlab_project="ns/fixture",
        remote_name="origin",
        remote_ref="refs/heads/main",
    )
    return spec, remote


def test_identical_state_reconciles(repo_pair: tuple[RepositorySpec, Path]) -> None:
    spec, _ = repo_pair
    facts = repository_facts(spec)
    assert facts.ancestry is Ancestry.EQUAL
    result = reconcile_candidate(spec, CANDIDATE, facts)
    assert result.verdict is ReconcileVerdict.RESOLVED
    assert result.local_blob_sha == result.remote_blob_sha


def test_divergent_heads_with_identical_candidate_are_not_a_conflict(
    repo_pair: tuple[RepositorySpec, Path],
) -> None:
    """BLOCKER-3: an unrelated local commit must not condemn the candidate."""
    spec, _ = repo_pair
    (spec.local_root / "unrelated.txt").write_text("noise\n", encoding="utf-8")
    git(spec.local_root, "add", "unrelated.txt")
    git(spec.local_root, "commit", "-m", "unrelated")

    facts = repository_facts(spec)
    assert facts.local_commit_sha != facts.remote_commit_sha
    assert facts.ancestry is Ancestry.LOCAL_AHEAD

    result = reconcile_candidate(spec, CANDIDATE, facts)
    assert result.verdict is ReconcileVerdict.RESOLVED, (
        "BLOCKER-3 REGRESSION: repository HEAD divergence was reported as a candidate conflict"
    )
    assert result.local_blob_sha == result.remote_blob_sha
    assert "HEAD_LOCAL_AHEAD_CANDIDATE_IDENTICAL" in result.reasons


def test_changed_candidate_content_is_a_conflict(repo_pair: tuple[RepositorySpec, Path]) -> None:
    spec, _ = repo_pair
    (spec.local_root / CANDIDATE).write_text('{"test_count": 258}\n', encoding="utf-8")
    git(spec.local_root, "add", CANDIDATE)
    git(spec.local_root, "commit", "-m", "change candidate")

    result = reconcile_candidate(spec, CANDIDATE, repository_facts(spec))
    assert result.verdict is ReconcileVerdict.CONFLICT
    assert "CANDIDATE_BLOB_DIVERGED" in result.reasons
    assert not any(reason.startswith("HEAD_") for reason in result.reasons), (
        "a conflicting candidate must never be annotated 'CANDIDATE_IDENTICAL'"
    )


def test_divergent_history_is_reported_as_divergent(
    repo_pair: tuple[RepositorySpec, Path],
) -> None:
    """Neither side reachable from the other — and still not a conflict."""
    spec, remote = repo_pair
    clone = spec.local_root.parent / "clone-div"
    subprocess.run(["git", "clone", "-q", str(remote), str(clone)], check=True, capture_output=True)
    (clone / "remote-only.txt").write_text("r\n", encoding="utf-8")
    git(clone, "add", "remote-only.txt")
    git(clone, "commit", "-m", "remote side")
    git(clone, "push", "-q", "origin", "main")

    (spec.local_root / "local-only.txt").write_text("l\n", encoding="utf-8")
    git(spec.local_root, "add", "local-only.txt")
    git(spec.local_root, "commit", "-m", "local side")

    facts = repository_facts(spec)
    assert facts.ancestry is Ancestry.DIVERGENT
    result = reconcile_candidate(spec, CANDIDATE, facts)
    assert result.verdict is ReconcileVerdict.RESOLVED
    assert "HEAD_DIVERGENT_CANDIDATE_IDENTICAL" in result.reasons


def test_offline_mode_reads_the_remote_tracking_ref_not_a_stale_fetch_head(
    repo_pair: tuple[RepositorySpec, Path],
) -> None:
    """--no-fetch must resolve this ref, not whatever was fetched last."""
    spec, _ = repo_pair
    git(spec.local_root, "fetch", "-q", "origin", "refs/heads/main")
    facts = repository_facts(spec, fetch=False)
    assert facts.fetch_error is None
    assert facts.remote_commit_sha == facts.local_commit_sha
    assert facts.ancestry is Ancestry.EQUAL


def test_local_behind_remote_is_still_resolved(repo_pair: tuple[RepositorySpec, Path]) -> None:
    """A fast-forwardable local checkout is not a conflict either."""
    spec, remote = repo_pair
    clone = spec.local_root.parent / "clone"
    subprocess.run(["git", "clone", "-q", str(remote), str(clone)], check=True, capture_output=True)
    (clone / "other.txt").write_text("x\n", encoding="utf-8")
    git(clone, "add", "other.txt")
    git(clone, "commit", "-m", "remote-side commit")
    git(clone, "push", "-q", "origin", "main")

    facts = repository_facts(spec)
    assert facts.ancestry is Ancestry.LOCAL_BEHIND
    result = reconcile_candidate(spec, CANDIDATE, facts)
    assert result.verdict is ReconcileVerdict.RESOLVED


def test_dirty_working_tree_is_not_resolved(repo_pair: tuple[RepositorySpec, Path]) -> None:
    """D9: bytes on disk that are not HEAD:path cannot be evidence for HEAD."""
    spec, _ = repo_pair
    (spec.local_root / CANDIDATE).write_text('{"test_count": 999}\n', encoding="utf-8")
    result = reconcile_candidate(spec, CANDIDATE, repository_facts(spec))
    assert result.dirty is True
    assert result.verdict is ReconcileVerdict.UNRESOLVABLE
    assert "WORKING_TREE_DIRTY" in result.reasons


def test_untracked_candidate_is_unresolvable(repo_pair: tuple[RepositorySpec, Path]) -> None:
    spec, _ = repo_pair
    (spec.local_root / "generated.json").write_text("{}\n", encoding="utf-8")
    result = reconcile_candidate(spec, "generated.json", repository_facts(spec))
    assert result.verdict is ReconcileVerdict.UNRESOLVABLE
    assert "NO_LOCAL_BLOB" in result.reasons


def test_symlink_candidate_is_named_not_hashed(repo_pair: tuple[RepositorySpec, Path]) -> None:
    """D10: a symlink is not the artifact it points at."""
    spec, _ = repo_pair
    link = spec.local_root / "link.json"
    link.symlink_to(CANDIDATE)
    assert classify_path(spec.local_root, "link.json") is PathKind.SYMLINK
    result = reconcile_candidate(spec, "link.json", repository_facts(spec))
    assert "CANDIDATE_IS_SYMLINK" in result.reasons
    assert result.worktree_sha256 is None


def test_lfs_pointer_is_detected(repo_pair: tuple[RepositorySpec, Path]) -> None:
    spec, _ = repo_pair
    pointer = spec.local_root / "big.bin"
    pointer.write_bytes(
        b"version https://git-lfs.github.com/spec/v1\noid sha256:" + b"0" * 64 + b"\nsize 1\n"
    )
    assert classify_path(spec.local_root, "big.bin") is PathKind.LFS_POINTER


def test_path_escape_is_rejected(repo_pair: tuple[RepositorySpec, Path]) -> None:
    """Containment predicate: a symlink out of the tree ends the candidate."""
    spec, _ = repo_pair
    outside = spec.local_root.parent / "outside.json"
    outside.write_text("{}\n", encoding="utf-8")
    (spec.local_root / "escape.json").symlink_to(outside)
    assert contained(spec.local_root, "escape.json") is False
    result = reconcile_candidate(spec, "escape.json", repository_facts(spec))
    assert result.path_escape is True
    assert result.verdict is ReconcileVerdict.UNRESOLVABLE
    assert result.reasons == ("REJECTED_PATH_ESCAPE",)


def test_traversal_path_is_rejected(repo_pair: tuple[RepositorySpec, Path]) -> None:
    spec, _ = repo_pair
    assert contained(spec.local_root, "../outside.json") is False


def test_unreachable_remote_is_unresolvable_not_resolved(tmp_path: Path) -> None:
    """A repository whose remote cannot be reached has unknown provenance."""
    local = tmp_path / "solo"
    subprocess.run(["git", "init", "-b", "main", str(local)], check=True, capture_output=True)
    (local / CANDIDATE).write_text("{}\n", encoding="utf-8")
    git(local, "add", CANDIDATE)
    git(local, "commit", "-m", "seed")
    git(local, "remote", "add", "origin", str(tmp_path / "does-not-exist.git"))
    spec = RepositorySpec(
        id="solo",
        local_root=local,
        gitlab_project="ns/solo",
        remote_name="origin",
        remote_ref="refs/heads/main",
    )
    facts = repository_facts(spec)
    assert facts.fetch_error is not None
    result = reconcile_candidate(spec, CANDIDATE, facts)
    assert result.verdict is ReconcileVerdict.UNRESOLVABLE
    assert "REMOTE_UNREACHABLE" in result.reasons
