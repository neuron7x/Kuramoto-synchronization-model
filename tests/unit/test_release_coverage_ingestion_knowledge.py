# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Contracts for knowledge ingestion, index maintenance, and retrieval."""

import math
from dataclasses import replace
from datetime import datetime, timedelta, timezone, tzinfo

import pytest

from src.data.knowledge import validators
from src.data.knowledge.cache import AnswerCache
from src.data.knowledge.compression import SegmentCompressor
from src.data.knowledge.embeddings import EmbeddingProvider
from src.data.knowledge.indexer import BM25Index, HybridIndex, HybridIndexConfig, VectorIndex
from src.data.knowledge.models import Document, DocumentMetadata, IndexedSegment, SearchQuery
from src.data.knowledge.segmenter import SegmentationConfig
from src.data.knowledge.subsystem import KnowledgeSearchConfig, KnowledgeSearchSubsystem

NOW = datetime(2026, 1, 10, tzinfo=timezone.utc)


def _document(
    key: str,
    text: str,
    *,
    tags: tuple[str, ...] = (),
    updated_at: datetime = NOW,
    url: str | None = None,
    priority: float = 1.0,
) -> Document:
    return Document(
        DocumentMetadata(
            key,
            "archive",
            updated_at,
            updated_at,
            priority=priority,
            tags=tags,
            attributes={"url": url, "title": f"Document {key}"} if url is not None else {},
        ),
        text,
    )


def _indexed(
    key: str, text: str, vector: tuple[float, ...], shard: str = "default"
) -> IndexedSegment:
    document = _document(key, text)
    return IndexedSegment(key, key, shard, document.metadata, vector, text)


def test_bm25_replacement_removes_obsolete_tokens_and_updates_length() -> None:
    index = BM25Index()
    assert index.avg_document_length == 0
    assert index.search("   ") == []
    assert index.search("missing") == []
    index.upsert(_indexed("a", "rare common", (1, 0)))
    index.upsert(_indexed("b", "other common", (0, 1)))
    assert index.document_count == 2
    assert index.avg_document_length == 2
    assert index.search("RaRe missing") == [("a", pytest.approx(math.log(2)))]
    assert len(index.search("COMMON", limit=1)) == 1

    index.upsert(_indexed("a", "replacement", (1, 0)))
    assert index.search("rare") == []
    assert [key for key, _score in index.search("replacement")] == ["a"]
    assert index.avg_document_length == 1.5
    index.remove("a")
    index.remove("a")
    assert index.document_count == 1
    assert index.avg_document_length == 2
    assert [key for key, _score in index.search("common")] == ["b"]


def test_vector_cosine_is_scale_invariant_and_rejects_wrong_dimension() -> None:
    index = VectorIndex(dimension=2)
    assert index.search([2, 0]) == []
    index.upsert("aligned", [8, 0])
    index.upsert("orthogonal", [0, 3])
    index.upsert("opposed", [-2, 0])
    index.upsert("zero", [0, 0])
    assert index.search([4, 0]) == [
        ("aligned", 1.0),
        ("orthogonal", 0.0),
        ("zero", 0.0),
        ("opposed", -1.0),
    ]
    assert all(score == 0 for _, score in index.search([0, 0]))
    with pytest.raises(ValueError, match="expected 2"):
        index.upsert("aligned", [1, 2, 3])
    with pytest.raises(ValueError, match="expected 2"):
        index.search([10])
    assert index.search([1, 0], limit=1) == [("aligned", 1.0)]
    index.remove("aligned")
    assert all(key != "aligned" for key, _score in index.search([4, 0]))


@pytest.mark.parametrize(
    ("config", "message"),
    [
        (HybridIndexConfig(bm25_weight=0, vector_weight=0), "At least one weight"),
        (HybridIndexConfig(candidate_multiplier=0), "candidate_multiplier"),
    ],
)
def test_hybrid_index_rejects_degenerate_rank_config(
    config: HybridIndexConfig, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        HybridIndex(EmbeddingProvider(dimension=8), config)


def test_sharded_index_updates_selected_documents_and_preserves_others() -> None:
    provider = EmbeddingProvider(dimension=8)
    index = HybridIndex(provider, HybridIndexConfig(bm25_weight=1, vector_weight=0))
    vector = tuple(provider.embed("alpha"))
    main = _indexed("main", "alpha", vector, "west")
    old = replace(main, segment_id="old", text="obsolete")
    other = _indexed("other", "beta", vector, "east")
    report = index.maintenance([main, old, other])
    assert report.updated_segments == 3
    assert report.removed_segments == 0
    assert report.shards_touched == ["east", "west"]
    assert index.search("  ") == []
    assert index.search("alpha", limit=1)[0][0] == main

    replacement = replace(main, text="amended")
    report = index.maintenance([replacement], documents_replaced=["main"])
    assert report.updated_segments == 1
    assert report.removed_segments == 1
    assert dict(index.segments) == {"main": replacement, "other": other}
    assert index.search("amended", limit=1)[0][0] == replacement
    index.remove("missing")
    report = index.maintenance([], documents_replaced=["other"])
    assert report.removed_segments == 1
    assert set(index.segments) == {"main"}


def test_documents_flow_into_attributed_search_and_cache_invalidation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:
            return NOW.astimezone(tz) if tz is not None else NOW.replace(tzinfo=None)

    monkeypatch.setattr(validators, "datetime", FixedDatetime)
    knowledge = KnowledgeSearchSubsystem(
        KnowledgeSearchConfig(
            segmentation=SegmentationConfig(max_segment_tokens=3, overlap_tokens=0),
            embedding_dimension=16,
            cache_ttl_minutes=None,
            required_tags_by_query={"alpha": ["asset", "risk"]},
        )
    )
    documents = [
        _document(
            "current", "alpha beta gamma delta", tags=("asset",), url="https://example.test/data"
        ),
        _document(
            "stale",
            "alpha beta",
            updated_at=NOW - timedelta(days=10),
            url="https://example.test/stale",
        ),
        _document("invalid", "alpha risk", tags=("risk",), url="ftp://example.test/data"),
        _document("muted", "alpha other", priority=0, url="https://example.test/muted"),
    ]
    update = knowledge.update_documents(
        documents, references={"current": ["stale", "current", "missing"]}
    )
    assert update.invalid_links == ("invalid",)
    assert update.index_report.updated_segments == 5
    original = update.context.segments["current::0"]
    compressed = update.context.compressed_segments["current::0"]
    restored = SegmentCompressor().decompress(compressed)
    assert (restored.document_id, restored.text) == (original.document_id, original.text)
    assert knowledge.graph.references("current") == ("stale",)
    assert knowledge.graph.backlinks("stale") == ("current",)
    assert knowledge.graph.references("missing") == ()

    query = SearchQuery("alpha", tags=("asset",), freshness_horizon=1, limit=10)
    matches, completeness = knowledge.search(query)
    by_id = {item.document_id: item for item in matches}
    assert by_id.keys() == {"current", "invalid"}
    (citation,) = by_id["current"].citations
    assert (citation.url, citation.title, citation.accessed_at) == (
        "https://example.test/data",
        "Document current",
        NOW,
    )
    assert by_id["invalid"].citations == ()
    assert completeness.missing_tags == []
    assert completeness.stale_results == ()
    assert len(knowledge.cache) == 1
    cached, cached_report = knowledge.search(query)
    assert cached == matches
    assert cached_report == completeness

    removed = knowledge.update_documents([_document("invalid", "", url="ftp://example.test/data")])
    assert removed.index_report.removed_segments == 1
    assert len(knowledge.cache) == 0
    remaining, completeness = knowledge.search(query)
    assert {item.document_id for item in remaining} == {"current"}
    assert completeness.missing_tags == ["risk"]


def test_cache_evicts_least_recent_entry_and_expires_after_ttl() -> None:
    now = NOW.replace(tzinfo=None)
    ttl = timedelta(seconds=10)
    cache = AnswerCache(max_entries=2, ttl=ttl, clock=lambda: now)
    cache.set("recent", ())
    cache.set("evict", ())
    assert cache.get("recent") == ()
    cache.set("insert", ())
    assert cache.get("evict") is None
    assert len(cache) == cache.max_entries == 2
    assert cache.ttl == ttl
    now += ttl
    assert cache.get("recent") == ()
    now += timedelta(microseconds=1)
    assert cache.get("recent") is None
    cache.set("replacement", ())
    assert len(cache) == 1
    assert cache.get("insert") is None
    with pytest.raises(ValueError, match="max_entries must be positive"):
        AnswerCache(max_entries=0)
