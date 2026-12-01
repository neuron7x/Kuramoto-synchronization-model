# Copyright (c) 2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Offline contracts for market data adapters and signal-to-backtest wiring."""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType, SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.engine import Result
from backtest.performance import compute_performance_metrics

_BACKTEST_DIR = Path(__file__).resolve().parents[2] / "backtest"


@pytest.fixture
def market_vendor(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    vendor = ModuleType("yfinance")

    def forbidden_download(*_args: object, **_kwargs: object) -> pd.DataFrame:
        raise AssertionError("Offline test attempted to query the market vendor")

    vendor.download = forbidden_download
    monkeypatch.setitem(sys.modules, "yfinance", vendor)
    return vendor


def _load_script(monkeypatch: pytest.MonkeyPatch, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        f"release_market_test_{name}", _BACKTEST_DIR / f"{name}.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def live(monkeypatch: pytest.MonkeyPatch, market_vendor: ModuleType) -> ModuleType:
    return _load_script(monkeypatch, "run_live_backtest")


@pytest.fixture
def walk(monkeypatch: pytest.MonkeyPatch, market_vendor: ModuleType) -> ModuleType:
    # These tests exercise only the numerical signal path. Reject plotting if
    # the tested path unexpectedly attempts to use the optional frontend.
    matplotlib = ModuleType("matplotlib")
    pyplot = ModuleType("matplotlib.pyplot")

    def choose_backend(backend: str) -> None:
        assert backend == "Agg"

    matplotlib.use = choose_backend
    matplotlib.pyplot = pyplot
    monkeypatch.setitem(sys.modules, "matplotlib", matplotlib)
    monkeypatch.setitem(sys.modules, "matplotlib.pyplot", pyplot)
    return _load_script(monkeypatch, "walk_forward")


def test_daily_download_fallback_uses_ticker_specific_columns_and_drops_nan_rows(
    live: ModuleType, market_vendor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, str, str]] = []
    index = pd.date_range("2025-01-01", periods=3)

    def download(ticker: str, *, period: str, interval: str, progress: bool) -> pd.DataFrame:
        assert progress is False
        calls.append((ticker, period, interval))
        if interval == "1h":
            return pd.DataFrame()
        data = pd.DataFrame([[100, 200], [np.nan, 201], [102, 202]], index=index)
        data.columns = pd.MultiIndex.from_tuples([("Close", "X"), ("Close", "Y")])
        return data

    monkeypatch.setattr(market_vendor, "download", download)
    prices = live._download("X")
    np.testing.assert_array_equal(prices, [100.0, 102.0])
    assert prices.dtype == np.float64
    assert calls == [("X", "2y", "1h"), ("X", "5y", "1d")]


def test_no_market_data_never_constructs_the_trading_model(
    live: ModuleType, market_vendor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(market_vendor, "download", lambda *_args, **_kwargs: pd.DataFrame())

    def forbidden_model() -> None:
        pytest.fail("Missing data reached market analysis")

    monkeypatch.setattr(live, "GeoSyncCompositeEngine", forbidden_model)
    assert live._download("X") is None
    live._run_one("X")


def _snapshot(phase: str, synchrony: float, confidence: float) -> SimpleNamespace:
    return SimpleNamespace(
        phase=SimpleNamespace(value=phase), kuramoto_R=synchrony, confidence=confidence
    )


def test_live_signal_has_past_only_windows_and_fails_flat_on_analyzer_error(
    live: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live, "WINDOW", 3)
    snapshots: list[SimpleNamespace | Exception] = [
        _snapshot("emergent", 0.90, 0.80),
        _snapshot("emergent", 0.55, 0.80),
        _snapshot("chaotic", 0.95, 0.80),
        _snapshot("emergent", 0.95, 0.30),
        _snapshot("emergent", 0.95, 0.80),
        ValueError("invalid analysis"),
        _snapshot("post_emergent", 0.55, 0.80),
        _snapshot("emergent", 0.30, 0.80),
    ]
    prices = np.arange(100.0, 111.0)

    class Analyzer:
        def __init__(self) -> None:
            self.windows = 0
            self.clear_count = 0

        def _clear_history(self) -> None:
            self.clear_count += 1

        def analyze_market(self, df: pd.DataFrame) -> SimpleNamespace:
            i = self.windows
            assert self.clear_count == i + 1
            np.testing.assert_array_equal(df["close"], prices[i : i + 3])
            np.testing.assert_array_equal(df["volume"], [1000, 1000, 1000])
            assert df.index.freq == pd.offsets.Hour()
            self.windows += 1
            snapshot = snapshots[i]
            if isinstance(snapshot, Exception):
                raise snapshot
            return snapshot

    engine = Analyzer()
    signals = live._make_signal_fn(engine)(prices)
    assert engine.windows == engine.clear_count == len(snapshots)
    np.testing.assert_array_equal(signals, [0, 0, 0, 1, 1, 0, 0, 1, 0, 0, 0])


def test_live_run_passes_capital_and_strategy_and_exports_only_its_equity(
    live: ModuleType,
    market_vendor: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    prices = np.linspace(100, 150, 13)
    monkeypatch.setattr(
        market_vendor,
        "download",
        lambda *_args, **_kwargs: pd.DataFrame(
            {"Close": prices}, index=pd.date_range("2025-01-01", periods=len(prices))
        ),
    )
    monkeypatch.setattr(live, "__file__", str(tmp_path / "run_live_backtest.py"))
    equity = 100_000 + np.cumsum(np.array([0, 100, -50, 10, 10, -20] * 2 + [90]))
    performance = compute_performance_metrics(equity_curve=equity, initial_capital=100_000)

    class Backtest:
        def run(
            self,
            market_prices: np.ndarray,
            signals: Callable[[np.ndarray], np.ndarray],
            *,
            initial_capital: float,
            strategy_name: str,
        ) -> Result:
            np.testing.assert_array_equal(market_prices, prices)
            np.testing.assert_array_equal(signals(prices), np.zeros_like(prices))
            assert initial_capital == 100_000
            assert strategy_name == "geosync_a_b"
            return Result(
                pnl=equity[-1] - initial_capital,
                max_dd=0.03,
                trades=2,
                commission_cost=4.25,
                equity_curve=equity,
                performance=performance,
            )

    monkeypatch.setattr(live, "EventDrivenBacktestEngine", Backtest)
    live._run_one("A-B=")

    output = tmp_path / "output" / "equity_curve_AB.csv"
    np.testing.assert_array_equal(pd.read_csv(output, index_col=0).iloc[:, 0], equity)
    printed = capsys.readouterr().out
    assert "P&L:          $190.00" in printed
    assert "Commission:   $4.25" in printed
    changes = equity[1:] / equity[:-1] - 1
    expected_sharpe = np.mean(changes) / np.std(changes, ddof=1) * np.sqrt(252)
    assert f"Annualized Sharpe: {expected_sharpe:.3f}" in printed


def test_walk_forward_detrends_prior_prices_and_marks_warmup(
    walk: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    prices = np.arange(100.0, 124.0)
    prices[1] += 3
    monkeypatch.setattr(walk, "SIGNAL_WINDOW", 3)
    synchrony = np.full(len(prices), 0.9)
    synchrony[3] = 0.6
    synchrony[6] = 0.2
    monkeypatch.setattr(walk, "compute_kuramoto_r", lambda _prices: synchrony)
    seen: list[np.ndarray] = []

    class PSD:
        def __init__(self, *, fs: float, bootstrap_n: int) -> None:
            assert fs == 1.0 and bootstrap_n == 0

        def compute(self, detrended: np.ndarray) -> SimpleNamespace:
            seen.append(detrended.copy())
            first = [(0.55, True), (2.0, True), (99.0, False), (2.0, True)]
            value, valid = first[len(seen) - 1] if len(seen) <= len(first) else (1.0, True)
            return SimpleNamespace(value=value, is_valid=valid)

    monkeypatch.setattr(walk, "PSDGammaEstimator", PSD)
    gamma, returned_r, risk, momentum, regimes = walk.compute_signals(prices)

    np.testing.assert_array_equal(seen[0], [0, 3, 0])
    np.testing.assert_array_equal(seen[1], [0, -1.5, 0])
    assert np.isnan(gamma[:3]).all() and np.isnan(risk[:3]).all()
    np.testing.assert_array_equal(returned_r, synchrony)
    assert regimes[:7] == [
        "UNKNOWN",
        "UNKNOWN",
        "UNKNOWN",
        "METASTABLE",
        "CRITICAL",
        "COHERENT",
        "DECOHERENT",
    ]
    np.testing.assert_allclose(risk[3:7], [0.55, 0, 1, 0])
    assert gamma[5] == 1.0  # invalid PSD estimate
    assert momentum[19] == 0.0
    assert momentum[22] == pytest.approx(np.log(prices[22] / prices[2]))


def test_walk_forward_refuses_missing_prices(
    walk: ModuleType, market_vendor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(market_vendor, "download", lambda *_args, **_kwargs: pd.DataFrame())
    assert walk.run_walk_forward("X") is None
