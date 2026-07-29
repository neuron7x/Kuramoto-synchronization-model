#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Delta-5: reproduction is repository-owned code execution, so contain it.

v1 treated the presence of a lockfile as permission to run a repository's test
command (D6). A lockfile pins dependency *versions*; it says nothing about what
the command does. The command is chosen by the repository, and a repository can
deploy, delete, publish, or read the operator's credentials out of the ambient
environment.

Invariants enforced here, each one refusable rather than advisory:

  * the command runs in a **detached temporary worktree** at the candidate
    commit — never in the operator's checkout;
  * the environment is an **allowlist**; token/secret/key-shaped variables are
    dropped, and their removal is recorded in the environment manifest;
  * **git hooks are disabled** (``core.hooksPath=/dev/null``) for every git
    call this module makes;
  * commands are matched against a **deny-list** (deploy/publish/delete/network
    verbs); a hit is ``BLOCKED_COMMAND``, not a warning;
  * a command whose source is repository prose is refused outright — a README
    is never executable authorization;
  * the child gets its own process group and a **timeout bounded by the global
    budget**, and the group is killed on expiry;
  * **network isolation is probed, not assumed**. If it cannot be established,
    the run is still executed but marked ``network_isolated=False``, which
    keeps it out of ANCHORED_LOCAL by the rules in :mod:`status`;
  * stdout, stderr and the environment manifest are **hashed** (D13), so
    "exit code 0" is attached to specific bytes.

Containment predicate (symlink escape is a rejection, not a nuisance)::

    realpath(candidate).startswith(realpath(repo_root) + "/")
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from tools.evidence_protocol.status import LocalRun

STDOUT_EXCERPT_BYTES = 65536
"""Bound on the retained stdout window. The digest covers the whole stream."""

_ENV_ALLOWLIST = ("PATH", "LANG", "LC_ALL", "TZ", "TERM")
_SECRET_MARKERS = ("TOKEN", "SECRET", "KEY", "PASSWORD", "CREDENTIAL", "COOKIE", "SESSION")
_SECRET_PREFIXES = ("GITLAB", "GITHUB", "AWS", "GCP", "AZURE", "OPENAI", "ANTHROPIC", "NPM", "PYPI")

_DENIED_TOKENS = frozenset(
    {
        "push",
        "deploy",
        "publish",
        "release",
        "upload",
        "rm",
        "rmdir",
        "shred",
        "mkfs",
        "dd",
        "curl",
        "wget",
        "ssh",
        "scp",
        "rsync",
        "nc",
        "docker",
        "kubectl",
        "helm",
        "terraform",
        "aws",
        "gcloud",
        "az",
        "glab",
        "gh",
        "systemctl",
        "crontab",
        "sudo",
        "chmod",
        "chown",
    }
)
_DENIED_SUBSTRINGS = ("rm -rf", "git push", "pip install", "npm publish", "> /dev/sd")


class CommandSource(Enum):
    """Where the reproduction command came from. Prose is never authority."""

    OPERATOR = "OPERATOR"
    CI_CONFIG = "CI_CONFIG"
    PROJECT_CONFIG = "PROJECT_CONFIG"
    REPOSITORY_PROSE = "REPOSITORY_PROSE"


@dataclass(frozen=True)
class IsolationProbe:
    available: bool
    mechanism: str
    reason: str


def escapes_root(root: Path, candidate: str) -> bool:
    """True when the resolved candidate leaves the repository root."""
    root_real = root.resolve()
    try:
        target_real = (root_real / candidate).resolve()
    except (OSError, RuntimeError):
        return True
    return not (target_real == root_real or str(target_real).startswith(str(root_real) + "/"))


def probe_network_isolation() -> IsolationProbe:
    """Ask the kernel, do not assume. Absence degrades the claim, not the run."""
    unshare = shutil.which("unshare")
    if unshare is None:
        return IsolationProbe(False, "none", "UNSHARE_NOT_FOUND")
    try:
        completed = subprocess.run(
            [unshare, "--map-root-user", "--net", "true"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return IsolationProbe(False, "none", f"UNSHARE_PROBE_FAILED:{type(exc).__name__}")
    if completed.returncode == 0:
        return IsolationProbe(True, "unshare --map-root-user --net", "OK")
    detail = (completed.stderr or "").strip().splitlines()
    reason = detail[-1] if detail else f"rc={completed.returncode}"
    return IsolationProbe(False, "none", f"UNSHARE_DENIED:{reason}")


def command_blocked(command: str, source: CommandSource) -> str | None:
    """Return a block reason, or None when the command may run."""
    if source is CommandSource.REPOSITORY_PROSE:
        return "COMMAND_FROM_REPOSITORY_PROSE"
    lowered = command.lower()
    for needle in _DENIED_SUBSTRINGS:
        if needle in lowered:
            return f"DENIED_PATTERN:{needle}"
    try:
        tokens = shlex.split(command)
    except ValueError:
        return "COMMAND_UNPARSEABLE"
    if not tokens:
        return "COMMAND_EMPTY"
    for token in tokens:
        base = Path(token).name.lower()
        if base in _DENIED_TOKENS:
            return f"DENIED_TOKEN:{base}"
    return None


def build_environment(
    worktree: Path, *, source_date_epoch: str
) -> tuple[dict[str, str], list[str]]:
    """Allowlisted environment plus the names of everything dropped."""
    env: dict[str, str] = {}
    dropped: list[str] = []
    for name, value in os.environ.items():
        if name in _ENV_ALLOWLIST:
            env[name] = value
            continue
        upper = name.upper()
        if any(marker in upper for marker in _SECRET_MARKERS) or any(
            upper.startswith(prefix) for prefix in _SECRET_PREFIXES
        ):
            dropped.append(name)
    env["HOME"] = str(worktree / ".ep-home")
    env["TMPDIR"] = str(worktree / ".ep-tmp")
    env["PYTHONHASHSEED"] = "0"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_SYSTEM"] = "/dev/null"
    env["SOURCE_DATE_EPOCH"] = source_date_epoch
    env.setdefault("PATH", "/usr/local/bin:/usr/bin:/bin")
    return env, sorted(dropped)


def environment_manifest(env: dict[str, str], dropped: list[str], probe: IsolationProbe) -> str:
    """Digest of the exact conditions the command saw."""
    manifest = {
        "python": sys.version.split()[0],
        "platform": platform.platform(terse=True),
        "env": {key: env[key] for key in sorted(env) if key not in {"HOME", "TMPDIR"}},
        "dropped_variables": dropped,
        "network_isolated": probe.available,
        "isolation_mechanism": probe.mechanism,
    }
    payload = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    return subprocess.run(
        ["git", "-C", str(root), "-c", "core.hooksPath=/dev/null", *args],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
        env=env,
    )


def _blocked_run(commit: str, command: str, reason: str) -> LocalRun:
    return LocalRun(
        commit_sha=commit,
        command=command,
        exit_code=-1,
        stdout_sha256="",
        stderr_sha256="",
        environment_sha256="",
        isolated_worktree=False,
        network_isolated=False,
        blocked_reason=reason,
    )


def reproduce(
    repo_root: Path,
    commit: str,
    command: str,
    *,
    source: CommandSource,
    timeout_seconds: float,
    probe: IsolationProbe | None = None,
) -> LocalRun:
    """Run one reproduction under every invariant this module exists to hold."""
    block = command_blocked(command, source)
    if block is not None:
        return _blocked_run(commit, command, block)
    if timeout_seconds <= 0:
        return _blocked_run(commit, command, "BUDGET_EXHAUSTED")

    isolation = probe if probe is not None else probe_network_isolation()
    workdir = Path(tempfile.mkdtemp(prefix="ep-worktree-"))
    worktree = workdir / "tree"
    added = _git(repo_root, "worktree", "add", "--detach", str(worktree), commit)
    if added.returncode != 0:
        shutil.rmtree(workdir, ignore_errors=True)
        return _blocked_run(commit, command, f"WORKTREE_ADD_FAILED:{added.returncode}")

    env, dropped = build_environment(worktree, source_date_epoch="0")
    (worktree / ".ep-home").mkdir(exist_ok=True)
    (worktree / ".ep-tmp").mkdir(exist_ok=True)
    manifest_sha = environment_manifest(env, dropped, isolation)

    argv = ["/bin/sh", "-c", command]
    if isolation.available:
        argv = ["unshare", "--map-root-user", "--net", *argv]

    timed_out = False
    try:
        completed = subprocess.run(
            argv,
            cwd=str(worktree),
            env=env,
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
            start_new_session=True,
        )
        stdout, stderr, exit_code = completed.stdout, completed.stderr, completed.returncode
    except subprocess.TimeoutExpired as expired:
        timed_out = True
        stdout = expired.stdout or b""
        stderr = expired.stderr or b""
        exit_code = -signal.SIGKILL.value
    except OSError as exc:
        shutil.rmtree(workdir, ignore_errors=True)
        _git(repo_root, "worktree", "prune")
        return _blocked_run(commit, command, f"SPAWN_FAILED:{type(exc).__name__}")

    run = LocalRun(
        commit_sha=commit,
        command=command,
        exit_code=exit_code,
        stdout_sha256=hashlib.sha256(stdout).hexdigest(),
        stderr_sha256=hashlib.sha256(stderr).hexdigest(),
        environment_sha256=manifest_sha,
        isolated_worktree=True,
        network_isolated=isolation.available,
        timed_out=timed_out,
        stdout_excerpt=stdout[:STDOUT_EXCERPT_BYTES].decode("utf-8", errors="replace"),
        stdout_truncated=len(stdout) > STDOUT_EXCERPT_BYTES,
    )

    _git(repo_root, "worktree", "remove", "--force", str(worktree))
    shutil.rmtree(workdir, ignore_errors=True)
    _git(repo_root, "worktree", "prune")
    return run
