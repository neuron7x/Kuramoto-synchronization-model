#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Delta-3: reconcile the *candidate*, not the repository.

v1 compared local HEAD to GitLab HEAD and called any difference a CONFLICT.
Local HEAD legitimately differs from the remote when someone commits an
unrelated file, checks out another branch, sits detached, or fast-forwards
behind the remote — and in every one of those cases the candidate file itself
may be byte-identical on both sides (BLOCKER-3). Commit-level comparison
therefore manufactures conflicts that do not exist and, worse, teaches the
operator to ignore them.

What is recorded per candidate path::

    local_commit_sha    remote_commit_sha    ancestry
    local_blob_sha      remote_blob_sha      worktree_sha256    dirty

CONFLICT is assigned only when the candidate's *content* differs across the
two sides, or when provenance cannot be resolved at all.

Also closed here:
  D9   a dirty working tree means the bytes on disk are not ``HEAD:path``;
       that is recorded, and an unclean candidate never reconciles as RESOLVED.
  D10  Git LFS pointers, symlinks and submodule gitlinks are detected and
       named instead of being hashed as if they were the artifact.
  D14  the remote ref is explicit, so "the remote" is never guessed.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from tools.evidence_protocol.config import RepositorySpec
from tools.evidence_protocol.status import ReconcileVerdict

_LFS_POINTER_PREFIX = b"version https://git-lfs.github.com/spec/"
_GIT_TIMEOUT_SECONDS = 120


class Ancestry(Enum):
    EQUAL = "EQUAL"
    LOCAL_BEHIND = "LOCAL_BEHIND"
    LOCAL_AHEAD = "LOCAL_AHEAD"
    DIVERGENT = "DIVERGENT"
    UNKNOWN = "UNKNOWN"


class PathKind(Enum):
    REGULAR = "REGULAR"
    SYMLINK = "SYMLINK"
    LFS_POINTER = "LFS_POINTER"
    SUBMODULE = "SUBMODULE"
    MISSING = "MISSING"


@dataclass(frozen=True)
class GitFacts:
    """Repository-level facts. Never a verdict on their own."""

    local_commit_sha: str | None
    remote_commit_sha: str | None
    ancestry: Ancestry
    fetch_error: str | None = None


@dataclass(frozen=True)
class CandidateReconciliation:
    """Path-level reconciliation — this is what may say CONFLICT."""

    repo_id: str
    path: str
    git: GitFacts
    local_blob_sha: str | None
    remote_blob_sha: str | None
    worktree_sha256: str | None
    dirty: bool
    path_kind: PathKind
    path_escape: bool
    verdict: ReconcileVerdict
    reasons: tuple[str, ...]


class GitError(RuntimeError):
    pass


def _git(root: Path, *args: str, check: bool = True) -> str:
    """Run git with hooks disabled and interactive prompts refused.

    The ambient environment is inherited on purpose: fetching a private GitLab
    ref needs the operator's credential helper. Prompting is disabled so a
    missing credential fails fast instead of hanging the pipeline.
    """
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    completed = subprocess.run(
        ["git", "-C", str(root), "-c", "core.hooksPath=/dev/null", *args],
        capture_output=True,
        text=True,
        timeout=_GIT_TIMEOUT_SECONDS,
        check=False,
        env=env,
    )
    if check and completed.returncode != 0:
        raise GitError(
            f"git {' '.join(args)} -> rc={completed.returncode}: {completed.stderr.strip()}"
        )
    return completed.stdout.strip()


def _try_git(root: Path, *args: str) -> str | None:
    try:
        return _git(root, *args)
    except (GitError, subprocess.TimeoutExpired, OSError):
        return None


def contained(root: Path, path: str) -> bool:
    """Delta-5 containment predicate, reused here: no escaping the repo root."""
    root_real = root.resolve()
    try:
        target_real = (root_real / path).resolve()
    except (OSError, RuntimeError):
        return False
    return target_real == root_real or str(target_real).startswith(str(root_real) + "/")


def _sha256_file(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 16), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def classify_path(root: Path, path: str) -> PathKind:
    """D10: name what the bytes on disk actually are before hashing them."""
    target = root / path
    if target.is_symlink():
        return PathKind.SYMLINK
    if not target.exists():
        return PathKind.MISSING
    if target.is_dir():
        return PathKind.SUBMODULE if (target / ".git").exists() else PathKind.MISSING
    try:
        with target.open("rb") as handle:
            head = handle.read(len(_LFS_POINTER_PREFIX))
    except OSError:
        return PathKind.MISSING
    if head == _LFS_POINTER_PREFIX:
        return PathKind.LFS_POINTER
    return PathKind.REGULAR


def repository_facts(spec: RepositorySpec, *, fetch: bool = True) -> GitFacts:
    """Resolve both HEADs and their ancestry. Divergence is data, not a verdict."""
    root = spec.local_root
    local_head = _try_git(root, "rev-parse", "HEAD")
    fetch_error: str | None = None
    if fetch:
        # One retry: a transient failure (a concurrent git lock, a dropped
        # connection) otherwise downgrades every candidate in the repository to
        # UNRESOLVABLE. Measured once on 2026-07-29 while a worktree-heavy job
        # held the index. Fail-closed is still the outcome when both attempts
        # fail — the retry buys accuracy, not leniency.
        for attempt in (1, 2):
            try:
                _git(root, "fetch", "--quiet", spec.remote_name, spec.remote_ref)
                fetch_error = None
                break
            except (GitError, subprocess.TimeoutExpired, OSError) as exc:
                fetch_error = f"attempt {attempt}: {exc}"
    if fetch:
        # A successful fetch makes FETCH_HEAD authoritative for this exact ref.
        remote_head = _try_git(root, "rev-parse", "FETCH_HEAD") if fetch_error is None else None
    else:
        # Offline mode reads the remote-tracking ref. Reusing FETCH_HEAD here
        # would silently resolve some *previous* run's fetch as if it were this
        # ref's remote state.
        remote_head = _try_git(
            root, "rev-parse", f"{spec.remote_name}/{spec.remote_ref.split('/')[-1]}"
        )

    ancestry = Ancestry.UNKNOWN
    if local_head and remote_head:
        if local_head == remote_head:
            ancestry = Ancestry.EQUAL
        else:
            local_is_ancestor = _run_ok(
                root, "merge-base", "--is-ancestor", local_head, remote_head
            )
            remote_is_ancestor = _run_ok(
                root, "merge-base", "--is-ancestor", remote_head, local_head
            )
            if local_is_ancestor and not remote_is_ancestor:
                ancestry = Ancestry.LOCAL_BEHIND
            elif remote_is_ancestor and not local_is_ancestor:
                ancestry = Ancestry.LOCAL_AHEAD
            else:
                # Two distinct commits, neither reachable from the other.
                ancestry = Ancestry.DIVERGENT
    return GitFacts(
        local_commit_sha=local_head,
        remote_commit_sha=remote_head,
        ancestry=ancestry,
        fetch_error=fetch_error,
    )


def _run_ok(root: Path, *args: str) -> bool:
    completed = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        timeout=_GIT_TIMEOUT_SECONDS,
        check=False,
    )
    return completed.returncode == 0


def reconcile_candidate(
    spec: RepositorySpec, path: str, facts: GitFacts
) -> CandidateReconciliation:
    """Blob-level reconciliation for one candidate path."""
    root = spec.local_root
    reasons: list[str] = []

    if not contained(root, path):
        return CandidateReconciliation(
            repo_id=spec.id,
            path=path,
            git=facts,
            local_blob_sha=None,
            remote_blob_sha=None,
            worktree_sha256=None,
            dirty=False,
            path_kind=PathKind.MISSING,
            path_escape=True,
            verdict=ReconcileVerdict.UNRESOLVABLE,
            reasons=("REJECTED_PATH_ESCAPE",),
        )

    path_kind = classify_path(root, path)
    local_blob = _try_git(root, "rev-parse", f"HEAD:{path}")
    remote_ref_target = "FETCH_HEAD" if facts.fetch_error is None else None
    remote_blob = (
        _try_git(root, "rev-parse", f"{remote_ref_target}:{path}") if remote_ref_target else None
    )
    worktree_sha = _sha256_file(root / path) if path_kind is PathKind.REGULAR else None

    status_line = _try_git(root, "status", "--porcelain", "--", path)
    dirty = bool(status_line)

    if path_kind is PathKind.MISSING:
        reasons.append("CANDIDATE_ABSENT_ON_DISK")
    if path_kind is PathKind.SYMLINK:
        reasons.append("CANDIDATE_IS_SYMLINK")
    if path_kind is PathKind.LFS_POINTER:
        reasons.append("CANDIDATE_IS_LFS_POINTER")
    if path_kind is PathKind.SUBMODULE:
        reasons.append("CANDIDATE_IS_SUBMODULE")
    if dirty:
        reasons.append("WORKING_TREE_DIRTY")
    if facts.fetch_error:
        reasons.append("REMOTE_UNREACHABLE")

    verdict = ReconcileVerdict.RESOLVED
    if local_blob is None:
        reasons.append("NO_LOCAL_BLOB")
        verdict = ReconcileVerdict.UNRESOLVABLE
    elif remote_blob is None:
        reasons.append("NO_REMOTE_BLOB")
        verdict = ReconcileVerdict.UNRESOLVABLE
    elif local_blob != remote_blob:
        reasons.append("CANDIDATE_BLOB_DIVERGED")
        verdict = ReconcileVerdict.CONFLICT

    if verdict is ReconcileVerdict.RESOLVED and (
        dirty or path_kind is not PathKind.REGULAR or facts.fetch_error
    ):
        # The bytes on disk are not provably HEAD:path (D9/D10).
        verdict = ReconcileVerdict.UNRESOLVABLE

    if verdict is ReconcileVerdict.RESOLVED and facts.ancestry is not Ancestry.EQUAL:
        # BLOCKER-3 made explicit: divergent HEADs with identical candidate
        # content stay RESOLVED, and the divergence is reported as context.
        reasons.append(f"HEAD_{facts.ancestry.value}_CANDIDATE_IDENTICAL")

    return CandidateReconciliation(
        repo_id=spec.id,
        path=path,
        git=facts,
        local_blob_sha=local_blob,
        remote_blob_sha=remote_blob,
        worktree_sha256=worktree_sha,
        dirty=dirty,
        path_kind=path_kind,
        path_escape=False,
        verdict=verdict,
        reasons=tuple(reasons),
    )
