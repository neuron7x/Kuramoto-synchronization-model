# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Control the timing and required fields of historical tick streams."""

from pathlib import Path

import pandas as pd
import pytest

from core.data.adapters import csv, parquet


@pytest.mark.asyncio
@pytest.mark.parametrize(("delay", "expected"), [(0, []), (125, [0.125])])
async def test_csv_stream_only_waits_for_positive_delays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, delay: int, expected: list[float]
) -> None:
    """One row yields one tick and zero or one configured inter-tick delay."""
    path = tmp_path / "ticks.csv"
    path.write_text("ts,price\n1720000000,25\n", encoding="utf-8")
    sleep_calls: list[float] = []

    async def record_sleep(seconds: float) -> None:
        sleep_calls.append(seconds)

    monkeypatch.setattr(csv.asyncio, "sleep", record_sleep)
    ticks = [
        tick
        async for tick in csv.CSVIngestionAdapter().stream(
            path=path, symbol="ABC", venue="fixture", delay_ms=delay
        )
    ]
    assert len(ticks) == 1
    assert sleep_calls == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", ["ts", "price"])
async def test_parquet_stream_rejects_one_missing_required_field(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    """A frame with one missing mandatory column is invalid at the adapter boundary."""
    frame = pd.DataFrame({"ts": [1720000000], "price": [25]}).drop(columns=missing)
    monkeypatch.setattr(parquet, "read_dataframe", lambda *_args, **_kwargs: frame)

    with pytest.raises(ValueError, match="missing required columns"):
        await parquet.ParquetIngestionAdapter().fetch(
            path=tmp_path / "ticks.parquet", symbol="ABC", venue="fixture"
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(("delay", "expected"), [(0, []), (125, [0.125])])
async def test_parquet_stream_only_waits_for_positive_delays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, delay: int, expected: list[float]
) -> None:
    """An explicit delay throttles a tick without changing the decoded stream."""
    frame = pd.DataFrame({"ts": [1720000000], "price": [25]})
    monkeypatch.setattr(parquet, "read_dataframe", lambda *_args, **_kwargs: frame)
    sleep_calls: list[float] = []

    async def record_sleep(seconds: float) -> None:
        sleep_calls.append(seconds)

    monkeypatch.setattr(parquet.asyncio, "sleep", record_sleep)
    ticks = [
        tick
        async for tick in parquet.ParquetIngestionAdapter().stream(
            path=tmp_path / "ticks.parquet", symbol="ABC", venue="fixture", batch_delay_ms=delay
        )
    ]
    assert len(ticks) == 1
    assert sleep_calls == expected
