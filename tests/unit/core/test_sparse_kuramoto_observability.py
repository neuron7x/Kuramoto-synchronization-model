# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Sparse network observability contract."""

import logging

import pytest

from core.kuramoto.config import KuramotoConfig
from core.kuramoto.sparse import SparseKuramotoEngine


@pytest.mark.parametrize(
    ("coupling", "diagnostic"),
    [(1.0, "edges=2, density=0.500000"), (0.0, "edges=0, density=0.000000")],
)
def test_sparse_engine_reports_actual_connectivity_density(
    caplog: pytest.LogCaptureFixture, coupling: float, diagnostic: str
) -> None:
    """A two-node topology distinguishes a connected graph from a disconnected control."""
    with caplog.at_level(logging.INFO, logger="core.kuramoto.sparse"):
        SparseKuramotoEngine(KuramotoConfig(N=2, K=coupling, steps=1, seed=0))

    assert any(diagnostic in message for message in caplog.messages)
