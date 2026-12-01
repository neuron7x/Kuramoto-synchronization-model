"""Analytic transportation witnesses for the Ricci fallback kernels."""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

import numpy as np
import numpy.typing as npt
import pytest

from core.indicators import ricci

_F64 = npt.NDArray[np.float64]
_MassBuilder = Callable[[_F64, _F64, _F64, _F64, _F64], tuple[_F64, _F64]]
_Transport = Callable[[_F64, _F64, _F64], float]


def test_transport_kernels_aggregate_duplicates_and_integrate_cdf_difference() -> None:
    """The Python and dispatched kernels give exact masses and W₁ on a small support."""
    support = np.array([0.0, 1.0, 2.0, 4.0])
    a_pos, a_mass = np.array([0.0, 0.0, 1.0, 4.0]), np.array([0.10, 0.40, 0.25, 0.25])
    b_pos, b_mass = np.array([0.0, 2.0, 4.0, 4.0]), np.array([0.25, 0.50, 0.125, 0.125])
    builder = ricci._build_mass_arrays_jit
    transport = ricci._w1_jit_kernel
    # Numba dispatchers expose the underlying reference implementation.
    # When Numba is absent the regular function is already the reference.
    python_builder = cast(_MassBuilder, getattr(builder, "py_func", builder))
    python_transport = cast(_Transport, getattr(transport, "py_func", transport))
    for make_mass, distance in ((builder, transport), (python_builder, python_transport)):
        mass_a, mass_b = make_mass(support, a_pos, a_mass, b_pos, b_mass)
        np.testing.assert_array_equal(mass_a, [0.5, 0.25, 0.0, 0.25])
        np.testing.assert_array_equal(mass_b, [0.25, 0.0, 0.5, 0.25])
        # CDF gaps are [0.25, 0.5, 0.0] on intervals of widths [1, 1, 2].
        assert distance(support, mass_a, mass_b) == pytest.approx(0.75)
        assert distance(support, mass_b, mass_a) == pytest.approx(0.75)
        assert distance(support, mass_b, mass_b) == 0.0
        assert distance(support[:1], mass_a[:1], mass_b[:1]) == 0.0


def test_numpy_transport_fallback_uses_normalized_weighted_support(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Number of duplicate support points does not change transportation cost."""
    monkeypatch.setattr(ricci, "_HAS_NUMBA", False)
    a_pos, a_mass = np.array([-1.0, 0.0, 0.0]), np.array([0.0, 2.0, 1.0])
    b_pos, b_mass = np.array([0.0, 3.0]), np.array([1.0, 2.0])
    assert ricci._w1_fallback(a_pos, a_mass.copy(), b_pos, b_mass.copy()) == pytest.approx(2.0)
    assert ricci._w1_fallback(b_pos, b_mass.copy(), a_pos, a_mass.copy()) == pytest.approx(2.0)


def test_empty_transport_and_collapsed_support_are_zero_distance() -> None:
    """An empty measure or identical singleton location has zero measured cost."""
    empty = np.array([], dtype=float)
    origin = np.array([0.0])
    assert ricci._w1_fallback(empty, empty, empty, empty) == 0.0
    assert ricci._w1_fallback(origin, np.array([0.0]), origin, np.array([0.0])) == 0.0
    assert ricci._w1_fallback(origin, np.array([1.0]), origin, np.array([4.0])) == 0.0
