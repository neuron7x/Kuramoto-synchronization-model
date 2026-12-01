"""Closed-form checks for the optional JAX Kuramoto integrator."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import numpy as np
import numpy.typing as npt
import pytest

from core.kuramoto import jax_engine
from core.kuramoto.config import KuramotoConfig
from core.kuramoto.engine import KuramotoResult

_F64 = npt.NDArray[np.float64]


@contextmanager
def _jax_cpu_double_precision() -> Iterator[None]:
    """Use a CPU device and scoped float64, leaving the rest of the suite alone."""
    import jax

    enable_x64 = getattr(jax, "enable_x64", None)
    if enable_x64 is None:
        enable_x64 = getattr(jax.experimental, "enable_x64")
    with enable_x64(True), jax.default_device(jax.devices("cpu")[0]):
        yield


def _assert_two_oscillator_solution(
    result: KuramotoResult,
    initial: _F64,
    omega: float,
    edge_weight: float,
) -> None:
    """Compare to the exact solution for equally fast, symmetric oscillators."""
    time = np.arange(result.config.steps + 1) * result.config.dt
    mean = initial.mean() + omega * time
    delta_initial = initial[1] - initial[0]
    delta = 2.0 * np.arctan(np.tan(delta_initial / 2.0) * np.exp(-2.0 * edge_weight * time))
    expected = np.column_stack((mean - delta / 2.0, mean + delta / 2.0))

    np.testing.assert_array_equal(result.time, time)
    np.testing.assert_allclose(result.phases, expected, atol=3e-9, rtol=0.0)
    np.testing.assert_allclose(result.order_parameter, np.abs(np.cos(delta / 2.0)), atol=2e-9)
    assert np.all((result.order_parameter >= 0) & (result.order_parameter <= 1))


def test_jax_run_satisfies_two_oscillator_exact_solution() -> None:
    """Explicit edge weights produce contraction with conserved mean frequency."""
    initial = np.array([0.3, 2.2])
    config = KuramotoConfig(
        N=2,
        K=0.8,
        omega=np.array([0.2, 0.2]),
        dt=0.015,
        steps=16,
        theta0=initial,
        adjacency=np.array([[9.0, 0.25], [0.25, 3.0]]),
        adjacency_kind="normalized_topology",
    )
    if not jax_engine.JAX_AVAILABLE:
        with pytest.raises(RuntimeError, match="JAX is not installed"):
            jax_engine.JaxKuramotoEngine(config)
        return

    with _jax_cpu_double_precision():
        result = jax_engine.JaxKuramotoEngine(config).run()
    _assert_two_oscillator_solution(result, initial, omega=0.2, edge_weight=0.2)
    assert result.order_parameter[-1] > result.order_parameter[0]


def test_jax_batch_applies_seeded_initial_conditions_and_shared_frequencies() -> None:
    """For zero coupling all phases advance linearly with the shared seed's omega."""
    config = KuramotoConfig(N=2, K=0.0, dt=0.025, steps=9, seed=100)
    seeds = [13, 14, 13]
    if not jax_engine.JAX_AVAILABLE:
        with pytest.raises(RuntimeError, match="JAX is not installed"):
            jax_engine.JaxKuramotoEngine.batch(config, seeds)
        return

    with _jax_cpu_double_precision():
        results = jax_engine.JaxKuramotoEngine.batch(config, seeds)
        single = jax_engine.JaxKuramotoEngine(config).run()

    assert [item.config.seed for item in results] == seeds
    rng = np.random.default_rng(config.seed)
    omega = rng.standard_normal(2)
    dt_grid = np.arange(config.steps + 1) * config.dt
    initial = rng.uniform(0.0, 2 * np.pi, size=2)
    np.testing.assert_allclose(single.phases, initial + dt_grid[:, None] * omega, atol=1e-12)
    for result, seed in zip(results, seeds, strict=True):
        initial = np.random.default_rng(seed).uniform(0.0, 2 * np.pi, size=2)
        expected = initial + dt_grid[:, None] * omega
        np.testing.assert_allclose(result.phases, expected, atol=1e-12, rtol=0.0)
        np.testing.assert_allclose(
            result.order_parameter,
            np.abs(np.cos((expected[:, 1] - expected[:, 0]) / 2.0)),
            atol=1e-12,
        )
    np.testing.assert_array_equal(results[0].phases, results[2].phases)
    assert not np.array_equal(results[0].phases[0], results[1].phases[0])


def test_jax_batch_symmetric_topology_matches_exact_contraction() -> None:
    """Each batch member evolves independently with the same weighted topology."""
    config = KuramotoConfig(
        N=2,
        K=0.8,
        omega=np.array([0.2, 0.2]),
        dt=0.015,
        steps=16,
        adjacency=np.array([[0.0, 0.25], [0.25, 0.0]]),
        adjacency_kind="normalized_topology",
    )
    seeds = [13, 25]
    if not jax_engine.JAX_AVAILABLE:
        with pytest.raises(RuntimeError, match="JAX is not installed"):
            jax_engine.JaxKuramotoEngine.batch(config, seeds)
        return

    with _jax_cpu_double_precision():
        results = jax_engine.JaxKuramotoEngine.batch(config, seeds)
    for result, seed in zip(results, seeds, strict=True):
        initial = np.random.default_rng(seed).uniform(0.0, 2 * np.pi, size=2)
        # Exact tangent formula uses the lift with δ in (-π, π).
        assert abs(initial[1] - initial[0]) < np.pi
        _assert_two_oscillator_solution(result, initial, omega=0.2, edge_weight=0.2)


def test_jax_reports_absence_without_producing_a_placeholder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unavailable acceleration fails closed for both public entry points."""
    monkeypatch.setattr(jax_engine, "JAX_AVAILABLE", False)
    config = KuramotoConfig(N=2, steps=1)
    with pytest.raises(RuntimeError, match="JAX is not installed"):
        jax_engine.JaxKuramotoEngine(config)
    with pytest.raises(RuntimeError, match="JAX is not installed"):
        jax_engine.JaxKuramotoEngine.batch(config, [0])
