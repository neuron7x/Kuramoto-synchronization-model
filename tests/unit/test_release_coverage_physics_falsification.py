"""Deterministic checks of synchronization nulls and counterfactual perturbations."""

from __future__ import annotations

import math
from collections.abc import Callable

import numpy as np
import numpy.typing as npt
import pytest

from core.kuramoto.contracts import (
    CouplingMatrix,
    DelayMatrix,
    FrustrationMatrix,
    NetworkState,
    PhaseMatrix,
)
from core.kuramoto.falsification import (
    SurrogateResult,
    counterfactual_hub_removal,
    counterfactual_zero_delays,
    counterfactual_zero_inhibition,
    iaaft_surrogate_test,
)

_F64 = npt.NDArray[np.float64]
_I64 = npt.NDArray[np.int64]


def _phase_matrix(phase: _F64, dt: float) -> PhaseMatrix:
    """Construct a periodic phase witness with explicit sampling interval."""
    return PhaseMatrix(
        theta=np.mod(phase, 2 * np.pi),
        timestamps=np.arange(phase.shape[0], dtype=float) * dt,
        asset_ids=tuple(f"osc_{i}" for i in range(phase.shape[1])),
        extraction_method="hilbert",
        frequency_band=(0.01, 0.2),
    )


@pytest.mark.parametrize(("statistic", "expected"), [("max_R", 1.0), ("mean_R", 0.5)])
def test_surrogate_statistic_matches_coherent_and_cancelling_rows(
    statistic: str, expected: float
) -> None:
    """Half the rotating observations synchronize and half cancel exactly."""
    angle = np.arange(64) * (2 * np.pi / 16)
    phase_offset = np.tile([0.0, np.pi], 32)
    phases = _phase_matrix(np.column_stack((angle, angle + phase_offset)), dt=1.0)
    result = iaaft_surrogate_test(phases, n_surrogates=6, statistic=statistic, seed=21)
    repeated = iaaft_surrogate_test(phases, n_surrogates=6, statistic=statistic, seed=21)

    assert result.name == "iaaft_surrogate"
    assert result.observed == pytest.approx(expected)
    assert result.null_distribution.shape == (6,)
    assert np.all((result.null_distribution >= 0) & (result.null_distribution <= 1 + 1e-14))
    assert result.p_value == np.count_nonzero(result.null_distribution >= result.observed) / 6
    assert not result.null_distribution.flags.writeable
    np.testing.assert_array_equal(result.null_distribution, repeated.null_distribution)

    # Hold the sampler seed fixed and remove every synchronized row.
    anti = _phase_matrix(np.column_stack((angle, angle + np.pi)), dt=1.0)
    anti_result = iaaft_surrogate_test(anti, n_surrogates=6, statistic=statistic, seed=21)
    assert anti_result.observed == pytest.approx(0.0, abs=1e-14)
    assert anti_result.p_value == 1.0


def test_surrogate_rejects_unregistered_statistics() -> None:
    """The function has no implicit default for an invalid statistic."""
    phases = _phase_matrix(np.zeros((16, 2)), dt=1.0)
    with pytest.raises(ValueError, match="statistic must be"):
        iaaft_surrogate_test(phases, n_surrogates=2, statistic="mean_phase")


def _mean_order_for_state(state: NetworkState, coupling: _F64, delays: _I64) -> float:
    """Scalar Euler reference with explicitly indexed source histories."""
    n = state.N
    steps = state.phases.T
    dt = float(state.phases.timestamps[1] - state.phases.timestamps[0])
    history = [state.phases.theta[0].tolist()]
    for step in range(steps - 1):
        previous = history[-1]
        next_row = []
        for i in range(n):
            contributions = [
                float(coupling[i, j])
                * math.sin(
                    history[max(step - int(delays[i, j]), 0)][j]
                    - previous[i]
                    - float(state.frustration.alpha[i, j])
                )
                for j in range(n)
            ]
            increment = dt * (float(state.natural_frequencies[i]) + math.fsum(contributions))
            next_row.append(previous[i] + increment)
        history.append(next_row)
    return (
        math.fsum(
            math.hypot(math.fsum(map(math.cos, row)), math.fsum(map(math.sin, row))) / n
            for row in history
        )
        / steps
    )


@pytest.mark.parametrize(
    ("perturbation", "label"),
    [
        (lambda state: counterfactual_hub_removal(state, top_k=1), "cf_hub_removal"),
        (counterfactual_zero_inhibition, "cf_zero_inhibition"),
        (counterfactual_zero_delays, "cf_zero_delays"),
    ],
)
def test_counterfactual_applies_exactly_one_physical_intervention(
    perturbation: Callable[[NetworkState], SurrogateResult], label: str
) -> None:
    """Compare the ablation to an independent scalar SDDE and retain the input state."""
    dt = 0.2
    phases = _phase_matrix(np.tile([0.2, 1.1, 2.4], (6, 1)), dt)
    ids = phases.asset_ids
    coupling = np.array([[0.0, 0.5, -0.4], [0.1, 0.0, 0.0], [0.0, 0.2, 0.0]])
    delays = np.array([[0, 1, 0], [0, 0, 0], [0, 1, 0]])
    alpha = np.array([[0, 0.15, 0.0], [0, 0, 0.0], [0, -0.2, 0]])
    state = NetworkState(
        phases=phases,
        coupling=CouplingMatrix(K=coupling, asset_ids=ids, sparsity=1 / 3, method="scad"),
        delays=DelayMatrix(
            tau=delays,
            tau_seconds=dt * delays,
            asset_ids=ids,
            max_lag_tested=1,
            method="profile_likelihood",
        ),
        frustration=FrustrationMatrix(alpha=alpha, asset_ids=ids, method="circular_regression"),
        natural_frequencies=np.array([0.3, -0.1, 0.7]),
        noise_std=0.0,
    )
    changed_coupling = coupling.copy()
    changed_delays = delays.copy()
    if label == "cf_hub_removal":
        changed_coupling[0, :] = 0.0
        changed_coupling[:, 0] = 0.0
    elif label == "cf_zero_inhibition":
        changed_coupling[0, 2] = 0.0
    else:
        changed_delays.fill(0)
    observed = _mean_order_for_state(state, coupling, delays)
    ablated = _mean_order_for_state(state, changed_coupling, changed_delays)
    assert abs(ablated - observed) > 1e-4

    result = perturbation(state)
    assert result.name == label
    assert result.observed == pytest.approx(observed, abs=1e-13)
    np.testing.assert_allclose(result.null_distribution, [ablated], atol=1e-13, rtol=0.0)
    assert result.p_value == pytest.approx(ablated / observed)
    np.testing.assert_array_equal(state.coupling.K, coupling)
    np.testing.assert_array_equal(state.delays.tau, delays)
