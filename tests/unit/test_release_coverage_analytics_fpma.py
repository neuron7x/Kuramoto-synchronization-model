# Copyright (c) 2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Numerical and persistence contracts for the local FPM-A adapters."""

from __future__ import annotations

import json
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd
import pytest

from analytics.fpma.src.adapters.local import (
    FilePersistence,
    InMemoryPersistence,
    LocalOptimizer,
    LocalRiskModel,
    LocalSum,
)


def test_local_sum_preserves_sign() -> None:
    assert LocalSum().sum(-7, 4) == -3


def test_sample_covariance_and_shrinkage_keep_total_variance() -> None:
    returns = pd.DataFrame({"a": [1, -1, 1, -1], "b": [2, 2, -2, -2]})
    model = LocalRiskModel(shrinkage_target=0.25)
    expected_sample = np.diag([4 / 3, 16 / 3])

    np.testing.assert_allclose(model.compute_covariance(returns), expected_sample)
    shrunk = model.compute_covariance(returns, method="shrinkage")
    np.testing.assert_allclose(shrunk, np.diag([11 / 6, 29 / 6]))
    assert np.trace(shrunk) == pytest.approx(np.trace(expected_sample))

    fully_shrunk = LocalRiskModel(shrinkage_target=2).compute_covariance(
        returns, method="shrinkage"
    )
    np.testing.assert_allclose(fully_shrunk, np.eye(2) * (10 / 3))
    np.testing.assert_array_equal(
        model.compute_covariance(returns, method="unspecified"), expected_sample
    )


def test_shrinkage_does_not_turn_undefined_sample_variance_into_zero() -> None:
    # Pandas warns on a one-row covariance, which is correctly undefined.
    returns = pd.DataFrame({"a": [1.0], "b": [3.0]})
    with np.errstate(divide="ignore", invalid="ignore"):
        with pytest.warns(RuntimeWarning, match="Degrees of freedom"):
            covariance = LocalRiskModel().compute_covariance(returns, method="shrinkage")
    assert np.isnan(covariance).all()


def test_tail_risk_uses_weighted_returns_and_never_reports_negative_loss() -> None:
    weights = np.array([0.25, 0.75])
    returns = pd.DataFrame({"a": [-8.0, -4.0, 4.0, 8.0], "b": [0.0] * 4})
    model = LocalRiskModel()
    # Weighted return vector [-2, -1, 1, 2] has zero mean and pop. variance 2.5.
    assert model.compute_var(weights, returns, NormalDist().cdf(1)) == pytest.approx(np.sqrt(2.5))
    assert model.compute_cvar(weights, returns, 0.75) == pytest.approx(2.0)
    assert model.compute_var(weights, returns + 5.0) == 0.0
    assert model.compute_cvar(weights, returns + 5.0) == 0.0


def test_factor_decomposition_orders_variance_and_caps_factor_count() -> None:
    returns = pd.DataFrame({"a": [11, 9, 11, 9], "b": [22, 22, 18, 18]})
    model = LocalRiskModel()
    first = model.factor_decomposition(returns, n_factors=1)

    # The factor sign is arbitrary. The dominant axis and variance are not.
    np.testing.assert_allclose(np.abs(first["loadings"][:, 0]), [0.0, 1.0])
    np.testing.assert_allclose(first["eigenvalues"], [16 / 3])
    np.testing.assert_allclose(first["explained_variance_ratio"], [0.8])
    assert first["residual_variance_ratio"] == pytest.approx(0.2)

    full = model.factor_decomposition(returns, n_factors=5)
    assert full["n_factors"] == 2
    np.testing.assert_allclose(full["cumulative_explained_variance"], [0.8, 1.0])
    assert full["residual_variance_ratio"] == 0.0


def test_minimum_variance_respects_risk_and_recovers_from_singular_matrix() -> None:
    model = LocalOptimizer()
    expected_returns = np.array([0.1, 0.2])
    weights = model.mean_variance_optimize(expected_returns, np.diag([1.0, 4.0]))
    np.testing.assert_allclose(weights, [0.8, 0.2])
    assert weights @ np.diag([1.0, 4.0]) @ weights == pytest.approx(0.8)

    singular = model.mean_variance_optimize(expected_returns, np.ones((2, 2)))
    np.testing.assert_allclose(singular, [0.5, 0.5])
    long_only = model.mean_variance_optimize(
        expected_returns, np.array([[1.0, 2.0], [2.0, 9.0]]), {"long_only": True}
    )
    np.testing.assert_allclose(long_only, [1.0, 0.0])


@pytest.mark.parametrize("budget", [None, np.array([4.0, 4.0])])
def test_equal_risk_budget_equalizes_variance_contribution(budget: np.ndarray | None) -> None:
    covariance = np.diag([4.0, 1.0])
    weights = LocalOptimizer().risk_parity_optimize(covariance, budget)
    np.testing.assert_allclose(weights, [1 / 3, 2 / 3])
    np.testing.assert_allclose(weights * (covariance @ weights), [4 / 9, 4 / 9])


def test_zero_volatility_risk_parity_retains_a_finite_budget() -> None:
    weights = LocalOptimizer().risk_parity_optimize(np.zeros((2, 2)))
    np.testing.assert_allclose(weights, [0.5, 0.5])


def test_black_litterman_combines_equal_precision_prior_and_view() -> None:
    model = LocalOptimizer()
    covariance = np.diag([0.04, 0.09])
    weights = np.array([0.6, 0.4])

    prior = model.black_litterman(weights, covariance, {}, np.array([]))
    np.testing.assert_allclose(prior, [0.06, 0.09])
    # The first prior variance is 0.05 × 0.04 = 0.002. Equal observation
    # variance averages its mean with the view. The independent asset stays put.
    posterior = model.black_litterman(weights, covariance, {"0": 0.18}, np.array([0.002]))
    np.testing.assert_allclose(posterior, [0.12, 0.09])


@pytest.mark.parametrize("on_disk", [False, True], ids=["memory", "json"])
def test_portfolio_state_and_regimes_round_trip_without_cross_portfolio_leak(
    tmp_path: Path, on_disk: bool
) -> None:
    adapter = FilePersistence(tmp_path / "portfolios") if on_disk else InMemoryPersistence()
    assert adapter.load_portfolio_state("p") is None
    assert adapter.load_regime_history("p") == []

    state = {"weights": {"a": 0.25, "b": 0.75}, "metadata": {"revision": 3}}
    history = [{"regime": "calm"}, {"regime": "turbulent"}]
    adapter.save_portfolio_state("p", state["weights"], state["metadata"])
    adapter.save_regime_history("p", history)
    adapter.save_portfolio_state("q", {"x": 1.0})

    if on_disk:
        state_file = tmp_path / "portfolios" / "p_state.json"
        assert json.loads(state_file.read_text(encoding="utf-8")) == state
        adapter = FilePersistence(state_file.parent)  # read through a fresh instance

    assert adapter.load_portfolio_state("p") == state
    assert adapter.load_portfolio_state("q") == {"weights": {"x": 1.0}, "metadata": {}}
    assert adapter.load_regime_history("p") == history
    assert adapter.load_regime_history("q") == []
