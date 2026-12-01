# Copyright (c) 2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Market cost configuration contracts, exercised through the public loader."""

from __future__ import annotations

from typing import Any

import pytest

from backtest.transaction_costs import FixedSpread, load_market_costs


def test_explicit_models_use_each_quote_unit_and_charge_short_and_long_separately() -> None:
    model = load_market_costs(
        {
            "X": {
                "commission_model": "percentage",
                "commission_params": {"percent": 0.5},
                "spread_model": "absolute",
                "spread_params": {"value": 0.2},
                "slippage_model": "square_root",
                "slippage_params": {"a": 0.001, "b": 0.002},
                "financing_model": "borrow",
                "financing_params": {
                    "long_rate_bps": 100,
                    "short_rate_bps": 200,
                    "exponent": 2,
                    "periods_per_year": 10,
                },
            }
        },
        "X",
    )
    # Four units at 100: a 0.5% notional fee and an absolute quoted spread.
    assert model.get_commission(4, 100) == pytest.approx(2)
    assert model.get_spread(100, "buy") == pytest.approx(0.2)
    assert model.get_slippage(4, 100, "sell") == pytest.approx(0.5)
    # Annualization uses the configured ten settlement periods and |size|².
    assert model.get_financing(4, 100) == pytest.approx(1.6)
    assert model.get_financing(-4, 100) == pytest.approx(3.2)


@pytest.mark.parametrize(
    ("config", "method", "args", "cost"),
    [
        (
            {"commission_model": "per_contract", "commission_params": {"per_unit": 1.2}},
            "get_commission",
            (4, 100),
            4.8,
        ),
        ({"commission_per_contract": 1.2}, "get_commission", (4, 100), 4.8),
        ({"commission_percent": 0.5}, "get_commission", (4, 100), 2.0),
        ({"spread_bps": 5}, "get_spread", (200,), 0.1),
        ({"slippage_value": 0.2}, "get_slippage", (4, 100), 0.2),
        ({"slippage_coefficient": 0.02}, "get_slippage", (4, 100), 0.08),
        ({"slippage_square_root": {"b": 0.002}}, "get_slippage", (4, 100), 0.4),
        (
            {
                "funding_long_bps": 200,
                "funding_exponent": 2,
                "funding_periods_per_year": 10,
            },
            "get_financing",
            (-4, 100),
            3.2,
        ),
    ],
)
def test_legacy_and_explicit_quote_forms(
    config: dict[str, Any], method: str, args: tuple[int, ...], cost: float
) -> None:
    model = load_market_costs({"X": config}, "X")
    assert getattr(model, method)(*args) == pytest.approx(cost)


@pytest.mark.parametrize(
    "spec",
    [
        FixedSpread(0.15),
        FixedSpread,
        lambda spread: FixedSpread(spread),
        "backtest.transaction_costs.FixedSpread",
    ],
    ids=["model-instance", "model-class", "factory", "dotted-model"],
)
def test_custom_cost_model_specifications_bind_to_the_public_contract(spec: object) -> None:
    model = load_market_costs({"X": {"spread_model": spec, "spread_params": {"spread": 0.15}}}, "X")
    assert model.get_spread(100) == pytest.approx(0.15)


@pytest.mark.parametrize(
    ("config", "error", "message"),
    [
        ({"commission_model": "fixed_bps"}, ValueError, "commission_params.bps"),
        ({"commission_model": "percent"}, ValueError, "commission_params.percent"),
        ({"commission_model": "per_unit"}, ValueError, "commission_params.per_unit"),
        ({"spread_model": "fixed"}, ValueError, "spread_params.value"),
        ({"spread_model": "bps"}, ValueError, "spread_params.bps"),
        ({"slippage_model": "fixed"}, ValueError, "slippage_params.value"),
        ({"slippage_model": "volume"}, ValueError, "coefficient"),
        ({"slippage_square_root": 3}, TypeError, "must be a mapping"),
        ({"spread_model": "unknown"}, ValueError, "Invalid import path"),
        (
            {"spread_model": "backtest.transaction_costs.__all__"},
            TypeError,
            "not callable",
        ),
        ({"commission_model": 3}, TypeError, "Unsupported model specification"),
    ],
)
def test_invalid_cost_config_cannot_silently_load_as_zero(
    config: dict[str, Any], error: type[Exception], message: str
) -> None:
    with pytest.raises(error, match=message):
        load_market_costs({"X": config}, "X")


def test_market_lookup_distinguishes_missing_market_from_malformed_configuration() -> None:
    with pytest.raises(KeyError, match="Market 'X' is not defined"):
        load_market_costs({}, "X")
    with pytest.raises(TypeError, match="Configuration for market 'X' must be a mapping"):
        load_market_costs({"X": None}, "X")
