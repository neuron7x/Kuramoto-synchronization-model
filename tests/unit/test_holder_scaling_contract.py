# Copyright (c) 2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Deterministic scaling and refusal witnesses for the wavelet estimators."""

from types import SimpleNamespace

import numpy as np
import pytest

from core.metrics import holder


def _install_wavelet(monkeypatch, wavedec):
    # Isolate the adapter so the injected coefficient scaling is exact.
    monkeypatch.setattr(holder, "_PYWT_AVAILABLE", True)
    monkeypatch.setattr(holder, "pywt", SimpleNamespace(wavedec=wavedec))


@pytest.mark.parametrize(("exponent", "expected"), [(0.25, 0.25), (0.75, 0.75), (-0.5, 0), (3, 2)])
def test_global_holder_recovers_known_energy_scaling(monkeypatch, exponent, expected):
    def wavedec(series, wavelet, *, level):
        np.testing.assert_array_equal(series, np.arange(128.0))
        assert (wavelet, level) == ("haar", 5)
        return [np.ones(1), *(np.full(4, 2 ** (-exponent * j)) for j in range(5))]

    _install_wavelet(monkeypatch, wavedec)
    data = (value for value in [np.nan, *np.arange(128.0), np.inf])
    assert holder.holder_exponent_wavelet(data, wavelet="haar", max_scale=4) == pytest.approx(
        expected
    )


def test_local_holder_estimates_each_window_at_its_center(monkeypatch):
    windows = []

    def wavedec(series, wavelet, *, level):
        assert (wavelet, level) == ("haar", 3)
        windows.append((series[0], series[-1]))
        gamma = 0.25 if series[0] < 16 else 0.75
        return [np.zeros(1), *(np.full(4, 2 ** (-gamma * j)) for j in range(3))]

    _install_wavelet(monkeypatch, wavedec)
    positions, estimates = holder.local_holder_spectrum(
        np.arange(64.0), wavelet="haar", level=3, window=32
    )
    assert windows == [(0, 31), (8, 39), (16, 47), (24, 55), (32, 63)]
    np.testing.assert_array_equal(positions, [16, 24, 32, 40, 48])
    np.testing.assert_allclose(estimates, [0.25, 0.25, 0.75, 0.75, 0.75])


def test_singularity_spectrum_matches_linear_structure_function(monkeypatch):
    def wavedec(series, wavelet, *, level):
        np.testing.assert_array_equal(series, np.arange(128.0))
        assert (wavelet, level) == ("haar", 5)
        return [np.zeros(1), *(np.array([0.0, -(2.0**-j), 2.0**-j]) for j in range(3))]

    _install_wavelet(monkeypatch, wavedec)
    data = [*np.arange(128.0), np.nan]
    h, dimension = holder.singularity_spectrum(data, wavelet="haar", q_range=(1, 3), n_q=3)
    assert len(h) > 0
    np.testing.assert_allclose(h, -1, atol=1e-12)
    np.testing.assert_allclose(dimension, 0, atol=1e-12)


def test_near_zero_moments_keep_their_sign():
    q = np.array([-1.0, -0.001, 0, 0.001, 1.0])
    np.testing.assert_array_equal(holder._clamp_q_values(q), [-1, -0.01, 0.01, 0.01, 1])
    np.testing.assert_array_equal(q, [-1, -0.001, 0, 0.001, 1])


@pytest.mark.parametrize(
    "estimator",
    [holder.holder_exponent_wavelet, holder.local_holder_spectrum, holder.singularity_spectrum],
)
def test_wavelet_estimators_require_backend_and_vector(monkeypatch, estimator):
    monkeypatch.setattr(holder, "_PYWT_AVAILABLE", False)
    with pytest.raises(RuntimeError, match="PyWavelets"):
        estimator([1.0, 2.0])

    _install_wavelet(monkeypatch, None)
    with pytest.raises(ValueError, match="1-D"):
        estimator(np.ones((32, 2)))


def test_short_samples_do_not_call_the_decomposition(monkeypatch):
    def unexpected_wavelet(*args, **kwargs):
        pytest.fail("insufficient samples reached the wavelet backend")

    _install_wavelet(monkeypatch, unexpected_wavelet)
    values = [1.0, 2.0, 3.0]
    assert holder.holder_exponent_wavelet(values) == 0.5
    positions, local = holder.local_holder_spectrum(values)
    np.testing.assert_array_equal(positions, [1])
    np.testing.assert_array_equal(local, [0.5])
    h, dimension = holder.singularity_spectrum(values)
    np.testing.assert_array_equal(h, [0.5])
    np.testing.assert_array_equal(dimension, [1])
    assert holder.multifractal_width(values) == 0.0


def test_empty_or_constant_detail_energies_do_not_establish_holder_scaling(monkeypatch):
    def wavedec(*args, **kwargs):
        return [np.zeros(1), np.zeros(0), np.zeros(4), np.ones(1), np.ones(4)]

    _install_wavelet(monkeypatch, wavedec)
    data = np.arange(128.0)
    assert holder.holder_exponent_wavelet(data, min_scale=1) == 0.5
    h, dimension = holder.singularity_spectrum(data)
    np.testing.assert_array_equal(h, 0)
    np.testing.assert_array_equal(dimension, 0)


def test_multifractal_width_uses_both_extremes(monkeypatch):
    monkeypatch.setattr(
        holder, "singularity_spectrum", lambda *_a, **_k: (np.array([0.8, 0.2, 0.6]), np.ones(3))
    )
    assert holder.multifractal_width([1, 2, 3]) == pytest.approx(0.6)
