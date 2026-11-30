# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Regression controls for idempotent model registration."""

from dataclasses import replace

import pytest

from runtime.model_registry import ModelMetadata, ModelRegistry


def test_model_identifier_cannot_be_rebound_to_different_metadata() -> None:
    """A repeat of the same metadata reuses the original registry entry."""
    metadata = ModelMetadata("calibrator", {}, {}, "logistic", "runtime.calibrator")
    registry = ModelRegistry()

    assert registry.register(metadata) is metadata
    assert registry.register(replace(metadata)) is metadata
    with pytest.raises(ValueError, match="already registered with different metadata"):
        registry.register(replace(metadata, model_type="linear"))
    assert registry.get(metadata.model_id) is metadata
