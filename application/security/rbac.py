# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Centralised role-based and attribute-based access control policies."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, MutableMapping, Sequence

import yaml
from fastapi import HTTPException, Request, status

from src.admin.remote_control import AdminIdentity
from src.audit.audit_logger import AuditLogger

__all__ = [
    "AttributeConstraint",
    "AuthorizationDecision",
    "AuthorizationGateway",
    "PermissionGrant",
    "RBACConfiguration",
    "RBACPolicy",
    "ResolvedPermission",
    "TemporaryAccessGrant",
    "build_authorization_gateway",
    "load_rbac_configuration",
]


_LOGGER = logging.getLogger("geosync.rbac")


def _normalise_token(value: str, *, label: str) -> str:
    candidate = value.strip().lower()
    if not candidate:
        raise ValueError(f"{label} must be a non-empty string")
    return candidate


def _normalise_role(value: str) -> str:
    return _normalise_token(value, label="role")


def _normalise_subject(value: str) -> str:
    return _normalise_token(value, label="subject")


def _ensure_utc(timestamp: datetime) -> datetime:
    if timestamp.tzinfo is None:
        return timestamp.replace(tzinfo=timezone.utc)
    return timestamp.astimezone(timezone.utc)


def _parse_iso8601(timestamp: str) -> datetime:
    value = timestamp.strip()
    if not value:
        raise ValueError("expires_at must be a non-empty ISO8601 string")
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:  # pragma: no cover - defensive guard
        raise ValueError(f"Invalid ISO8601 timestamp: {timestamp}") from exc
    return _ensure_utc(parsed)


def _resolve_request_ip(request: Request | None) -> str:
    if request is None:
        return "unknown"
    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        for part in forwarded_for.split(","):
            candidate = part.strip()
            if candidate:
                return candidate
    real_ip = request.headers.get("X-Real-IP")
    if real_ip:
        return real_ip.strip() or "unknown"
    if request.client is not None and request.client.host:
        return request.client.host
    return "unknown"


def _normalise_attribute_value(value: Any) -> set[str]:
    if value is None:
        return set()
    if isinstance(value, str):
        candidate = value.strip().lower()
        return {candidate} if candidate else set()
    if isinstance(value, Mapping):
        collected: set[str] = set()
        for inner in value.values():
            collected.update(_normalise_attribute_value(inner))
        return collected
    if isinstance(value, Iterable) and not isinstance(value, (bytes, bytearray)):
        collected: set[str] = set()
        for entry in value:
            collected.update(_normalise_attribute_value(entry))
        return collected
    candidate = str(value).strip().lower()
    return {candidate} if candidate else set()


def _normalise_attributes(attributes: Mapping[str, Any]) -> dict[str, set[str]]:
    normalised: dict[str, set[str]] = {}
    for key, value in attributes.items():
        if not isinstance(key, str):
            continue
        name = key.strip().lower()
        if not name:
            continue
        values = _normalise_attribute_value(value)
        if values:
            normalised[name] = values
    return normalised


@dataclass(frozen=True)
class AttributeConstraint:
    """Attribute constraint enforced during authorisation."""

    name: str
    allowed_values: frozenset[str] = field(default_factory=frozenset)
    allow_any: bool = False
    allow_subject: bool = False

    def is_satisfied(
        self,
        values: set[str] | None,
        *,
        identity: AdminIdentity,
    ) -> bool:
        """Return whether the normalised attribute ``values`` satisfy this constraint.

        Fail-closed: ``None`` or an empty set returns ``False`` regardless of flags.
        Otherwise ``allow_any`` accepts any non-empty value; ``allow_subject``
        accepts when ``identity.subject.lower()`` is among ``values``; else the
        result is whether ``values`` intersects ``allowed_values``.
        """
        if values is None or not values:
            return False
        if self.allow_any:
            return True
        if self.allow_subject and identity.subject.lower() in values:
            return True
        return bool(self.allowed_values.intersection(values))


@dataclass(frozen=True)
class PermissionGrant:
    """Concrete permission for a resource/action pair."""

    resource: str
    action: str
    attributes: tuple[AttributeConstraint, ...] = ()

    def matches(
        self,
        *,
        resource: str,
        action: str,
        attributes: Mapping[str, set[str]],
        identity: AdminIdentity,
    ) -> bool:
        """Return whether this grant covers ``resource``/``action`` for ``identity``.

        Requires exact equality of ``resource`` and ``action`` (callers pass
        normalised lower-case tokens) and that every attribute constraint is
        satisfied by ``attributes[constraint.name]``; a missing attribute fails
        its constraint. A grant with no constraints matches on resource/action alone.
        """
        if self.resource != resource or self.action != action:
            return False
        return all(
            constraint.is_satisfied(attributes.get(constraint.name), identity=identity)
            for constraint in self.attributes
        )


@dataclass(frozen=True)
class ResolvedPermission:
    """Permission resolved for a particular role or grant source."""

    permission: PermissionGrant
    source: str
    temporary: bool = False


@dataclass(frozen=True)
class RoleDefinition:
    """Parsed RBAC role: name, description, direct permissions, inherited role names.

    ``inherits`` lists parent role names whose permissions are merged by
    :class:`RBACPolicy`; unknown or circular parents are rejected there.
    """

    name: str
    description: str
    permissions: tuple[PermissionGrant, ...]
    inherits: tuple[str, ...] = ()


@dataclass(frozen=True)
class TemporaryAccessGrant:
    """Time-bound access delegation for a specific subject."""

    subject: str
    permission: PermissionGrant
    expires_at: datetime
    reason: str
    requested_by: str | None = None

    @property
    def subject_key(self) -> str:
        """Subject normalised by strip + lower-case; raises ``ValueError`` if empty."""
        return _normalise_subject(self.subject)

    def as_resolved_permission(self) -> ResolvedPermission:
        """Wrap the grant as a ``ResolvedPermission``.

        The source is ``"temporary:<reason>"`` and ``temporary`` is ``True``.
        Expiry is not checked here.
        """
        return ResolvedPermission(
            permission=self.permission,
            source=f"temporary:{self.reason}",
            temporary=True,
        )


@dataclass(frozen=True)
class AuthorizationDecision:
    """Result of an authorisation evaluation."""

    allowed: bool
    resource: str
    action: str
    attributes: Mapping[str, set[str]]
    raw_attributes: Mapping[str, Any]
    matched_source: str | None = None
    temporary: bool = False
    required_roles: tuple[str, ...] = ()
    failure_reason: str | None = None


class RBACPolicy:
    """In-memory representation of RBAC role definitions."""

    def __init__(self, roles: Mapping[str, RoleDefinition]) -> None:
        if not roles:
            raise ValueError("At least one RBAC role must be defined")
        self._roles: dict[str, RoleDefinition] = dict(roles)
        self._resolved_permissions: MutableMapping[str, tuple[ResolvedPermission, ...]] = {}
        self._permission_index: MutableMapping[tuple[str, str], set[str]] = {}
        self._build_indexes()

    def _build_indexes(self) -> None:
        for role_name in self._roles:
            resolved = self._resolve_role(role_name)
            self._resolved_permissions[role_name] = resolved
            for entry in resolved:
                key = (entry.permission.resource, entry.permission.action)
                self._permission_index.setdefault(key, set()).add(role_name)

    def _resolve_role(
        self,
        role_name: str,
        *,
        _stack: tuple[str, ...] = (),
    ) -> tuple[ResolvedPermission, ...]:
        if role_name not in self._roles:
            raise KeyError(f"Unknown role: {role_name}")
        if role_name in _stack:
            raise ValueError("Detected circular RBAC role inheritance")

        definition = self._roles[role_name]
        resolved: dict[PermissionGrant, ResolvedPermission] = {}

        for permission in definition.permissions:
            resolved.setdefault(
                permission,
                ResolvedPermission(permission=permission, source=f"role:{role_name}"),
            )

        for parent in definition.inherits:
            parent_permissions = self._resolve_role(parent, _stack=_stack + (role_name,))
            for entry in parent_permissions:
                resolved.setdefault(entry.permission, entry)

        return tuple(resolved.values())

    def permissions_for_role(self, role_name: str) -> tuple[ResolvedPermission, ...]:
        """Return resolved permissions (direct + inherited) for ``role_name``.

        Unknown roles return an empty tuple; no exception is raised.
        """
        return self._resolved_permissions.get(role_name, ())

    def roles_granting(self, resource: str, action: str) -> tuple[str, ...]:
        """Return sorted names of roles whose resolved permissions include the pair.

        Attribute constraints are ignored; ``resource`` and ``action`` are matched
        exactly against the index (no normalisation is applied here).
        """
        key = (resource, action)
        roles = self._permission_index.get(key, set())
        return tuple(sorted(roles))


@dataclass(frozen=True)
class RBACConfiguration:
    """Loaded RBAC configuration: the role policy and the parsed temporary grants."""

    policy: RBACPolicy
    temporary_grants: tuple[TemporaryAccessGrant, ...]


class AuthorizationGateway:
    """Centralised policy decision point for REST and UI components."""

    def __init__(
        self,
        *,
        policy: RBACPolicy,
        audit_logger: AuditLogger,
        clock: Callable[[], datetime] | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._policy = policy
        self._audit_logger = audit_logger
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._logger = logger or _LOGGER
        self._temporary: dict[str, list[TemporaryAccessGrant]] = {}
        self._lock = threading.Lock()

    def register_temporary_grants(self, grants: Sequence[TemporaryAccessGrant]) -> None:
        """Add each grant in ``grants`` via :meth:`add_temporary_grant`."""
        for grant in grants:
            self.add_temporary_grant(grant)

    def add_temporary_grant(self, grant: TemporaryAccessGrant) -> None:
        """Store ``grant`` under its normalised subject key, kept sorted by ``expires_at``.

        Thread-safe (holds the gateway lock). Expired grants are not rejected
        here; they are pruned lazily during evaluation.
        """
        with self._lock:
            bucket = self._temporary.setdefault(grant.subject_key, [])
            bucket.append(grant)
            bucket.sort(key=lambda item: item.expires_at)

    def evaluate(
        self,
        *,
        identity: AdminIdentity,
        resource: str,
        action: str,
        attributes: Mapping[str, Any] | None = None,
    ) -> AuthorizationDecision:
        """Evaluate an access request without logging or raising on denial.

        ``resource`` and ``action`` are stripped and lower-cased; empty values
        raise ``ValueError``. Role permissions of ``identity.role_set`` are
        checked first (roles in sorted order), then the subject's temporary
        grants with ``expires_at >= clock()``; expired grants are pruned. The
        first matching permission yields ``allowed=True`` with its source.

        Returns:
            ``AuthorizationDecision``. On denial ``failure_reason`` is
            ``"attribute_mismatch"`` if some resource/action-matching permission
            failed its attribute constraints, else ``"missing_role"``;
            ``required_roles`` lists roles granting the pair.
        """
        raw_attributes = dict(attributes or {})
        normalised_resource = _normalise_token(resource, label="resource")
        normalised_action = _normalise_token(action, label="action")
        normalised_attributes = _normalise_attributes(raw_attributes)

        attribute_mismatch = False
        for role in sorted(identity.role_set):
            permissions = self._policy.permissions_for_role(role)
            for entry in permissions:
                if entry.permission.resource != normalised_resource:
                    continue
                if entry.permission.action != normalised_action:
                    continue
                if entry.permission.matches(
                    resource=normalised_resource,
                    action=normalised_action,
                    attributes=normalised_attributes,
                    identity=identity,
                ):
                    return AuthorizationDecision(
                        allowed=True,
                        resource=normalised_resource,
                        action=normalised_action,
                        attributes=normalised_attributes,
                        raw_attributes=raw_attributes,
                        matched_source=entry.source,
                        temporary=entry.temporary,
                        required_roles=(),
                    )
                attribute_mismatch = True

        now = self._clock()
        subject_key = identity.subject.lower()
        for grant in self._active_grants(subject_key, now):
            entry = grant.as_resolved_permission()
            if entry.permission.resource != normalised_resource:
                continue
            if entry.permission.action != normalised_action:
                continue
            if entry.permission.matches(
                resource=normalised_resource,
                action=normalised_action,
                attributes=normalised_attributes,
                identity=identity,
            ):
                return AuthorizationDecision(
                    allowed=True,
                    resource=normalised_resource,
                    action=normalised_action,
                    attributes=normalised_attributes,
                    raw_attributes=raw_attributes,
                    matched_source=entry.source,
                    temporary=True,
                    required_roles=(),
                )
            attribute_mismatch = True

        reason = "attribute_mismatch" if attribute_mismatch else "missing_role"
        required_roles = self._policy.roles_granting(normalised_resource, normalised_action)
        return AuthorizationDecision(
            allowed=False,
            resource=normalised_resource,
            action=normalised_action,
            attributes=normalised_attributes,
            raw_attributes=raw_attributes,
            matched_source=None,
            temporary=False,
            required_roles=required_roles,
            failure_reason=reason,
        )

    def enforce(
        self,
        *,
        identity: AdminIdentity,
        resource: str,
        action: str,
        attributes: Mapping[str, Any] | None = None,
        request: Request | None = None,
    ) -> AuthorizationDecision:
        """Evaluate the request, audit-log the outcome, and raise on denial.

        Allowed decisions are logged and audit-logged as ``authorization.allow``
        and returned. Denials are logged as ``authorization.deny`` and then fail
        closed. The client IP for the audit record is taken from ``request``
        (``X-Forwarded-For`` first entry, ``X-Real-IP``, client host, else
        ``"unknown"``).

        Raises:
            HTTPException: 403 with ``message``, ``resource``, ``action`` and,
                when present, ``required_roles`` and ``failure_reason``.
            ValueError: empty ``resource`` or ``action`` (from :meth:`evaluate`).
        """
        decision = self.evaluate(
            identity=identity,
            resource=resource,
            action=action,
            attributes=attributes,
        )
        if decision.allowed:
            self._log_allow(identity, decision, request)
            return decision
        self._log_deny(identity, decision, request)
        detail = {
            "message": "Insufficient privileges for this operation.",
            "resource": decision.resource,
            "action": decision.action,
        }
        if decision.required_roles:
            detail["required_roles"] = list(decision.required_roles)
        if decision.failure_reason:
            detail["failure_reason"] = decision.failure_reason
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)

    def _active_grants(
        self,
        subject_key: str,
        now: datetime,
    ) -> list[TemporaryAccessGrant]:
        with self._lock:
            grants = self._temporary.get(subject_key)
            if not grants:
                return []
            active: list[TemporaryAccessGrant] = []
            remaining: list[TemporaryAccessGrant] = []
            for grant in grants:
                if grant.expires_at >= now:
                    active.append(grant)
                    remaining.append(grant)
                else:
                    self._logger.info(
                        "Expired temporary access grant",
                        extra={"grant_reason": grant.reason},
                    )
            if remaining:
                self._temporary[subject_key] = remaining
            else:
                self._temporary.pop(subject_key, None)
            return active

    def _log_allow(
        self,
        identity: AdminIdentity,
        decision: AuthorizationDecision,
        request: Request | None,
    ) -> None:
        ip_address = _resolve_request_ip(request)
        self._logger.info(
            "authorization.allowed",
            extra={
                "subject": identity.subject,
                "resource": decision.resource,
                "action": decision.action,
                "roles": sorted(identity.role_set),
                "temporary": decision.temporary,
            },
        )
        self._audit_logger.log_event(
            event_type="authorization.allow",
            actor=identity.subject,
            ip_address=ip_address,
            details={
                "resource": decision.resource,
                "action": decision.action,
                "roles": sorted(identity.role_set),
                "temporary": decision.temporary,
                "matched_source": decision.matched_source,
            },
        )

    def _log_deny(
        self,
        identity: AdminIdentity,
        decision: AuthorizationDecision,
        request: Request | None,
    ) -> None:
        ip_address = _resolve_request_ip(request)
        self._logger.warning(
            "authorization.denied",
            extra={
                "subject": identity.subject,
                "resource": decision.resource,
                "action": decision.action,
                "roles": sorted(identity.role_set),
                "failure_reason": decision.failure_reason,
            },
        )
        self._audit_logger.log_event(
            event_type="authorization.deny",
            actor=identity.subject,
            ip_address=ip_address,
            details={
                "resource": decision.resource,
                "action": decision.action,
                "roles": sorted(identity.role_set),
                "failure_reason": decision.failure_reason,
                "required_roles": list(decision.required_roles),
                "attributes": {key: sorted(value) for key, value in decision.attributes.items()},
            },
        )


def _parse_attribute_constraints(
    payload: Mapping[str, Any] | None,
) -> tuple[AttributeConstraint, ...]:
    if not payload:
        return ()
    constraints: list[AttributeConstraint] = []
    for raw_name, raw_value in payload.items():
        if not isinstance(raw_name, str):
            raise ValueError("Attribute names must be strings")
        name = raw_name.strip().lower()
        if not name:
            raise ValueError("Attribute names must be non-empty strings")
        allow_any = False
        allow_subject = False
        allowed: set[str] = set()
        values: Iterable[Any]
        if isinstance(raw_value, str):
            values = [raw_value]
        elif isinstance(raw_value, Iterable) and not isinstance(raw_value, (bytes, bytearray)):
            values = raw_value
        else:
            values = [raw_value]
        for entry in values:
            if isinstance(entry, str) and entry.strip() == "*":
                allow_any = True
                continue
            if isinstance(entry, str) and entry.strip().lower() == "$self":
                allow_subject = True
                continue
            candidate = str(entry).strip().lower()
            if candidate:
                allowed.add(candidate)
        constraints.append(
            AttributeConstraint(
                name=name,
                allowed_values=frozenset(allowed),
                allow_any=allow_any,
                allow_subject=allow_subject,
            )
        )
    return tuple(constraints)


def _parse_permission(payload: Mapping[str, Any]) -> PermissionGrant:
    try:
        resource = _normalise_token(str(payload["resource"]), label="resource")
        action = _normalise_token(str(payload["action"]), label="action")
    except KeyError as exc:
        raise ValueError("Permission entries must define resource and action") from exc
    attributes_payload = payload.get("attributes")
    if attributes_payload is not None and not isinstance(attributes_payload, Mapping):
        raise ValueError("Permission attributes must be a mapping")
    constraints = _parse_attribute_constraints(attributes_payload)
    return PermissionGrant(resource=resource, action=action, attributes=constraints)


def _parse_role(name: str, payload: Mapping[str, Any]) -> RoleDefinition:
    description = str(payload.get("description", "")).strip()
    if not description:
        raise ValueError(f"Role {name} is missing a description")
    permissions_payload = payload.get("permissions")
    if not isinstance(permissions_payload, Sequence) or not permissions_payload:
        raise ValueError(f"Role {name} must define at least one permission")
    permissions = tuple(
        _parse_permission(entry) for entry in permissions_payload if isinstance(entry, Mapping)
    )
    inherits_payload = payload.get("inherits", ())
    if isinstance(inherits_payload, str):
        inherits_payload = [inherits_payload]
    inherits = tuple(_normalise_role(str(role)) for role in inherits_payload)
    return RoleDefinition(
        name=_normalise_role(name),
        description=description,
        permissions=permissions,
        inherits=inherits,
    )


def _parse_temporary_grant(payload: Mapping[str, Any]) -> TemporaryAccessGrant:
    try:
        subject = str(payload["subject"])
        resource = str(payload["resource"])
        action = str(payload["action"])
        expires_at = str(payload["expires_at"])
    except KeyError as exc:
        raise ValueError("Temporary grants require subject, resource, action, expires_at") from exc

    permission = _parse_permission(
        {
            "resource": resource,
            "action": action,
            "attributes": payload.get("attributes"),
        }
    )
    return TemporaryAccessGrant(
        subject=subject,
        permission=permission,
        expires_at=_parse_iso8601(expires_at),
        reason=str(payload.get("reason", "temporary grant")),
        requested_by=payload.get("requested_by"),
    )


def load_rbac_configuration(path: Path) -> RBACConfiguration:
    """Parse a YAML RBAC policy file into an :class:`RBACConfiguration`.

    The file must contain a ``roles`` mapping (name -> mapping with a
    non-empty ``description``, a non-empty ``permissions`` sequence and
    optional ``inherits``) and may contain a ``temporary_grants`` sequence.

    Raises:
        FileNotFoundError: ``path`` does not exist.
        ValueError: missing/malformed ``roles``, role or grant entries that
            are not mappings, ``temporary_grants`` that is neither a sequence
            nor empty, any field-level validation failure while parsing, an
            empty ``roles`` mapping, or circular role inheritance.
        KeyError: an ``inherits`` entry names an undefined role.
    """
    if not path.exists():
        raise FileNotFoundError(f"RBAC policy file not found: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    roles_payload = data.get("roles")
    if not isinstance(roles_payload, Mapping):
        raise ValueError("RBAC configuration must define roles")
    roles: dict[str, RoleDefinition] = {}
    for name, payload in roles_payload.items():
        if not isinstance(payload, Mapping):
            raise ValueError("Role definitions must be mappings")
        role = _parse_role(str(name), payload)
        roles[role.name] = role
    policy = RBACPolicy(roles)

    grants_payload = data.get("temporary_grants", ())
    grants: list[TemporaryAccessGrant] = []
    if isinstance(grants_payload, Sequence):
        for entry in grants_payload:
            if not isinstance(entry, Mapping):
                raise ValueError("Temporary grant entries must be mappings")
            grants.append(_parse_temporary_grant(entry))
    elif grants_payload:
        raise ValueError("temporary_grants must be a sequence")

    return RBACConfiguration(policy=policy, temporary_grants=tuple(grants))


def build_authorization_gateway(
    *,
    policy_path: Path,
    audit_logger: AuditLogger,
    clock: Callable[[], datetime] | None = None,
    logger: logging.Logger | None = None,
) -> AuthorizationGateway:
    """Load the policy at ``policy_path`` and return a configured gateway.

    The temporary grants from the file are registered on the gateway.
    Propagates every exception raised by :func:`load_rbac_configuration`.
    """
    configuration = load_rbac_configuration(policy_path)
    gateway = AuthorizationGateway(
        policy=configuration.policy,
        audit_logger=audit_logger,
        clock=clock,
        logger=logger,
    )
    gateway.register_temporary_grants(configuration.temporary_grants)
    return gateway
