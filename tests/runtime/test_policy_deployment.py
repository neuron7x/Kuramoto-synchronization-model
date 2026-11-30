# SPDX-License-Identifier: MIT
"""Contract tests for runtime.policy_deployment.shadow_infer."""

from __future__ import annotations

import time

import pytest

from runtime import policy_deployment as pd


def _wait_until(predicate, timeout: float = 2.0) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "shadow outcome never arrived"
        time.sleep(0.005)


def _manager() -> pd.PolicyDeploymentManager:
    manager = pd.PolicyDeploymentManager()
    manager.register_policy("p", "v1", lambda x: {"action": "buy", "x": x})
    return manager


def test_sampled_shadow_runs_shadow_handler_and_keeps_primary_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The shadow path used to call a non-existent ``shadow.handler`` (AttributeError)."""
    manager = _manager()
    seen: list[int] = []
    manager.register_policy("p", "v2", lambda x: seen.append(x) or {"action": "sell"})
    manager.start_shadow("p", "v2", traffic_ratio=1.0)
    monkeypatch.setattr(pd.random, "random", lambda: 0.0)
    assert manager.shadow_infer("p", 7, timeout=None) == {"action": "buy", "x": 7}
    _wait_until(lambda: seen == [7])


def test_shadow_failure_is_recorded_not_raised_and_not_silent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manager = _manager()

    def broken(_x: int) -> dict[str, str]:
        raise RuntimeError("shadow down")

    manager.register_policy("p", "v2", broken)
    deployment = manager.start_shadow("p", "v2", traffic_ratio=1.0)
    monkeypatch.setattr(pd.random, "random", lambda: 0.0)
    assert manager.shadow_infer("p", 1, timeout=None)["action"] == "buy"
    _wait_until(lambda: deployment.errors == ["RuntimeError: shadow down"])


def test_timeout_returns_fallback_without_waiting_for_the_hung_handler() -> None:
    """The executor ``with`` block used to wait for the handler, voiding the timeout."""
    manager = pd.PolicyDeploymentManager()
    manager.register_policy("slow", "v1", lambda: time.sleep(1.5) or {"action": "late"})
    start = time.perf_counter()
    result = manager.shadow_infer("slow", timeout=0.05)
    elapsed = time.perf_counter() - start
    assert result["safe_mode"] is True
    assert elapsed < 1.0, elapsed


@pytest.mark.parametrize("ratio", [-0.1, 1.5, float("nan")])
def test_shadow_traffic_ratio_outside_unit_interval_is_refused(ratio: float) -> None:
    manager = _manager()
    manager.register_policy("p", "v2", lambda x: x)
    with pytest.raises(ValueError):
        manager.start_shadow("p", "v2", traffic_ratio=ratio)
