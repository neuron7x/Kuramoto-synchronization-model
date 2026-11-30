# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Feature-set changes must reset the VLPO calibration state."""

import pandas as pd

from runtime.filters.vlpo_core_filter.core.filter_engine import VLPOCoreFilter


def test_filter_reuses_calibration_until_feature_set_changes() -> None:
    """Repeat observations accumulate in one calibrator, while new channels start fresh."""
    pipeline = VLPOCoreFilter()
    observations = pd.DataFrame({"latency": [1.0, 2.0, 3.0], "target": [0.1, 0.2, 0.3]})

    pipeline.filter(observations)
    latency_calibrator = pipeline._calibrator
    assert latency_calibrator is not None
    assert latency_calibrator.channels == ("latency",)

    pipeline.filter(observations)
    assert pipeline._calibrator is latency_calibrator

    new_observations = observations.rename(columns={"latency": "throughput"})
    filtered = pipeline.filter(new_observations)
    assert pipeline._calibrator is not latency_calibrator
    assert pipeline._calibrator is not None
    assert pipeline._calibrator.channels == ("throughput",)
    assert list(filtered.columns) == ["throughput", "target"]
