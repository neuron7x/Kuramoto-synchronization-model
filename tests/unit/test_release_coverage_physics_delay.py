"""Synthetic timing contracts for propagation-delay estimation."""

from __future__ import annotations

from typing import Any

import numpy as np
import numpy.typing as npt
import pytest

from core.kuramoto.contracts import CouplingMatrix, PhaseMatrix
from core.kuramoto.delay_estimator import (
    DelayEstimationConfig,
    estimate_delays,
    joint_row_delay,
    profile_likelihood_delay,
    xcorr_delay,
)

_F64 = npt.NDArray[np.float64]


@pytest.mark.parametrize(
    ("changes", "parameter"),
    [
        ({"max_lag": -1}, "max_lag"),
        ({"n_candidates": 0}, "n_candidates"),
        ({"dt": 0.0}, "dt"),
        ({"n_passes": 0}, "n_passes"),
        ({"method": "unregistered"}, "method"),
    ],
)
def test_delay_config_rejects_invalid_search_parameters(
    changes: dict[str, Any], parameter: str
) -> None:
    """Invalid lag ranges, timing, and solver names fail before estimation."""
    with pytest.raises(ValueError, match=parameter):
        DelayEstimationConfig(**changes)


def test_cross_correlation_recovers_shift_and_respects_edge_mask() -> None:
    """Positive cross-correlation lag means that the source leads the target."""
    lag = 3
    rng = np.random.default_rng(7)
    source = rng.uniform(0.2, 2.8, size=64)
    target = np.concatenate((np.zeros(lag), source[:-lag]))
    assert xcorr_delay(np.sin(target) + 4, np.sin(source) - 2, max_lag=6) == [lag]
    assert xcorr_delay(np.sin(source), np.sin(target), max_lag=6) == [-lag]
    with pytest.raises(ValueError, match="matching shapes"):
        xcorr_delay(source[:-1], target, max_lag=6)

    phases = PhaseMatrix(
        theta=np.column_stack((target, source, source)),
        timestamps=np.arange(source.size, dtype=float) * 0.125,
        asset_ids=("target", "source", "uncoupled"),
        extraction_method="hilbert",
        frequency_band=(0.01, 3.0),
    )
    weights = np.zeros((3, 3))
    weights[0, 1] = 0.4
    coupling = CouplingMatrix(K=weights, asset_ids=phases.asset_ids, sparsity=5 / 6, method="scad")
    delays = estimate_delays(
        phases,
        coupling,
        DelayEstimationConfig(method="cross_correlation", max_lag=6, dt=0.125),
    )
    np.testing.assert_array_equal(delays.tau, [[0, 3, 0], [0, 0, 0], [0, 0, 0]])
    np.testing.assert_array_equal(delays.tau_seconds, [[0, 0.375, 0], [0, 0, 0], [0, 0, 0]])
    assert delays.method == "cross_correlation"


def test_profile_likelihood_distinguishes_signal_from_unidentifiable_design() -> None:
    """A planted perfect regression residual wins over other testable lags."""
    t = np.arange(80, dtype=float)
    dt, lag = 0.25, 3
    target = 0.4 * np.sin(0.47 * t) + 0.3 * np.cos(0.13 * t)
    velocity = np.gradient(target, dt)
    residual = velocity - np.median(velocity)
    # For the correct lag the source term represents the measured velocity
    # deviation up to a known factor. Other alignments break the identity.
    source = np.zeros_like(target)
    source[:-lag] = target[lag:] + np.arcsin(0.4 * residual[lag:])
    theta = np.column_stack((target, source))
    candidates = [-4, 0, 1, 2, 3, 4, len(t) - 1, len(t)]
    assert profile_likelihood_delay(theta, 0, 1, candidates, dt) == lag
    assert profile_likelihood_delay(np.zeros_like(theta), 0, 1, candidates, dt) == 0


def _planted_dense_lags(seed: int) -> tuple[_F64, npt.NDArray[np.int64]]:
    """Integrate one Euler receiver driven by eight independent source phases."""
    theta = np.random.default_rng(seed).uniform(0, 2 * np.pi, size=(256, 9))
    lags = np.arange(8) % 4
    gains = np.linspace(0.03, 0.07, num=8)
    for t in range(3, theta.shape[0] - 1):
        source = theta[t - lags, np.arange(1, 9)]
        theta[t + 1, 0] = theta[t, 0] + 0.13 + np.dot(gains, np.sin(source - theta[t, 0]))
    return np.mod(theta, 2 * np.pi), lags


@pytest.mark.parametrize("seed", [12, 34])
def test_dense_delay_solver_recovers_planted_lags(seed: int) -> None:
    """The search yields eight identifiable delays above its exhaustive grid cap."""
    theta, lags = _planted_dense_lags(seed)
    sources = list(range(1, 9))
    estimate = joint_row_delay(theta, i=0, active_js=sources, max_lag=3, n_passes=6)
    np.testing.assert_array_equal(estimate, lags)
    # Eight distinct regressors over a 256-bar trajectory, short truncation
    # cannot be presented as an empirical lag recovery.
    too_short = joint_row_delay(theta[:6], i=0, active_js=sources, max_lag=3)
    np.testing.assert_array_equal(too_short, np.zeros(8, dtype=int))
    assert joint_row_delay(theta, i=0, active_js=[], max_lag=3).size == 0
