# Copyright (c) 2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Experiment lifecycle tests using local data and actual tracking receipts."""

from __future__ import annotations

import hashlib
import json
import random
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from omegaconf import DictConfig, OmegaConf

from analytics import runner


@pytest.fixture
def experiment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[DictConfig]:
    python_rng = random.getstate()
    numpy_rng = np.random.get_state()
    print_options = np.get_printoptions()
    monkeypatch.setenv("PYTHONHASHSEED", "0")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(runner, "get_original_cwd", lambda: str(tmp_path))

    data = tmp_path / "prices.csv"
    pd.DataFrame({"price": np.linspace(100.0, 200.0, 64)}).to_csv(data, index=False)
    config = OmegaConf.create(
        {
            "experiment": {
                "name": "ci",
                "db_uri": "sqlite:///memory",
                "random_seed": 29,
                "data": {"price_csv": str(data), "price_column": "price"},
                "analytics": {"window": 16, "bins": 8, "delta": 0.1},
                "tracking": {
                    "base_dir": str(tmp_path / "tracking"),
                    "archive": {"enabled": False},
                    "ci_integration": True,
                },
            },
            "hydra": {"runtime": {"choices": {"experiment": "ci"}}},
        }
    )
    try:
        yield config
    finally:
        random.setstate(python_rng)
        np.random.set_state(numpy_rng)
        np.set_printoptions(**print_options)


def test_runner_records_the_actual_data_and_results_in_a_success_receipt(
    experiment: DictConfig, tmp_path: Path
) -> None:
    runner.main.__wrapped__(experiment)

    receipt = json.loads((tmp_path / "pipeline_results.json").read_text(encoding="utf-8"))
    result = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert receipt["status"] == "ok"
    assert receipt["summary"] == result
    assert result["window"] == 16 and result["bins"] == 8
    assert 0 <= result["order_parameter"] <= 1
    assert np.isfinite(result["mean_ricci"])

    metadata = json.loads((tmp_path / "run_metadata.json").read_text(encoding="utf-8"))
    assert metadata["random_seed"] == 29
    assert metadata["git_sha"] is None
    assert Path(metadata["original_cwd"]) == tmp_path

    tracking = tmp_path / "tracking"
    data_version = json.loads(
        (tracking / "artifacts" / "data_version.json").read_text(encoding="utf-8")
    )
    assert (
        data_version["sha256"] == hashlib.sha256((tmp_path / "prices.csv").read_bytes()).hexdigest()
    )
    summary = json.loads((tracking / "reports" / "ci_summary.json").read_text(encoding="utf-8"))
    assert summary["results"] == receipt
    assert [row["status"] for row in summary["status_log"]] == [
        "data-loaded",
        "analytics-completed",
    ]


def test_runner_preserves_missing_dataset_status_instead_of_emitting_metrics(
    experiment: DictConfig, tmp_path: Path
) -> None:
    missing = tmp_path / "missing.csv"
    experiment.experiment.data.price_csv = str(missing)

    runner.main.__wrapped__(experiment)

    receipt = json.loads((tmp_path / "pipeline_results.json").read_text(encoding="utf-8"))
    assert receipt == {"status": "missing-data", "path": str(missing)}
    assert not (tmp_path / "results.json").exists()
    report = json.loads(
        (tmp_path / "tracking" / "reports" / "ci_summary.json").read_text(encoding="utf-8")
    )
    assert report["metrics"] is None
    assert report["status_log"][-1]["payload"] == {"path": str(missing)}


@pytest.mark.parametrize(
    ("case", "error", "status"),
    [
        ("wrong-column", "Price column 'absent'", "invalid-data"),
        ("too-short", "Not enough price observations", "insufficient-data"),
    ],
)
def test_runner_fails_and_records_bad_input(
    experiment: DictConfig, tmp_path: Path, case: str, error: str, status: str
) -> None:
    if case == "wrong-column":
        experiment.experiment.data.price_column = "absent"
    else:
        experiment.experiment.analytics.window = 128

    with pytest.raises(ValueError, match=error):
        runner.main.__wrapped__(experiment)

    report = json.loads(
        (tmp_path / "tracking" / "reports" / "ci_summary.json").read_text(encoding="utf-8")
    )
    assert report["status"] == "error"
    assert report["status_log"][-1]["status"] == status
    assert report["results"] is None
    assert not (tmp_path / "pipeline_results.json").exists()


def test_runner_refuses_a_mismatched_baseline_before_publishing_results(
    experiment: DictConfig, tmp_path: Path
) -> None:
    baseline = tmp_path / "baseline.json"
    # Inject a deliberately impossible baseline to make a false pass detectable.
    baseline.write_text('{"order_parameter": 2.0}', encoding="utf-8")
    experiment.experiment.tracking.baseline = {"metrics_path": str(baseline)}

    with pytest.raises(SystemExit, match="metrics deviated"):
        runner.main.__wrapped__(experiment)

    root = tmp_path / "tracking" / "reports"
    report = json.loads((root / "ci_summary.json").read_text(encoding="utf-8"))
    alerts = json.loads((root / "alerts.json").read_text(encoding="utf-8"))
    assert report["status"] == "error"
    assert report["alerts_triggered"] is True
    assert report["deviations"] == alerts["deviations"]
    assert alerts["deviations"][0]["metric"] == "order_parameter"
    assert 0 <= alerts["deviations"][0]["observed"] <= 1
    assert not (tmp_path / "pipeline_results.json").exists()


def test_unregistered_hydra_profile_cannot_start_tracking(
    experiment: DictConfig, tmp_path: Path
) -> None:
    experiment.hydra.runtime.choices.experiment = "unsupported-fixture-profile"
    with pytest.raises(SystemExit, match="Unknown experiment profile"):
        runner.main.__wrapped__(experiment)
    assert not (tmp_path / "run_metadata.json").exists()
    assert not (tmp_path / "tracking").exists()
