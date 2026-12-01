# Copyright (c) 2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Portfolio attribution reports bind aligned inputs to a loss-aware summary."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import pytest

from analytics.portfolio_attribution import PortfolioAttributionConfig, PortfolioAttributionEngine


@pytest.fixture
def attribution_inputs() -> dict[str, Any]:
    periods = pd.date_range("2025-01-01", periods=4)
    return {
        "strategy_pnl": pd.DataFrame(
            {"primary": [2, 4, 6, 8], "hedge": [-1, -2, -3, -4], "flat": [1] * 4},
            index=periods,
        ),
        "instrument_pnl": pd.DataFrame({"AAA": [3] * 4, "BBB": [0.5] * 4}, index=periods),
        "factor_exposures": pd.DataFrame({"momentum": [8] * 4, "value": [-2] * 4}, index=periods),
        "factor_returns": pd.DataFrame({"value": [0.5] * 4, "momentum": [1] * 4}, index=periods),
        "instrument_exposures": pd.DataFrame({"AAA": [3] * 4, "BBB": [1] * 4}, index=periods),
        "regime_series": pd.Series(["calm", "calm", "stress", "stress"], index=periods),
        "hedge_pairs": {"actual": ("primary", "hedge"), "flat": ("primary", "flat")},
        "config": PortfolioAttributionConfig(
            concentration_limit=0.30, exposure_limit=0.55, min_history=4
        ),
    }


def test_attribution_preserves_signed_pnl_and_separates_risk_exposure(
    attribution_inputs: dict[str, Any],
) -> None:
    report = PortfolioAttributionEngine(**attribution_inputs).run()
    assert report.total_pnl == 14.0
    strategy = {item.name: item for item in report.strategy_breakdown}
    assert strategy["hedge"].total_pnl == -10.0
    assert strategy["hedge"].share_of_total == pytest.approx(-10 / 14)
    assert strategy["hedge"].share_of_abs_total == pytest.approx(10 / 34)
    assert {item.name: item.total_pnl for item in report.factor_breakdown} == {
        "momentum": 32.0,
        "value": -4.0,
    }
    assert {item.name: item.share_of_total for item in report.instrument_exposures} == {
        "AAA": 0.75,
        "BBB": 0.25,
    }
    assert {(item.category, item.name, item.severity) for item in report.alerts} == {
        ("strategy", "primary", "critical"),
        ("factor", "momentum", "high"),
        ("instrument", "AAA", "high"),
    }

    hedges = {item.pair: item for item in report.hedge_effectiveness}
    assert hedges["actual"].beta == pytest.approx(-2)
    assert hedges["actual"].correlation == pytest.approx(-1)
    assert hedges["actual"].effectiveness == pytest.approx(1)
    assert hedges["flat"].effectiveness == hedges["flat"].beta == hedges["flat"].correlation == 0

    stability = {item.strategy: item for item in report.regime_stability}
    assert stability["primary"].dispersion == 2
    assert {item.regime: item.mean_pnl for item in stability["primary"].metrics} == {
        "calm": 3,
        "stress": 7,
    }

    markdown = report.to_markdown()
    for header in (
        "Strategy Contributions",
        "Instrument Exposures",
        "Hedge Effectiveness",
        "Alerts",
    ):
        assert f"## {header}\n" in markdown
    assert "| hedge | $-10.00 | -71.43% | 29.41% |" in markdown
    assert "| actual | -2.000 | 100.00% | -1.00 |" in markdown
    assert "| strategy | primary | share_of_abs_pnl | 30.00% | 58.82% | critical |" in markdown
    payload = report.to_dict()
    assert payload["total_pnl"] == 14.0
    assert payload["strategy_breakdown"] == [item.to_dict() for item in report.strategy_breakdown]
    assert payload["hedge_effectiveness"][0]["effectiveness"] == pytest.approx(1.0)


def test_missing_explicit_exposure_falls_back_to_pnl_and_no_hedge_is_reported(
    attribution_inputs: dict[str, Any],
) -> None:
    attribution_inputs.pop("instrument_exposures")
    attribution_inputs.pop("hedge_pairs")
    attribution_inputs["config"] = PortfolioAttributionConfig(
        concentration_limit=0.55, exposure_limit=0.99, min_history=4
    )
    report = PortfolioAttributionEngine(**attribution_inputs).run()
    instrument = {item.name: item for item in report.instrument_exposures}
    assert instrument["AAA"].share_of_total == pytest.approx(6 / 7)
    assert report.hedge_effectiveness == ()
    assert "## Hedge Effectiveness" not in report.to_markdown()
    assert [(item.name, item.severity) for item in report.alerts] == [("primary", "warning")]


@pytest.mark.parametrize(
    "name",
    [
        "strategy_pnl",
        "instrument_pnl",
        "factor_exposures",
        "factor_returns",
        "instrument_exposures",
        "regime_series",
    ],
)
def test_attribution_refuses_empty_inputs(attribution_inputs: dict[str, Any], name: str) -> None:
    attribution_inputs[name] = attribution_inputs[name].iloc[:0]
    with pytest.raises(ValueError, match=f"{name} cannot be empty"):
        PortfolioAttributionEngine(**attribution_inputs)


@pytest.mark.parametrize(
    "name",
    [
        "strategy_pnl",
        "instrument_pnl",
        "factor_exposures",
        "factor_returns",
        "instrument_exposures",
    ],
)
def test_attribution_refuses_nan_inputs(attribution_inputs: dict[str, Any], name: str) -> None:
    attribution_inputs[name] = attribution_inputs[name].astype(float)
    attribution_inputs[name].iloc[1, 0] = np.nan
    with pytest.raises(ValueError, match=f"{name} contains NaN values"):
        PortfolioAttributionEngine(**attribution_inputs)


@pytest.mark.parametrize(
    ("first_row", "message"),
    [(1, "insufficient history"), (4, "no overlapping index")],
)
def test_attribution_validation_counts_intersection_rows(
    attribution_inputs: dict[str, Any], first_row: int, message: str
) -> None:
    attribution_inputs["regime_series"].index += pd.Timedelta(days=first_row)
    with pytest.raises(ValueError, match=message):
        PortfolioAttributionEngine(**attribution_inputs)


def test_attribution_refuses_mislabeled_factor_inputs(attribution_inputs: dict[str, Any]) -> None:
    attribution_inputs["factor_returns"] = attribution_inputs["factor_returns"].rename(
        columns={"momentum": "unrelated"}
    )
    with pytest.raises(ValueError, match="factor_exposures and factor_returns columns must match"):
        PortfolioAttributionEngine(**attribution_inputs)


def test_exposure_error_identifies_both_missing_and_unexpected_instruments(
    attribution_inputs: dict[str, Any],
) -> None:
    attribution_inputs["instrument_exposures"] = attribution_inputs["instrument_exposures"].rename(
        columns={"AAA": "CCC"}
    )
    with pytest.raises(
        ValueError, match="missing exposures for instruments: AAA.*unexpected exposure columns: CCC"
    ):
        PortfolioAttributionEngine(**attribution_inputs)


@pytest.mark.parametrize(
    ("pair", "role"), [(("absent", "hedge"), "primary"), (("primary", "absent"), "hedge")]
)
def test_attribution_rejects_unavailable_hedge_members(
    attribution_inputs: dict[str, Any], pair: tuple[str, str], role: str
) -> None:
    attribution_inputs["hedge_pairs"] = {"invalid": pair}
    with pytest.raises(KeyError, match=f"{role} strategy 'absent'"):
        PortfolioAttributionEngine(**attribution_inputs).run()


@pytest.mark.parametrize("name", ["concentration_limit", "exposure_limit", "min_history"])
def test_attribution_rejects_nonpositive_limits(name: str) -> None:
    with pytest.raises(ValueError, match=name):
        PortfolioAttributionConfig(**{name: 0})
