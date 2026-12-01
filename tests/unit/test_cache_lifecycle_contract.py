# Copyright (c) 2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Expiry, regional isolation and eviction witnesses for the cache layers."""

import numpy as np
import pytest

from core.utils import cache as module
from core.utils.cache import (
    AdaptiveTTLStrategy,
    CacheMetrics,
    InMemoryCacheLayer,
    LFUEvictionPolicy,
    LRUEvictionPolicy,
    MultiTierCache,
    VectorIndexLayer,
)


def _layer(metrics, name="hot", *, policy=None, capacity=2):
    return InMemoryCacheLayer(
        name,
        max_entries=capacity,
        ttl_strategy=AdaptiveTTLStrategy(base_ttl=10, max_ttl=15, hot_hit_threshold=2),
        eviction_policy=policy or LRUEvictionPolicy(),
        region="quotes",
        metrics=metrics,
    )


def test_lfu_keeps_frequent_entries_over_a_new_insert():
    layer = _layer(CacheMetrics(), policy=LFUEvictionPolicy())
    layer.set("frequent", 1)
    layer.set("recent", 2)
    assert layer.get("frequent") == 1
    assert layer.get("frequent") == 1
    assert layer.get("recent") == 2
    layer.set("fresh", 3)

    assert layer.get("frequent") == 1
    assert layer.get("recent") == 2
    assert layer.get("fresh") is None


@pytest.mark.parametrize("policy_type", [LRUEvictionPolicy, LFUEvictionPolicy])
def test_eviction_metadata_drops_removed_and_compacted_keys(policy_type):
    policy = policy_type()
    for key in ("obsolete", "older", "newer", "removed"):
        policy.on_insert(key)
    policy.on_remove("removed")
    policy.on_access("removed")
    policy.on_access("newer")
    policy.compact(["older", "newer"])
    assert policy.choose_eviction_candidates(10) == ["older", "newer"]
    assert policy.choose_eviction_candidates(10) == []


def test_ttl_expires_at_the_boundary_and_compaction_cannot_revive_entries(monkeypatch):
    now = 100.0
    monkeypatch.setattr(module, "monotonic", lambda: now)
    metrics = CacheMetrics()
    cache = MultiTierCache(metrics=metrics)
    hot = _layer(metrics)
    warm = _layer(metrics, "warm")
    cache.register_region("quotes", layers=[hot, warm])
    cache.set("xau", 123, region="quotes", metadata={"hits": 3})
    cache.set("eth", 10, region="quotes", metadata={"seconds_since_last_access": 11})

    now = 104.0
    assert cache.get("eth", region="quotes") == 10
    now = 105.0
    assert cache.get("eth", region="quotes") is None
    now = 114.0
    cache.compact()
    assert cache.get("xau", region="quotes") == 123
    now = 115.0
    cache.compact()
    assert hot.get("xau") is None
    assert warm.get("xau") is None


def test_regional_invalidation_removes_every_copy():
    metrics = CacheMetrics()
    cache = MultiTierCache(metrics=metrics)
    hot, warm = _layer(metrics), _layer(metrics, "warm")
    with pytest.raises(ValueError, match="region mismatch"):
        cache.register_region("other", layers=[warm])

    cache.warmup_region("other")
    cache.invalidate("xau", region="other")
    with pytest.raises(KeyError, match="other"):
        cache.get("xau", region="other")
    with pytest.raises(KeyError, match="other"):
        cache.set("xau", 99, region="other")

    cache.register_region("quotes", layers=[hot, warm])
    cache.set("xau", 99, region="quotes")
    assert warm.get("xau") == 99
    cache.invalidate("xau", region="quotes")
    assert warm.get("xau") is None
    assert hot.get("xau") is None


def test_cache_telemetry_counts_misses_and_filters_under_sampled_regions():
    metrics = CacheMetrics()
    cache = MultiTierCache(metrics=metrics)
    for region, hit, miss in (("quotes", 1, 3), ("orders", 2, 0), ("thin", 0, 1)):
        for _ in range(hit):
            metrics.record_hit("hot", region)
        for _ in range(miss):
            metrics.record_miss("hot", region)

    assert cache.region_hit_rate("quotes") == 0.25
    assert cache.observe()["hot"] == {
        "quotes_hits": 1,
        "quotes_misses": 3,
        "quotes_hit_rate": 0.25,
        "orders_hits": 2,
        "orders_hit_rate": 1.0,
        "thin_misses": 1,
    }
    assert cache.control_cold_regions(threshold=0.5, min_requests=2) == ["quotes"]


def test_vector_warmup_selects_by_distance_and_returned_metadata_are_isolated():
    metrics = CacheMetrics()
    vectors = VectorIndexLayer(
        region="semantic", metrics=metrics, similarity="euclidean", max_records=None
    )
    point = np.array([0.0, 0.0])
    assert vectors.query(point) == []
    vectors.warmup(
        [
            ("near", np.array([0.0, 1.0]), "N", {"group": "base"}),
            ("far", np.array([0.0, 3.0]), "F", None),
        ]
    )
    assert vectors.query(point, min_score=-0.5) == []
    [(value, score, metadata)] = vectors.query(point, min_score=-1.5)
    assert (value, score, metadata) == ("N", -1.0, {"group": "base"})
    metadata["group"] = "modified"
    assert vectors.query(point, min_score=-1.5)[0][2] == {"group": "base"}
    assert metrics.misses[("vector_index", "semantic")] == 2

    with pytest.raises(ValueError, match="positive"):
        vectors.compact(max_records=0)
    with pytest.raises(ValueError, match="positive"):
        VectorIndexLayer(region="semantic", metrics=metrics, max_records=0)
