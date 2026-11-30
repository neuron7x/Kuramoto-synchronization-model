# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Policy deployment utilities with rollback and shadow routing."""

from __future__ import annotations

import concurrent.futures
import random
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, Optional

from runtime.model_registry import ModelMetadata

PolicyHandler = Callable[..., Any]


@dataclass(frozen=True)
class PolicyVersion:
    """A concrete policy version with handler and metadata."""

    policy_id: str
    version: str
    handler: PolicyHandler
    metadata: Optional[ModelMetadata] = None
    created_at: float = field(default_factory=time.time)


@dataclass
class ShadowDeployment:
    """State container for a shadow deployment."""

    policy_id: str
    primary_version: PolicyVersion
    shadow_version: PolicyVersion
    traffic_ratio: float = 0.1
    active: bool = True
    metrics: List[Dict[str, float]] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    started_at: float = field(default_factory=time.time)

    def record_metrics(self, metrics: Mapping[str, float]) -> None:
        """Append a copy of ``metrics`` with every value coerced via ``float()``.

        ``ValueError``/``TypeError`` from ``float()`` propagate for non-numeric values.
        """
        self.metrics.append({k: float(v) for k, v in metrics.items()})

    def summarize(self) -> Dict[str, float]:
        """Return ``{f"{key}_avg": mean}`` over all recorded metric dicts.

        Keys are taken from the first recorded dict only: a key missing in a later dict counts as
        0.0 in the mean, and keys absent from the first dict are ignored. Returns ``{}`` when
        nothing was recorded.
        """
        if not self.metrics:
            return {}
        keys = self.metrics[0].keys()
        summary: Dict[str, float] = {}
        for key in keys:
            values = [m.get(key, 0.0) for m in self.metrics]
            summary[f"{key}_avg"] = float(sum(values) / max(len(values), 1))
        return summary


@dataclass(frozen=True)
class RollbackPlan:
    """Rollback plan for a policy deployment."""

    policy_id: str
    from_version: PolicyVersion
    to_version: PolicyVersion
    reason: str
    created_at: float = field(default_factory=time.time)


def _record_shadow_outcome(
    shadow: ShadowDeployment, future: concurrent.futures.Future[object]
) -> None:
    """Append the shadow call's exception, if any, to ``shadow.errors``."""
    exc = future.exception()
    if exc is not None:
        shadow.errors.append(f"{type(exc).__name__}: {exc}")


class PolicyDeploymentManager:
    """Manage policy activation, shadow deployment, and rollback."""

    def __init__(self, *, safe_mode_handler: PolicyHandler | None = None) -> None:
        self._versions: Dict[str, Dict[str, PolicyVersion]] = {}
        self._active: Dict[str, PolicyVersion] = {}
        self._shadow: Dict[str, ShadowDeployment] = {}
        self.rollback_history: List[RollbackPlan] = []
        self._safe_mode_handler = safe_mode_handler or self._default_safe_mode_handler

    @staticmethod
    def _default_safe_mode_handler(*args: Any, **kwargs: Any) -> Dict[str, object]:
        return {
            "action": "hold",
            "safe_mode": True,
            "reason": "policy_fallback",
        }

    def register_policy(
        self,
        policy_id: str,
        version: str,
        handler: PolicyHandler,
        *,
        metadata: Optional[ModelMetadata] = None,
    ) -> PolicyVersion:
        """Register ``handler`` as ``(policy_id, version)`` and return its :class:`PolicyVersion`.

        Idempotent on ``(policy_id, version)``: if already registered, the existing entry is
        returned and the new ``handler``/``metadata`` are discarded without error. The first version
        registered for a ``policy_id`` becomes active.
        """
        version_map = self._versions.setdefault(policy_id, {})
        if version in version_map:
            return version_map[version]
        policy_version = PolicyVersion(
            policy_id=policy_id,
            version=version,
            handler=handler,
            metadata=metadata,
        )
        version_map[version] = policy_version
        if policy_id not in self._active:
            self._active[policy_id] = policy_version
        return policy_version

    def activate_policy(self, policy_id: str, version: str) -> PolicyVersion:
        """Make the registered ``version`` of ``policy_id`` active and return it.

        Raises:
            KeyError: if ``policy_id`` or ``version`` is not registered.
        """
        policy_version = self._versions[policy_id][version]
        self._active[policy_id] = policy_version
        return policy_version

    def get_active_policy(self, policy_id: str) -> PolicyVersion:
        """Return the active version of ``policy_id``; ``KeyError`` if none is registered."""
        return self._active[policy_id]

    def start_shadow(
        self,
        policy_id: str,
        shadow_version: str,
        *,
        traffic_ratio: float = 0.1,
    ) -> ShadowDeployment:
        """Start, or replace, a shadow of ``shadow_version`` against the active version.

        ``traffic_ratio`` is the sampled fraction of primary calls mirrored to the shadow.

        Raises:
            ValueError: if ``traffic_ratio`` is not a finite number in ``[0, 1]``.
            KeyError: if ``policy_id`` has no active version or ``shadow_version`` is not
                registered.
        """
        if not 0.0 <= traffic_ratio <= 1.0:  # also rejects NaN
            raise ValueError(f"traffic_ratio must be in [0, 1], got {traffic_ratio!r}")
        primary = self._active[policy_id]
        shadow = self._versions[policy_id][shadow_version]
        deployment = ShadowDeployment(
            policy_id=policy_id,
            primary_version=primary,
            shadow_version=shadow,
            traffic_ratio=traffic_ratio,
        )
        self._shadow[policy_id] = deployment
        return deployment

    def stop_shadow(self, policy_id: str) -> None:
        """Mark the shadow deployment of ``policy_id`` inactive; no-op if none exists."""
        if policy_id in self._shadow:
            self._shadow[policy_id].active = False

    def shadow_infer(
        self,
        policy_id: str,
        *args: Any,
        timeout: float | None = 0.3,
        fallback_handler: PolicyHandler | None = None,
        **kwargs: Any,
    ) -> Any:
        """Call the active handler of ``policy_id`` with fallback on any error or timeout.

        With ``timeout > 0`` (seconds) the handler runs in a single-worker thread pool; ``None`` or
        ``<= 0`` calls it inline without a limit. Any exception from the primary handler, including
        the timeout, is swallowed and the result of ``fallback_handler`` (default: the safe-mode
        handler, returning ``{"action": "hold", "safe_mode": True, "reason": "policy_fallback"}``)
        is returned instead; exceptions from the fallback propagate.

        On timeout the call returns the fallback after ``timeout`` seconds; the worker thread is
        not interrupted (Python cannot kill it) but is no longer waited on. When an active shadow
        is sampled (``random.random() <= traffic_ratio``) the shadow version's handler is submitted
        to a background thread with the same arguments; its result is discarded and any
        exception it raises is appended to :attr:`ShadowDeployment.errors`, never propagated.

        Raises:
            KeyError: if ``policy_id`` has no active version (raised before the fallback ``try``).
        """
        primary = self._active[policy_id]
        handler = primary.handler
        if timeout is None or timeout <= 0:
            timeout = None
        try:
            if timeout is None:
                result = handler(*args, **kwargs)
            else:
                # No `with` block: its __exit__ is shutdown(wait=True), which would block on a
                # hung handler for its full duration and turn the timeout into a no-op.
                executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
                try:
                    future = executor.submit(handler, *args, **kwargs)
                    try:
                        result = future.result(timeout=timeout)
                    except concurrent.futures.TimeoutError as exc:
                        future.cancel()
                        raise TimeoutError(f"policy_infer exceeded {timeout:.3f}s timeout") from exc
                finally:
                    executor.shutdown(wait=False, cancel_futures=True)
        except Exception:
            safe_handler = fallback_handler or self._safe_mode_handler
            return safe_handler(*args, **kwargs)
        shadow = self._shadow.get(policy_id)
        if shadow and shadow.active and random.random() <= shadow.traffic_ratio:
            # Shadow traffic must never change or delay the primary answer, and its failures
            # must not vanish: the shadow runs off the request path and whatever it raises is
            # captured by its future and recorded on the deployment.
            shadow_executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
            shadow_future = shadow_executor.submit(shadow.shadow_version.handler, *args, **kwargs)
            shadow_future.add_done_callback(lambda fut: _record_shadow_outcome(shadow, fut))
            shadow_executor.shutdown(wait=False)
        return result

    def create_rollback_plan(self, policy_id: str, reason: str) -> RollbackPlan:
        """Build, without applying, a plan to roll ``policy_id`` back.

        The target is the registered version with the second-largest ``created_at``, independent of
        which version is active, so ``to_version`` can equal ``from_version``.

        Raises:
            KeyError: if ``policy_id`` has no active version.
            ValueError: if fewer than two versions are registered.
        """
        current = self._active[policy_id]
        versions = list(self._versions[policy_id].values())
        if len(versions) < 2:
            raise ValueError("No previous policy version available for rollback")
        previous = sorted(versions, key=lambda v: v.created_at)[-2]
        return RollbackPlan(
            policy_id=policy_id,
            from_version=current,
            to_version=previous,
            reason=reason,
        )

    def execute_rollback(self, plan: RollbackPlan) -> PolicyVersion:
        """Append ``plan`` to ``rollback_history``, then activate ``plan.to_version``.

        The plan stays in history even if activation raises ``KeyError``.
        """
        self.rollback_history.append(plan)
        return self.activate_policy(plan.policy_id, plan.to_version.version)
