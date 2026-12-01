"""Hurst lag-variance contracts across FFT and optional execution backends."""

from __future__ import annotations

import numpy as np
import numpy.typing as npt
import pytest

from core.indicators import hurst


def test_hurst_fft_matches_direct_lag_variance_and_log_slope() -> None:
    """The production FFT regime preserves both lag statistics and their slope."""
    time = np.arange(262_144, dtype=float)
    signal = np.sin(0.15 * time) + 0.3 * np.cos(0.71 * time)
    lags = np.arange(2, 17, dtype=int)
    direct = np.array([np.std(signal[lag:] - signal[:-lag]) for lag in lags])
    expected_slope, _intercept = np.polyfit(np.log(lags), np.log(direct), 1)
    assert 0.2 < expected_slope < 0.8
    observed_tau = np.empty(len(lags))

    value = hurst.hurst_exponent(
        signal,
        min_lag=2,
        max_lag=16,
        backend="numpy",
        tau_buffer=observed_tau,
    )
    np.testing.assert_allclose(observed_tau, direct, rtol=2e-12, atol=2e-12)
    assert value == pytest.approx(expected_slope, abs=2e-12)


def test_hurst_unavailable_gpu_declares_numpy_and_preserves_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GPU absence is observable through the feature metadata."""
    monkeypatch.setattr(hurst, "_cuda_available", lambda: False)
    monkeypatch.setattr(hurst, "_numba_available", lambda: False)
    rng = np.random.default_rng(13)
    series = np.cumsum(rng.normal(size=200))
    params = {"min_lag": 2, "max_lag": 8}

    result = hurst.HurstFeature(backend="gpu", **params).transform(series)
    expected = hurst.hurst_exponent(series, backend="numpy", **params)
    assert result.value == pytest.approx(expected)
    assert result.metadata["backend_requested"] == "gpu"
    assert result.metadata["backend"] == "numpy"


def test_hurst_backend_exception_recomputes_a_clean_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed accelerator may have dirtied the output buffer before failing."""
    calls: list[int] = []

    def broken_accelerator(
        series: npt.NDArray[np.float64],
        _lags: npt.NDArray[np.int32],
        out: npt.NDArray[np.float64],
    ) -> None:
        calls.append(len(series))
        out.fill(np.nan)
        raise RuntimeError("injected accelerator failure")

    monkeypatch.setattr(hurst, "_numba_available", lambda: True)
    monkeypatch.setattr(hurst, "_compute_tau_numba", broken_accelerator)
    series = np.sin(np.arange(200, dtype=float) * 0.23)
    buffer = np.empty(7)
    observed = hurst.hurst_exponent(
        series, min_lag=2, max_lag=8, backend="numba", tau_buffer=buffer
    )
    reference = hurst.hurst_exponent(series, min_lag=2, max_lag=8, backend="numpy")
    assert calls == [len(series)]
    assert np.isfinite(buffer).all()
    assert observed == pytest.approx(reference)
