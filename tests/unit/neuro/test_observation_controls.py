# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Observe validation boundaries and known sensor-filter outputs."""

import pytest
from pydantic import ValidationError

from core.neuro.advanced.config import DPAConfig
from geosync.neural_controller import registry
from geosync.neural_controller.core.neuro_params import SensoryConfig
from geosync.neural_controller.core.sensory import SensoryFilter
from geosync.neural_controller.core.sensory_schema import SensorySchemaResult
from geosync.neural_controller.core.state import clamp
from geosync.neural_controller.estimation.belief import VolBelief


def test_risk_modulation_allows_equal_limits_and_rejects_inverted_limits() -> None:
    """A fixed risk multiplier has equal upper and lower limits."""
    config = DPAConfig(risk_modulation_min=1.0, risk_modulation_max=1.0)
    assert config.risk_modulation_max == config.risk_modulation_min
    with pytest.raises(ValidationError, match="greater than or equal"):
        DPAConfig(risk_modulation_min=1.0, risk_modulation_max=0.5)


def test_observation_keys_identify_distinct_sensor_channels() -> None:
    """A channel must occur only once in the observation tuple."""
    assert SensoryConfig(keys=("dd", "liq")).keys == ("dd", "liq")
    with pytest.raises(ValueError, match="must be unique"):
        SensoryConfig(keys=("dd", "dd"))


def test_lateral_contrast_uses_the_other_channel_on_first_sample() -> None:
    """Contrast separates a low sample from its high neighbor without temporal input."""
    observation = SensorySchemaResult({"dd": 0.2, "liq": 0.6}, {}, 1.0)
    snapshot = SensoryFilter(SensoryConfig(keys=("dd", "liq"))).transform(observation)

    assert snapshot.temporal == {"dd": 0.0, "liq": 0.0}
    assert snapshot.filtered == pytest.approx({"dd": 0.14, "liq": 0.66})


@pytest.mark.parametrize(("value", "expected"), [(-2.0, 0.0), (0.25, 0.25), (2.0, 1.0)])
def test_clamp_applies_both_sensor_bounds(value: float, expected: float) -> None:
    """Saturation clips outside the physical range and preserves interior values."""
    assert clamp(value) == expected


def test_volatility_cutoff_requires_exceeding_the_threshold() -> None:
    """At the cutoff the low-volatility likelihood still applies."""
    assert VolBelief().step(0.75) == pytest.approx(0.1)
    assert VolBelief().step(0.76) == pytest.approx(0.9)


def test_registration_rejects_blank_component_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """Rejected names cannot leave an entry in the component registry."""
    store: dict[str, object] = {}
    monkeypatch.setattr(registry, "_COMPONENT_REGISTRY", store)

    with pytest.raises(ValueError, match="non-empty string"):
        registry.register_component(" ", object())
    assert not store
