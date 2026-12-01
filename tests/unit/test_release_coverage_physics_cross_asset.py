"""Offline verification of cross-asset phase signals and risk-parity accounting."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from core.cross_asset_kuramoto.engine import (
    compute_metrics,
    drawdown_series,
    result_from_dataframe,
    simulate_rp_strategy,
)
from core.cross_asset_kuramoto.invariants import CAKInvariantError
from core.cross_asset_kuramoto.signal import (
    as_metadata,
    build_panel,
    build_returns_panel,
    classify_regimes,
    compute_log_returns,
    extract_phase,
    kuramoto_order,
    load_asset_close,
)


def test_aligned_closes_respect_timezone_and_bounded_forward_fill(tmp_path: Path) -> None:
    """A one-business-day gap carries backwards prices only, never future prices."""
    (tmp_path / "btc_usdt_1d.csv").write_text(
        "timestamp,close\n2026-11-23,100\n2026-11-26,121\n2026-11-27,133.1\n",
        encoding="utf-8",
    )
    (tmp_path / "eth_usdt_1d.csv").write_text(
        "timestamp,close\n2026-11-23T01:00:00+01:00,200\n2026-11-24T01:00:00+01:00,220\n"
        "2026-11-25T01:00:00+01:00,231\n2026-11-26T01:00:00+01:00,242\n"
        "2026-11-27T01:00:00+01:00,266.2\n",
        encoding="utf-8",
    )
    dates = pd.to_datetime(["2026-11-23", "2026-11-24", "2026-11-26", "2026-11-27"], utc=True)
    panel = build_panel(("BTC", "ETH"), tmp_path, 1)
    assert panel.index.equals(dates)
    np.testing.assert_allclose(panel["BTC"], [100.0, 100.0, 121.0, 133.1])
    np.testing.assert_allclose(panel["ETH"], [200.0, 220.0, 242.0, 266.2])

    returns = build_returns_panel(("BTC", "ETH"), tmp_path, 1)
    pd.testing.assert_frame_equal(returns, compute_log_returns(panel))
    assert returns.index.equals(dates[1:])
    np.testing.assert_allclose(returns["BTC"], np.log([1.0, 1.21, 1.10]))
    np.testing.assert_allclose(returns["ETH"], np.log([1.10, 1.10, 1.10]))


def test_panel_rejects_unknown_missing_and_unalignable_assets(tmp_path: Path) -> None:
    """Invalid local inputs cannot yield a silently usable signal panel."""
    with pytest.raises(CAKInvariantError, match="not in cache_map"):
        load_asset_close("UNKNOWN", tmp_path)
    with pytest.raises(CAKInvariantError, match="data file missing for BTC"):
        load_asset_close("BTC", tmp_path)

    btc_path = tmp_path / "btc_usdt_1d.csv"
    eth_path = tmp_path / "eth_usdt_1d.csv"
    btc_path.write_text("timestamp,close\n2026-11-23,100\n", encoding="utf-8")
    eth_path.write_text("timestamp,close\n2026-11-27,220\n", encoding="utf-8")
    with pytest.raises(CAKInvariantError, match=r"empty panel after ffill\+dropna"):
        build_panel(("BTC", "ETH"), tmp_path, 1)


def test_hilbert_phases_distinguish_sync_and_antiphase() -> None:
    """A shared periodic input yields R=1 and opposite inputs yield R=0."""
    index = pd.date_range("2026-01-01", periods=33, freq="B", tz="UTC")
    waveform = np.sin(2.0 * np.pi * np.arange(index.size) / 8.0)
    returns = pd.DataFrame({"a": waveform, "b": 2.0 * waveform}, index=index)

    phases = extract_phase(returns, detrend_window=2)
    assert phases.iloc[0].isna().all()
    with pytest.raises(CAKInvariantError, match="non-finite phases"):
        kuramoto_order(phases, window=3)
    sync = kuramoto_order(phases.dropna(), window=3)
    assert sync.iloc[:2].isna().all()
    np.testing.assert_allclose(sync.dropna(), 1.0, atol=2e-15)

    opposite = extract_phase(returns.assign(b=-returns["b"]), detrend_window=2)
    anti = kuramoto_order(opposite.dropna(), window=3)
    np.testing.assert_allclose(anti.dropna(), 0.0, atol=2e-15)
    assert as_metadata(returns, sync) == {
        "n_bdays": 33,
        "first_ts": str(index[0]),
        "last_ts": str(index[-1]),
        "r_first_ts": str(index[3]),
        "r_last_ts": str(index[-1]),
        "r_min": pytest.approx(1.0),
        "r_max": pytest.approx(1.0),
        "r_mean": pytest.approx(1.0),
    }

    with pytest.raises(CAKInvariantError, match="insufficient detrended data for a"):
        extract_phase(returns.iloc[:11], detrend_window=2)


def test_regime_quantiles_use_training_samples_only() -> None:
    """Changing the holdout cannot move either fitted threshold."""
    calibration = np.arange(50, dtype=float) / 100.0
    holdout = np.tile([0.02, 0.25, 0.70, 0.90, 1.0], 10)
    values = pd.Series(np.concatenate(([np.nan], calibration, holdout)))
    regimes = classify_regimes(values, train_frac=0.5, q_low=0.25, q_high=0.75)
    regimes_perturbed = classify_regimes(
        values.where(values.index <= len(calibration), 1.0),
        train_frac=0.5,
        q_low=0.25,
        q_high=0.75,
    )

    assert regimes.attrs == {"q33": pytest.approx(0.1225), "q66": pytest.approx(0.3675)}
    assert regimes_perturbed.attrs == regimes.attrs
    assert regimes.iloc[0] == "unknown"
    assert regimes.iloc[-5:].tolist() == [
        "low_sync",
        "mid_sync",
        "high_sync",
        "high_sync",
        "high_sync",
    ]
    pd.testing.assert_series_equal(regimes.iloc[:51], regimes_perturbed.iloc[:51])

    with pytest.raises(CAKInvariantError, match="R series is empty"):
        classify_regimes(values.iloc[:1], train_frac=1.0, q_low=0.25, q_high=0.75)
    with pytest.raises(CAKInvariantError, match="train split 10 too small"):
        classify_regimes(values.iloc[:11], train_frac=1.0, q_low=0.25, q_high=0.75)


def test_risk_parity_costs_use_lagged_exposure_and_clipped_returns() -> None:
    """A book with two-to-one lagged vol ratio has explicit entry and exit costs."""
    index = pd.date_range("2026-01-01", periods=5, freq="B", tz="UTC")
    returns = pd.DataFrame(
        {"a": [0.0, -0.01, 0.01, 0.10, 0.14], "b": [0.0, -0.02, 0.02, -0.10, -0.13]},
        index=index,
    )
    regimes = pd.Series(["risk_on", "risk_on", "risk_on", "unknown", "risk_on"], index=index)

    def simulate(sample: pd.DataFrame, labels: pd.Series, cost_bps: float) -> pd.DataFrame:
        return simulate_rp_strategy(
            sample,
            labels,
            regime_buckets={"risk_on": ("a", "b", "unavailable")},
            vol_window=2,
            vol_target=0.5,
            vol_cap=0.6,
            cost_bps=cost_bps,
            return_clip_abs=0.03,
            bars_per_year=4,
        )

    # The same price path is run with and without costs as a negative control.
    out = simulate(returns, regimes, cost_bps=10.0)
    free = simulate(returns, regimes, cost_bps=0.0)
    assert out.index.equals(index[1:])
    assert out["regime"].tolist() == ["risk_on", "risk_on", "risk_on", "unknown"]
    np.testing.assert_allclose(out["leverage"], [0, 0, 0.6, 0])
    np.testing.assert_allclose(out["turnover"], [0, 0, 0.6, 0.6])
    np.testing.assert_allclose(out["gross_ret"], [0, 0, 0.006, 0])
    np.testing.assert_allclose(out["net_ret"], [0, 0, 0.0054, -0.0006])
    np.testing.assert_allclose(free["net_ret"] - out["net_ret"], [0, 0, 0.0006, 0.0006])

    result = result_from_dataframe(out)
    assert result.regime == tuple(out["regime"])
    assert result.index_iso == tuple(ts.isoformat() for ts in index[1:])
    assert result.net_ret == pytest.approx([0, 0, 0.0054, -0.0006])
    with pytest.raises(CAKInvariantError, match="empty strategy window"):
        simulate(returns.iloc[:1], regimes.iloc[:1], cost_bps=10.0)


def test_net_metrics_follow_log_equity_and_observed_losses() -> None:
    """A price multiplier [1.2, 1.08, 0.864, 1.296] gives a 28% drawdown."""
    values = pd.Series(np.log([1.2, 0.9, 0.8, 1.5]))
    perf = compute_metrics(values, bars_per_year=4)
    ann_return = float(np.log(1.296))
    assert perf["n_days"] == 4
    assert perf["ann_return"] == pytest.approx(ann_return)
    assert perf["ann_vol"] == pytest.approx(float(values.std()) * 2)
    assert perf["sharpe"] == pytest.approx(ann_return / (float(values.std()) * 2))
    assert perf["sortino"] == pytest.approx(ann_return / (np.sqrt(2) * np.log(0.9 / 0.8)))
    assert perf["max_drawdown"] == pytest.approx(-0.28)
    assert perf["calmar"] == pytest.approx(ann_return / 0.28)
    assert perf["hit_rate"] == 0.5
    assert perf["total_log_return"] == pytest.approx(ann_return)
    assert perf["total_multiplier"] == pytest.approx(1.296)
    np.testing.assert_allclose(drawdown_series(values), [0, -0.1, -0.28, 0])
    assert compute_metrics(pd.Series([np.nan]), bars_per_year=4) == {}
    no_losses = compute_metrics(pd.Series([0.01, 0.01, np.nan]), bars_per_year=4)
    assert np.isnan(no_losses["sharpe"])
    assert np.isnan(no_losses["sortino"])
    assert np.isnan(no_losses["calmar"])
