# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
from datetime import datetime, timezone

import pytest

from core.data.asset_catalog import AssetCatalog, AssetStatus
from core.data.models import InstrumentType


def test_asset_catalog_register_and_resolve() -> None:
    catalog = AssetCatalog()
    record = catalog.create_asset(
        asset_id="btc",
        name="Bitcoin",
        primary_symbol="btcusdt",
        instrument_type=InstrumentType.SPOT,
        venue_symbols={"binance": "BTCUSDT", "coinbase": "btc-usd"},
    )

    assert record.primary_symbol == "BTC/USDT"
    assert catalog.resolve(" btcusdt ").asset_id == "btc"
    assert catalog.resolve("BTCUSD", venue="coinbase").asset_id == "btc"
    assert catalog.get_display_symbol("btc", venue="binance") == "BTC/USDT"
    assert catalog.get_display_symbol("btc") == "BTC/USDT"


def test_asset_catalog_update_symbol_tracks_history() -> None:
    catalog = AssetCatalog()
    catalog.create_asset(
        asset_id="sol",
        name="Solana",
        primary_symbol="solusd",
    )

    catalog.update_primary_symbol("sol", "SOLUSDC")

    assert catalog.resolve("SOLUSDC").asset_id == "sol"
    assert catalog.resolve("solusd").asset_id == "sol"
    with pytest.raises(KeyError):
        catalog.resolve("SOLUSD", include_historical=False)


def test_asset_catalog_synchronize_venue_symbol_records_history() -> None:
    catalog = AssetCatalog()
    catalog.create_asset(
        asset_id="btcp",
        name="BTC Perpetual",
        primary_symbol="btcusdt",
        instrument_type=InstrumentType.FUTURES,
        venue_symbols={"binance": "btcusdt"},
    )

    catalog.synchronize_venue_symbol("btcp", "binance", "btcusdt_perp")

    assert catalog.resolve("BTCUSDT_PERP", venue="binance").asset_id == "btcp"
    assert catalog.get_display_symbol("btcp", venue="binance") == "BTC-USDT-PERP"
    # Historical alias remains discoverable without the venue context.
    assert catalog.resolve("BTCUSDT").asset_id == "btcp"


def test_asset_catalog_mark_delisted_and_reactivate() -> None:
    catalog = AssetCatalog()
    catalog.create_asset(
        asset_id="aapl",
        name="Apple Inc.",
        primary_symbol="aapl",
    )

    when = datetime(2024, 1, 1, tzinfo=timezone.utc)
    catalog.mark_delisted("aapl", when=when)

    record = catalog.get("aapl")
    assert record.status == AssetStatus.DELISTED
    assert record.delisted_at == when

    catalog.mark_active("aapl")
    assert record.status == AssetStatus.ACTIVE
    assert record.delisted_at is None


def test_asset_catalog_update_name_trimmed() -> None:
    catalog = AssetCatalog()
    catalog.create_asset(
        asset_id="eth",
        name="Ethereum",
        primary_symbol="ethusd",
    )

    catalog.update_name("eth", "  Ethereum Network  ")

    assert catalog.get("eth").name == "Ethereum Network"


def test_asset_catalog_historical_ambiguity_raises() -> None:
    catalog = AssetCatalog()
    catalog.create_asset(
        asset_id="asset1",
        name="Asset One",
        primary_symbol="aaausd",
    )
    catalog.update_primary_symbol("asset1", "aaausdc")

    catalog.create_asset(
        asset_id="asset2",
        name="Asset Two",
        primary_symbol="bbbusd",
    )
    catalog.synchronize_venue_symbol("asset2", "binance", "AAaUsd")
    catalog.synchronize_venue_symbol("asset2", "binance", "BBBUSD")

    with pytest.raises(LookupError):
        catalog.resolve("AAaUsd")


def test_conflicting_symbol_across_assets_is_rejected() -> None:
    """`existing is not None and existing != asset.asset_id` -- a symbol owned by
    ANOTHER asset must be rejected.

    Under NotEq->Eq the guard inverts: a symbol already bound to a different
    asset would be silently re-bound, corrupting the symbol->asset index.
    """
    catalog = AssetCatalog()
    catalog.create_asset(asset_id="a", name="A", primary_symbol="btcusdt")
    with pytest.raises(ValueError, match="already registered"):
        catalog.create_asset(asset_id="b", name="B", primary_symbol="btcusdt")


def test_update_primary_symbol_honours_explicit_instrument_hint() -> None:
    """`instrument_type_hint or asset.instrument_type` -- an explicit hint wins.

    SPOT normalises to `BTC/USDT`, FUTURES to `BTC-USDT`. Re-symboling a SPOT
    asset with a FUTURES hint must use the FUTURES form. Under Or->And the hint
    collapses to the asset's own SPOT type and the wrong separator is written.
    """
    catalog = AssetCatalog()
    catalog.create_asset(
        asset_id="a", name="A", primary_symbol="btcusdt", instrument_type=InstrumentType.SPOT
    )
    updated = catalog.update_primary_symbol(
        "a", "ethusdt", instrument_type_hint=InstrumentType.FUTURES
    )
    assert updated.primary_symbol == "ETH-USDT"  # futures separator, from the hint


def test_assets_filter_yields_only_the_requested_status() -> None:
    """`status is None or asset.status == status` -- filter yields the match set.

    Kills both survivors on the line: Or->And would yield nothing when a filter
    is given; Eq->NotEq would yield the complement. A None filter yields all.
    """
    catalog = AssetCatalog()
    catalog.create_asset(asset_id="a", name="A", primary_symbol="btcusdt")
    catalog.create_asset(asset_id="b", name="B", primary_symbol="ethusdt")
    catalog.mark_delisted("b")

    active = list(catalog.assets(status=AssetStatus.ACTIVE))
    assert [a.asset_id for a in active] == ["a"]
    assert all(a.status is AssetStatus.ACTIVE for a in active)

    delisted = list(catalog.assets(status=AssetStatus.DELISTED))
    assert [a.asset_id for a in delisted] == ["b"]

    # Negative control: no filter yields both.
    assert {a.asset_id for a in catalog.assets()} == {"a", "b"}


def _two_assets() -> AssetCatalog:
    catalog = AssetCatalog()
    catalog.create_asset(
        asset_id="btc", name="Bitcoin", primary_symbol="btcusdt",
        venue_symbols={"binance": "BTCUSDT"},
    )
    catalog.create_asset(
        asset_id="eth", name="Ether", primary_symbol="ethusdt",
        venue_symbols={"binance": "ETHUSDT"},
    )
    return catalog


def _snapshot(catalog: AssetCatalog) -> tuple:
    return (
        dict(catalog._symbol_index),
        {k: set(v) for k, v in catalog._historical_index.items()},
        {aid: (a.primary_symbol, dict(a.venue_symbols), set(a.historical_symbols))
         for aid, a in catalog._assets.items()},
    )


def test_register_conflict_leaves_catalog_unchanged() -> None:
    catalog = _two_assets()
    before = _snapshot(catalog)
    with pytest.raises(ValueError):
        catalog.create_asset(
            asset_id="sol", name="Sol", primary_symbol="solusdt",
            venue_symbols={"binance": "ETHUSDT"},  # taken by eth
        )
    assert _snapshot(catalog) == before


def test_update_primary_symbol_conflict_leaves_catalog_unchanged() -> None:
    catalog = _two_assets()
    before = _snapshot(catalog)
    with pytest.raises(ValueError):
        catalog.update_primary_symbol("btc", "ethusdt")  # eth's primary
    assert _snapshot(catalog) == before


def test_synchronize_venue_symbol_conflict_leaves_catalog_unchanged() -> None:
    catalog = _two_assets()
    before = _snapshot(catalog)
    with pytest.raises(ValueError):
        catalog.synchronize_venue_symbol("btc", "binance", "ETHUSDT")
    assert _snapshot(catalog) == before


def test_delist_then_reactivate_round_trip() -> None:
    catalog = _two_assets()
    asset = catalog.get("btc")
    when = datetime(2026, 1, 1, tzinfo=timezone.utc)
    asset.set_status(AssetStatus.DELISTED, when=when)
    assert asset.delisted_at == when
    asset.set_status(AssetStatus.ACTIVE)
    assert asset.status is AssetStatus.ACTIVE and asset.delisted_at is None
