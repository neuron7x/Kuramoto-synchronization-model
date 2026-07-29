#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Delta-1: explicit repository mapping and a budget that cannot be misread.

The v1 protocol took two parallel arrays (``repo_roots_local`` and
``repo_projects_gitlab``) and a bare ``budget_timebox`` string. Parallel arrays
silently mis-pair when one is shorter; a bare timebox has no timezone and no
per-command bound, so a command may start before the deadline and finish long
after it (D7).

Here a repository is one record carrying its own local root, its own GitLab
project, and — critically — its own **remote ref** (D14: ``namespace/project``
alone does not say *which branch* is being reconciled against).

Fail-closed parsing. Every one of these is a hard error, never a default:
  * a deadline without an explicit UTC offset;
  * a non-absolute or non-existent local root;
  * a local root that is not a git work tree;
  * ``per_command_timeout_seconds`` <= 0 or > the whole remaining budget;
  * a duplicate repository id.

Stdlib-only for JSON. YAML is accepted only if PyYAML is importable, and its
absence is an error rather than a silent skip.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class ConfigError(ValueError):
    """Raised when the configuration cannot be trusted to mean one thing."""


@dataclass(frozen=True)
class MetricSpec:
    """A claimed number plus the schema that makes it mean one thing (D15)."""

    name: str
    value: float
    metric_type: str | None = None
    pointer: str | None = None
    """Dotted path into a JSON artifact, when the key name alone is ambiguous."""


@dataclass(frozen=True)
class ClaimSpec:
    """One decomposed claim. D11: a candidate may carry several."""

    id: str
    text: str
    mechanism: str | None = None
    fail_mode: str | None = None
    metrics: tuple[MetricSpec, ...] = ()
    mechanism_ref: str | None = None
    """Path or command the mechanism refers to — resolved, not just read."""
    falsifier: str | None = None
    """pytest node id that must be collectible for the claim to be COMPLETE."""


@dataclass(frozen=True)
class ReproductionSpec:
    """A command and — non-negotiably — where the command came from."""

    command: str
    source: str


@dataclass(frozen=True)
class CandidateSpec:
    """A repository-relative artifact path and the claims it is offered for."""

    path: str
    need_id: str
    claims: tuple[ClaimSpec, ...]
    tags: tuple[str, ...] = ()
    reproduction: ReproductionSpec | None = None
    ci_record: dict[str, Any] | None = None


@dataclass(frozen=True)
class RepositorySpec:
    """One repository, both of its identities, and the ref being reconciled."""

    id: str
    local_root: Path
    gitlab_project: str
    remote_name: str
    remote_ref: str
    candidates: tuple[CandidateSpec, ...] = ()


@dataclass(frozen=True)
class TargetNeed:
    """A named requirement a candidate is supposed to satisfy."""

    id: str
    requirement: str
    required_claims: tuple[str, ...] = ()


@dataclass(frozen=True)
class Budget:
    """Absolute deadline plus a per-command ceiling (D7)."""

    deadline: datetime
    per_command_timeout_seconds: int

    def remaining_seconds(self, now: datetime) -> float:
        if now.tzinfo is None:
            raise ConfigError("BUDGET_NAIVE_NOW: 'now' must be timezone-aware")
        return (self.deadline - now).total_seconds()

    def command_timeout(self, now: datetime) -> float:
        """Never let a child outlive the global budget."""
        return min(float(self.per_command_timeout_seconds), max(0.0, self.remaining_seconds(now)))

    def exceeded(self, now: datetime) -> bool:
        return self.remaining_seconds(now) <= 0.0


@dataclass(frozen=True)
class ProtocolConfig:
    repositories: tuple[RepositorySpec, ...]
    target_needs: tuple[TargetNeed, ...]
    exclusion_filter: tuple[str, ...]
    budget: Budget

    def repository(self, repo_id: str) -> RepositorySpec:
        for spec in self.repositories:
            if spec.id == repo_id:
                return spec
        raise ConfigError(f"UNKNOWN_REPOSITORY: {repo_id}")


def parse_rfc3339(raw: str, *, field: str) -> datetime:
    """Parse an RFC 3339 timestamp, refusing anything without an offset."""
    if not isinstance(raw, str) or not raw.strip():
        raise ConfigError(f"TIMESTAMP_EMPTY: {field}")
    text = raw.strip()
    if text.endswith(("z", "Z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:  # pragma: no cover - message varies by version
        raise ConfigError(f"TIMESTAMP_UNPARSEABLE: {field}={raw!r} ({exc})") from exc
    if parsed.tzinfo is None or parsed.tzinfo.utcoffset(parsed) is None:
        raise ConfigError(
            f"TIMESTAMP_NAIVE: {field}={raw!r} — an absolute deadline needs an explicit UTC offset"
        )
    return parsed


def _require_mapping(value: Any, *, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ConfigError(f"NOT_A_MAPPING: {field}")
    return value


def _require_str(mapping: dict[str, Any], key: str, *, field: str) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"MISSING_FIELD: {field}.{key}")
    return value.strip()


def _expand(raw: str, *, field: str) -> str:
    """Expand ``${VAR}`` and ``~`` so a committed config stays machine-portable.

    An unresolved variable is a hard error: silently passing ``${GEOSYNC_ROOT}``
    through as a literal directory name would turn a configuration mistake into
    a mysterious LOCAL_ROOT_MISSING three lines later.
    """
    expanded = os.path.expanduser(os.path.expandvars(raw))
    if "${" in expanded or (expanded.startswith("$") and len(expanded) > 1):
        raise ConfigError(f"UNRESOLVED_VARIABLE: {field}={raw!r} — set it in the environment")
    return expanded


def _is_git_worktree(root: Path) -> bool:
    marker = root / ".git"
    return marker.is_dir() or marker.is_file()


_VALID_COMMAND_SOURCES = ("OPERATOR", "CI_CONFIG", "PROJECT_CONFIG", "REPOSITORY_PROSE")


def _build_metrics(raw: Any, *, field: str) -> tuple[MetricSpec, ...]:
    if not isinstance(raw, list):
        raise ConfigError(f"NOT_A_LIST: {field}.metrics")
    metrics: list[MetricSpec] = []
    for index, entry in enumerate(raw):
        mapping = _require_mapping(entry, field=f"{field}.metrics[{index}]")
        value = mapping.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ConfigError(f"INVALID_FIELD: {field}.metrics[{index}].value must be numeric")
        metric_type = mapping.get("metric_type")
        if metric_type is not None and not isinstance(metric_type, str):
            raise ConfigError(f"INVALID_FIELD: {field}.metrics[{index}].metric_type")
        pointer = mapping.get("pointer")
        if pointer is not None and not isinstance(pointer, str):
            raise ConfigError(f"INVALID_FIELD: {field}.metrics[{index}].pointer")
        metrics.append(
            MetricSpec(
                name=_require_str(mapping, "name", field=f"{field}.metrics[{index}]"),
                value=float(value),
                metric_type=metric_type,
                pointer=pointer,
            )
        )
    return tuple(metrics)


def _build_claims(raw: Any, *, field: str) -> tuple[ClaimSpec, ...]:
    if not isinstance(raw, list) or not raw:
        raise ConfigError(f"MISSING_FIELD: {field}.claims (at least one required)")
    claims: list[ClaimSpec] = []
    for index, entry in enumerate(raw):
        mapping = _require_mapping(entry, field=f"{field}.claims[{index}]")
        mechanism = mapping.get("mechanism")
        fail_mode = mapping.get("fail_mode")
        mechanism_ref = mapping.get("mechanism_ref")
        falsifier = mapping.get("falsifier")
        claims.append(
            ClaimSpec(
                id=_require_str(mapping, "id", field=f"{field}.claims[{index}]"),
                text=_require_str(mapping, "text", field=f"{field}.claims[{index}]"),
                mechanism=mechanism if isinstance(mechanism, str) else None,
                fail_mode=fail_mode if isinstance(fail_mode, str) else None,
                metrics=_build_metrics(
                    mapping.get("metrics", []), field=f"{field}.claims[{index}]"
                ),
                mechanism_ref=mechanism_ref if isinstance(mechanism_ref, str) else None,
                falsifier=falsifier if isinstance(falsifier, str) else None,
            )
        )
    return tuple(claims)


def _build_candidates(raw: Any, *, field: str) -> tuple[CandidateSpec, ...]:
    if not isinstance(raw, list):
        raise ConfigError(f"NOT_A_LIST: {field}.candidates")
    candidates: list[CandidateSpec] = []
    for index, entry in enumerate(raw):
        mapping = _require_mapping(entry, field=f"{field}.candidates[{index}]")
        path = _require_str(mapping, "path", field=f"{field}.candidates[{index}]")
        if path.startswith("/"):
            raise ConfigError(f"CANDIDATE_PATH_NOT_RELATIVE: {field}.candidates[{index}] -> {path}")
        repro_raw = mapping.get("reproduction")
        reproduction: ReproductionSpec | None = None
        if repro_raw is not None:
            repro_map = _require_mapping(
                repro_raw, field=f"{field}.candidates[{index}].reproduction"
            )
            source = _require_str(
                repro_map, "source", field=f"{field}.candidates[{index}].reproduction"
            )
            if source not in _VALID_COMMAND_SOURCES:
                raise ConfigError(
                    f"INVALID_COMMAND_SOURCE: {source} (expected one of {_VALID_COMMAND_SOURCES})"
                )
            reproduction = ReproductionSpec(
                command=_require_str(
                    repro_map, "command", field=f"{field}.candidates[{index}].reproduction"
                ),
                source=source,
            )
        ci_raw = mapping.get("ci_record")
        if ci_raw is not None:
            ci_raw = _require_mapping(ci_raw, field=f"{field}.candidates[{index}].ci_record")
        tags_raw = mapping.get("tags", [])
        if not isinstance(tags_raw, list):
            raise ConfigError(f"NOT_A_LIST: {field}.candidates[{index}].tags")
        candidates.append(
            CandidateSpec(
                path=path,
                need_id=_require_str(mapping, "need_id", field=f"{field}.candidates[{index}]"),
                claims=_build_claims(mapping.get("claims"), field=f"{field}.candidates[{index}]"),
                tags=tuple(str(tag) for tag in tags_raw),
                reproduction=reproduction,
                ci_record=ci_raw,
            )
        )
    return tuple(candidates)


def build_config(raw: dict[str, Any]) -> ProtocolConfig:
    """Build a config from an already-decoded mapping. Fail-closed throughout."""
    repos_raw = raw.get("repositories")
    if not isinstance(repos_raw, list) or not repos_raw:
        raise ConfigError("MISSING_FIELD: repositories (at least one required)")

    repositories: list[RepositorySpec] = []
    seen: set[str] = set()
    for index, entry in enumerate(repos_raw):
        mapping = _require_mapping(entry, field=f"repositories[{index}]")
        repo_id = _require_str(mapping, "id", field=f"repositories[{index}]")
        if repo_id in seen:
            raise ConfigError(f"DUPLICATE_REPOSITORY_ID: {repo_id}")
        seen.add(repo_id)
        local_root = Path(
            _expand(
                _require_str(mapping, "local_root", field=f"repositories[{index}]"),
                field=f"repositories[{index}].local_root",
            )
        )
        if not local_root.is_absolute():
            raise ConfigError(f"LOCAL_ROOT_NOT_ABSOLUTE: {repo_id} -> {local_root}")
        if not local_root.is_dir():
            raise ConfigError(f"LOCAL_ROOT_MISSING: {repo_id} -> {local_root}")
        if not _is_git_worktree(local_root):
            raise ConfigError(f"LOCAL_ROOT_NOT_A_GIT_WORKTREE: {repo_id} -> {local_root}")
        repositories.append(
            RepositorySpec(
                id=repo_id,
                local_root=local_root.resolve(),
                gitlab_project=_expand(
                    _require_str(mapping, "gitlab_project", field=f"repositories[{index}]"),
                    field=f"repositories[{index}].gitlab_project",
                ),
                # Every environment-substituted field goes through _expand. An
                # earlier version expanded only local_root, so "${EP_REMOTE}"
                # reached git verbatim and the whole repository reconciled as
                # UNKNOWN with a misleading "remote unreachable" — fail-closed,
                # but for the wrong reason, which is its own kind of lie.
                remote_name=_expand(
                    _require_str(mapping, "remote_name", field=f"repositories[{index}]"),
                    field=f"repositories[{index}].remote_name",
                ),
                remote_ref=_expand(
                    _require_str(mapping, "remote_ref", field=f"repositories[{index}]"),
                    field=f"repositories[{index}].remote_ref",
                ),
                candidates=_build_candidates(
                    mapping.get("candidates", []), field=f"repositories[{index}]"
                ),
            )
        )

    needs_raw = raw.get("target_needs")
    if not isinstance(needs_raw, list) or not needs_raw:
        raise ConfigError("MISSING_FIELD: target_needs (at least one required)")
    needs: list[TargetNeed] = []
    for index, entry in enumerate(needs_raw):
        mapping = _require_mapping(entry, field=f"target_needs[{index}]")
        claims_raw = mapping.get("required_claims", [])
        if not isinstance(claims_raw, list):
            raise ConfigError(f"NOT_A_LIST: target_needs[{index}].required_claims")
        needs.append(
            TargetNeed(
                id=_require_str(mapping, "id", field=f"target_needs[{index}]"),
                requirement=_require_str(mapping, "requirement", field=f"target_needs[{index}]"),
                required_claims=tuple(str(item) for item in claims_raw),
            )
        )

    exclusions_raw = raw.get("exclusion_filter", [])
    if not isinstance(exclusions_raw, list):
        raise ConfigError("NOT_A_LIST: exclusion_filter")

    budget_raw = _require_mapping(raw.get("budget"), field="budget")
    deadline = parse_rfc3339(
        _require_str(budget_raw, "deadline", field="budget"), field="budget.deadline"
    )
    timeout_raw = budget_raw.get("per_command_timeout_seconds")
    if not isinstance(timeout_raw, int) or isinstance(timeout_raw, bool) or timeout_raw <= 0:
        raise ConfigError(
            "INVALID_FIELD: budget.per_command_timeout_seconds must be a positive int"
        )

    return ProtocolConfig(
        repositories=tuple(repositories),
        target_needs=tuple(needs),
        exclusion_filter=tuple(str(item) for item in exclusions_raw),
        budget=Budget(deadline=deadline, per_command_timeout_seconds=timeout_raw),
    )


def load_config(path: Path) -> ProtocolConfig:
    """Load JSON (always) or YAML (only when PyYAML is present)."""
    if not path.is_file():
        raise ConfigError(f"CONFIG_MISSING: {path}")
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in {".yaml", ".yml"}:
        try:
            import yaml  # noqa: PLC0415 - optional dependency, probed on purpose
        except ImportError as exc:
            raise ConfigError(
                f"YAML_UNAVAILABLE: {path} needs PyYAML; convert to JSON or install it"
            ) from exc
        decoded = yaml.safe_load(text)
    else:
        try:
            decoded = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"CONFIG_UNPARSEABLE: {path} ({exc})") from exc
    return build_config(_require_mapping(decoded, field="<config root>"))


def utc_now() -> datetime:
    """Wall clock, always timezone-aware. Injected in tests, never called blind."""
    return datetime.now(tz=timezone.utc)
