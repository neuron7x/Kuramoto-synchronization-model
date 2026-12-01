# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Dataset firewall, retry, restart, and observability contracts for ETL."""

import math
from datetime import datetime, timedelta
from itertools import count

import numpy as np
import pandas as pd
import pandera.pandas as pa
import pytest
from pandera.errors import SchemaErrors

from src.data.etl import pipeline as etl
from src.data.etl.monitoring import (
    AutoReporter,
    DistributionProfiler,
    DriftDetector,
    ResourceScaler,
    SLAMonitor,
)
from src.data.etl.stores import AuditEntry, PartitionVersioner, dataframe_signature

START = datetime(2026, 1, 10, 12)


@pytest.fixture
def deterministic_etl_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Advance UTC at each ETL boundary to exercise the SLA without sleeping."""
    seconds = count(0, 2)

    class ScriptedClock:
        @staticmethod
        def utcnow() -> datetime:
            return START + timedelta(seconds=next(seconds))

    monkeypatch.setattr(etl, "datetime", ScriptedClock)


@pytest.mark.asyncio
async def test_etl_loader_and_catalog_receive_only_validated_records(
    deterministic_etl_clock: None,
) -> None:
    source = pd.DataFrame({"id": [1, 1, 2, 3], "price": [10, 11, 999, 20]})
    load_calls: list[tuple[str, pd.DataFrame]] = []

    async def transform(frame: pd.DataFrame, context: etl.PipelineContext) -> pd.DataFrame:
        return frame.assign(price=frame["price"] * context.metadata["multiplier"])

    def ceiling(frame: pd.DataFrame, _context: etl.PipelineContext) -> pd.DataFrame:
        return frame.loc[frame["price"] > 100]

    async def load(frame: pd.DataFrame, context: etl.PipelineContext) -> int:
        load_calls.append((context.run_config.partition_key, frame.copy()))
        return len(frame)

    segment = etl.PipelineSegment(
        name="ticks",
        extract=lambda _context: source.copy(),
        schema=pa.DataFrameSchema({"id": pa.Column(int), "price": pa.Column(int, pa.Check.gt(0))}),
        transform=[transform],
        validators=[ceiling],
        load=load,
        deduplicate_on=["id"],
        catalog_dataset="validated_ticks",
    )
    versions = PartitionVersioner()
    pipeline = etl.ETLPipeline(
        [segment],
        partition_versioner=versions,
        sla_monitor=SLAMonitor(max_duration=timedelta(seconds=3)),
        auto_reporter=AutoReporter(),
    )
    assert versions.current_version("validated_ticks:daily") == 0
    config = etl.PipelineRunConfig(
        run_id="test-1",
        partition_key="daily",
        metadata={"multiplier": 2},
        baseline_frames={"ticks": pd.DataFrame({"id": [1, 3], "price": [1, 2]})},
    )
    result = await pipeline.run(config)
    expected = pd.DataFrame({"id": [1, 3], "price": [20, 40]})
    pd.testing.assert_frame_equal(result.outputs["ticks"], expected)
    assert len(load_calls) == 1
    assert load_calls[0][0] == "daily"
    pd.testing.assert_frame_equal(load_calls[0][1], expected)
    assert set(pipeline.quarantine_store.reasons()) == {
        "deduplicated:ticks",
        "validator:ticks:ceiling",
    }
    assert pipeline.quarantine_store.as_frame("deduplicated:ticks")["price"].tolist() == [11]
    assert pipeline.quarantine_store.as_frame("validator:ticks:ceiling")["price"].tolist() == [1998]
    assert pipeline.quarantine_store.as_frame()["id"].tolist() == [1, 2]
    assert pipeline.quarantine_store.as_frame("unknown").empty

    (entry,) = pipeline.data_catalog.history("validated_ticks")
    assert (entry.version, entry.source_run_id, entry.row_count) == ("v1", "test-1", 2)
    assert entry.schema_signature == dataframe_signature(expected)
    assert entry.extras == {"partition": "daily"}
    assert pipeline.data_catalog.latest("validated_ticks") == entry
    assert versions.current_version("validated_ticks:daily") == 1
    assert pipeline.audit_log.history("other") == []
    (audit_entry,) = pipeline.audit_log.history("test-1")
    assert (audit_entry.status, audit_entry.details) == ("SUCCESS", {"rows": 2})
    assert audit_entry.duration_seconds == 4
    assert result.sla_breaches == ["SLA breach for segment ticks: 4.00s exceeds 3.00s"]
    assert result.report is not None
    assert "- ticks [SUCCESS] took 4.00s" in result.report
    profiles = {item.column: item for item in result.profiles["ticks"]}
    assert profiles["price"].mean == 30
    drift = {item.column: item for item in result.drift_reports["ticks"]}
    assert drift["price"].drifted
    assert not drift["id"].drifted

    result.outputs["ticks"].loc[0, "price"] = 999
    pd.testing.assert_frame_equal(result.context_snapshot["segment_outputs"]["ticks"], expected)
    assert config.metadata == {"multiplier": 2}
    with pytest.raises(ValueError, match="has already been processed"):
        await pipeline.run(config)
    assert len(load_calls) == 1


@pytest.mark.asyncio
async def test_etl_restarts_from_requested_stage_using_saved_upstream_output(
    deterministic_etl_clock: None,
) -> None:
    source_calls: list[str] = []
    labels: list[str] = []

    def extract(context: etl.PipelineContext) -> pd.DataFrame:
        source_calls.append(context.run_config.run_id)
        return pd.DataFrame({"id": [7, 8]})

    def reconcile(context: etl.PipelineContext) -> pd.DataFrame:
        labels.append("reconcile")
        return context.segment_outputs["raw"].assign(reconciled=True)

    pipeline = etl.ETLPipeline(
        [
            etl.PipelineSegment("raw", extract),
            etl.PipelineSegment("reconcile", reconcile),
        ]
    )
    with pytest.raises(KeyError, match="Unknown run_id"):
        await pipeline.restart_segment("unknown", "reconcile")

    original = await pipeline.run(etl.PipelineRunConfig("resume", "daily"))
    resumed = await pipeline.restart_segment("resume", "reconcile")
    assert source_calls == ["resume"]
    assert labels == ["reconcile", "reconcile"]
    assert list(resumed.outputs) == ["reconcile"]
    pd.testing.assert_frame_equal(resumed.outputs["reconcile"], original.outputs["reconcile"])
    assert resumed.context_snapshot["segment_outputs"]["raw"]["id"].tolist() == [7, 8]
    assert [entry.segment for entry in pipeline.audit_log.history()] == [
        "raw",
        "reconcile",
        "reconcile",
    ]


@pytest.mark.asyncio
async def test_schema_rejection_prevents_loader_and_records_failing_value(
    deterministic_etl_clock: None,
) -> None:
    load_calls: list[pd.DataFrame] = []
    pipeline = etl.ETLPipeline(
        [
            etl.PipelineSegment(
                name="validate",
                extract=lambda _context: pd.DataFrame({"price": [10, -5]}),
                load=lambda frame, _context: load_calls.append(frame),
                schema=pa.DataFrameSchema({"price": pa.Column(int, pa.Check.gt(0))}),
                catalog_dataset="prices",
            )
        ],
        retry_policy=etl.RetryPolicy(attempts=1, base=0),
    )
    with pytest.raises(SchemaErrors):
        await pipeline.run(etl.PipelineRunConfig("invalid", "daily"))
    assert load_calls == []
    assert pipeline.data_catalog.latest("prices") is None
    failures = pipeline.quarantine_store.as_frame("schema:validate")
    assert failures["failure_case"].tolist() == [-5]
    assert failures["column"].tolist() == ["price"]


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["transform", "validator"])
async def test_etl_rejects_non_dataframe_callbacks(
    stage: str, deterministic_etl_clock: None
) -> None:
    def invalid_callback(_frame: pd.DataFrame, _context: etl.PipelineContext) -> list[str]:
        return ["corrupted"]

    options = {"transform" if stage == "transform" else "validators": [invalid_callback]}
    segment = etl.PipelineSegment("bad", lambda _context: pd.DataFrame({"id": [1]}), **options)
    pipeline = etl.ETLPipeline([segment], retry_policy=etl.RetryPolicy(attempts=1, base=0))
    with pytest.raises(TypeError, match=r"must return DataFrame"):
        await pipeline.run(etl.PipelineRunConfig("invalid", "daily"))
    assert pipeline.quarantine_store.as_frame().empty


@pytest.mark.asyncio
async def test_retry_recovers_once_and_preserves_exhausted_error() -> None:
    attempts: list[int] = []
    failure = OSError("source unavailable")

    async def fetch(available_on: int) -> str:
        attempts.append(available_on)
        if len(attempts) < available_on:
            raise failure
        return "decoded ticks"

    retry = etl.RetryPolicy(attempts=3, base=0)
    assert await retry.run(fetch, available_on=2) == "decoded ticks"
    assert attempts == [2, 2]
    attempts.clear()
    with pytest.raises(OSError, match="source unavailable") as error:
        await retry.run(fetch, available_on=4)
    assert error.value is failure
    assert attempts == [4, 4, 4]


def test_profiler_distinguishes_numeric_strings_and_reports_null_fraction() -> None:
    stamp = pd.Timestamp("2026-01-10T12:00:00Z")
    frame = pd.DataFrame(
        {
            "price": ["1", "3", "3", None],
            "event_time": [stamp, stamp, pd.NaT, pd.NaT],
            "nested": [{}, {"a": 1}, {"b": 2}, None],
        }
    )
    profiles = {
        p.column: p
        for p in DistributionProfiler(quantiles=[0.5, 0.5], max_top_values=2).profile(frame)
    }
    prices = profiles["price"]
    assert (prices.count, prices.nulls, prices.null_ratio, prices.unique) == (4, 1, 0.25, 2)
    assert prices.mean == pytest.approx(7 / 3)
    assert prices.quantiles == {"p50": 3.0}
    assert prices.top_values == [("3", 2), ("1", 1)]
    assert profiles["event_time"].top_values == [(stamp.isoformat(), 2)]
    assert profiles["nested"].unique is None
    assert profiles["nested"].quantiles is None
    (empty,) = DistributionProfiler().profile(pd.DataFrame({"empty": pd.Series(dtype=float)}))
    assert (empty.count, empty.null_ratio, empty.mean, empty.unique) == (0, 0, None, None)
    with pytest.raises(ValueError, match="between 0 and 1"):
        DistributionProfiler(quantiles=[1.1])


def test_drift_identity_control_huge_shift_and_unobserved_columns() -> None:
    reference = pd.DataFrame(
        {"stable": [1.0, 2.0, 3.0], "shifted": [1.0, 2.0, 3.0], "unobserved": [math.nan] * 3}
    )
    candidate = reference.assign(shifted=[101.0, 102.0, 103.0], unobserved=[1.0, 2.0, 3.0])
    detector = DriftDetector(threshold=0.25, bins=8)
    reports = {report.column: report for report in detector.compare(reference, candidate)}
    assert reports["stable"].statistic == pytest.approx(0)
    assert not reports["stable"].drifted
    assert reports["shifted"].statistic == pytest.approx(math.sqrt(math.log(2)))
    assert reports["shifted"].drifted
    assert math.isnan(reports["unobserved"].statistic)
    assert not reports["unobserved"].drifted


def test_drift_calibration_preserves_threshold_in_dry_run_and_empty_baseline() -> None:
    detector = DriftDetector(threshold=0.25)
    baseline = pd.DataFrame(
        {"constant": [9.0, 9.0, math.nan], "insufficient": [7.0, math.nan, math.nan]}
    )
    dry_run = detector.calibrate(
        baseline, iterations=4, sample_size=3, apply=False, random_state=np.random.default_rng(321)
    )
    assert dry_run.divergences == {"constant": (0.0,) * 4, "insufficient": ()}
    assert dry_run.threshold == 0
    assert detector.threshold == 0.25
    empty = detector.calibrate(baseline[["insufficient"]], iterations=2)
    assert detector.threshold == empty.threshold == 0.25


def test_sla_findings_reset_before_next_run_and_resource_scaling_is_bounded() -> None:
    monitor = SLAMonitor(max_duration=timedelta(seconds=2))
    entry = AuditEntry("late", "ingest", "SUCCESS", START, START + timedelta(seconds=3))
    first = monitor.evaluate([entry])
    assert first == ["SLA breach for segment ingest: 3.00s exceeds 2.00s"]
    assert monitor.evaluate([]) == []
    assert AutoReporter().render(run_id="empty", audit_entries=[], sla_findings=[]).splitlines()[
        :4
    ] == [
        "Pipeline run empty",
        "Total segments: 0",
        "Total duration: 0.00s",
        "Average segment duration: 0.00s",
    ]
    scaler = ResourceScaler(min_workers=2, max_workers=5)
    assert [scaler.recommend(pending) for pending in [-1, 0, 1, 2, 100]] == [2, 2, 3, 4, 5]
