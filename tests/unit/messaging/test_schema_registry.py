# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from core.messaging.schema_registry import (
    EventSchemaRegistry,
    SchemaCompatibilityError,
    SchemaFormat,
    SchemaFormatCoverageError,
    SchemaLintError,
    _field_name_index,
    _is_nullable,
    _normalise_avro_type,
)


def test_registry_loads_known_events() -> None:
    registry = EventSchemaRegistry.from_directory("schemas/events")
    assert "ticks" in set(registry.available_events())
    latest = registry.latest("ticks", SchemaFormat.AVRO)
    schema = latest.load()
    assert schema["name"] == "TickEvent"


def test_registry_exposes_subject_and_namespace() -> None:
    registry = EventSchemaRegistry.from_directory("schemas/events")
    assert registry.subject("ticks") == "geosync.market.ticks.v1_0_0"
    assert registry.namespace("ticks") == "geosync.events.marketdata.v1_0_0"


def test_format_coverage_requires_declared_formats(tmp_path: Path) -> None:
    source_dir = Path("schemas/events")
    target = tmp_path / "events"
    shutil.copytree(source_dir, target)

    registry_path = target / "registry.json"
    payload = json.loads(registry_path.read_text(encoding="utf-8"))
    payload["events"]["ticks"]["versions"][0].pop("json_schema", None)
    registry_path.write_text(json.dumps(payload), encoding="utf-8")

    registry = EventSchemaRegistry.from_directory(target)
    with pytest.raises(SchemaFormatCoverageError):
        registry.validate_format_coverage("ticks")
    with pytest.raises(SchemaFormatCoverageError):
        registry.validate_all()


def test_backward_compatibility_violation_detected(tmp_path: Path) -> None:
    source_dir = Path("schemas/events")
    target = tmp_path / "events"
    shutil.copytree(source_dir, target)

    tick_v1_path = target / "avro" / "v1.0.0" / "tick.avsc"
    tick_v2_path = target / "avro" / "v2.0.0" / "tick.avsc"
    tick_v2_path.parent.mkdir(parents=True, exist_ok=True)
    with tick_v1_path.open("r", encoding="utf-8") as handle:
        schema = json.load(handle)
    schema["fields"] = [field for field in schema["fields"] if field["name"] != "symbol"]
    with tick_v2_path.open("w", encoding="utf-8") as handle:
        json.dump(schema, handle)

    registry_path = target / "registry.json"
    registry_payload = json.loads(registry_path.read_text(encoding="utf-8"))
    registry_payload["events"]["ticks"]["versions"].append(
        {
            "version": "2.0.0",
            "avro": "avro/v2.0.0/tick.avsc",
            "protobuf": "../../libs/proto/events.proto",
        }
    )
    registry_path.write_text(json.dumps(registry_payload), encoding="utf-8")

    registry = EventSchemaRegistry.from_directory(target)
    with pytest.raises(SchemaCompatibilityError):
        registry.validate_backward_and_forward("ticks")


def test_forward_compatibility_allows_nullable_fields(tmp_path: Path) -> None:
    source_dir = Path("schemas/events")
    target = tmp_path / "events"
    shutil.copytree(source_dir, target)

    tick_v1_path = target / "avro" / "v1.0.0" / "tick.avsc"
    tick_v2_path = target / "avro" / "v2.0.0" / "tick.avsc"
    tick_v2_path.parent.mkdir(parents=True, exist_ok=True)

    with tick_v1_path.open("r", encoding="utf-8") as handle:
        schema = json.load(handle)
    schema["fields"].append({"name": "new_nullable", "type": ["null", "string"], "default": None})
    with tick_v2_path.open("w", encoding="utf-8") as handle:
        json.dump(schema, handle)

    registry_path = target / "registry.json"
    registry_payload = json.loads(registry_path.read_text(encoding="utf-8"))
    registry_payload["events"]["ticks"]["versions"].append(
        {
            "version": "2.0.0",
            "avro": "avro/v2.0.0/tick.avsc",
            "protobuf": "../../libs/proto/events.proto",
        }
    )
    registry_path.write_text(json.dumps(registry_payload), encoding="utf-8")

    registry = EventSchemaRegistry.from_directory(target)
    registry.validate_backward_and_forward("ticks")


def test_helper_normalises_complex_types() -> None:
    record_type = {
        "type": "record",
        "name": "Parent",
        "fields": [
            {
                "name": "child",
                "type": {"type": "record", "name": "Nested", "fields": []},
            },
        ],
    }
    enum_type = {"type": "enum", "name": "Direction", "symbols": ["BUY", "SELL"]}
    array_type = {"type": "array", "items": "string"}
    map_type = {"type": "map", "values": "int"}
    fixed_type = {"type": "fixed", "name": "Hash", "size": 32}

    assert _normalise_avro_type(record_type)[0] == "record"
    assert _normalise_avro_type(enum_type) == ("enum", "Direction", ("BUY", "SELL"))
    assert _normalise_avro_type(array_type) == ("array", ("string",))
    assert _normalise_avro_type(map_type) == ("map", ("int",))
    assert _normalise_avro_type(fixed_type) == ("fixed", "Hash", 32)

    schema = {
        "fields": [
            {"name": "optional", "type": ["null", "string"]},
            {"name": "required", "type": "double"},
        ]
    }
    index = _field_name_index(schema)
    assert set(index.keys()) == {"optional", "required"}
    assert _is_nullable(index["optional"]) is True
    assert _is_nullable(index["required"]) is False


def test_lint_detects_missing_avro_doc(tmp_path: Path) -> None:
    source_dir = Path("schemas/events")
    target = tmp_path / "events"
    shutil.copytree(source_dir, target)

    tick_path = target / "avro" / "v1.0.0" / "tick.avsc"
    payload = json.loads(tick_path.read_text(encoding="utf-8"))
    payload["fields"][0].pop("doc")
    tick_path.write_text(json.dumps(payload), encoding="utf-8")

    registry = EventSchemaRegistry.from_directory(target)
    with pytest.raises(SchemaLintError, match="field .* missing documentation"):
        registry.lint_event("ticks")


def test_lint_detects_json_schema_mismatch(tmp_path: Path) -> None:
    source_dir = Path("schemas/events")
    target = tmp_path / "events"
    shutil.copytree(source_dir, target)

    json_path = target / "json" / "1.0.0" / "ticks.schema.json"
    json_payload = json.loads(json_path.read_text(encoding="utf-8"))
    json_payload["properties"].pop("bid_price")
    json_path.write_text(json.dumps(json_payload), encoding="utf-8")

    registry = EventSchemaRegistry.from_directory(target)
    with pytest.raises(SchemaLintError, match="JSON schema mismatch"):
        registry.lint_event("ticks")


def test_catalogue_exposes_event_versions() -> None:
    registry = EventSchemaRegistry.from_directory("schemas/events")
    catalogue = registry.catalogue()
    assert "ticks" in catalogue
    tick_entry = catalogue["ticks"]
    assert tick_entry["latest"] == "1.0.0"
    assert tick_entry["versions"][0]["formats"] == [
        "avro",
        "json_schema",
        "protobuf",
    ]


@pytest.fixture
def quote_contract(tmp_path):
    """A documented record with both required and nullable fields."""
    avro = {
        "type": "record",
        "name": "Quote",
        "doc": "One quote sample",
        "fields": [
            {"name": "schema_version", "type": "string", "doc": "Version"},
            {"name": "price", "type": "double", "doc": "Price"},
            {"name": "note", "type": ["null", "string"], "doc": "Annotation", "default": None},
        ],
    }
    json_record = {
        "required": ["schema_version", "price"],
        "properties": {
            "schema_version": {"type": "string", "description": "Version"},
            "price": {"type": "number", "description": "Price"},
            "note": {"type": ["null", "string"], "description": "Annotation"},
        },
        "$defs": {
            "meta": {
                "type": "object",
                "description": "Record metadata",
                "properties": {"source": {"type": "string", "description": "Origin"}},
            }
        },
    }
    descriptor = {
        "events": {
            "quotes": {
                "subject": "quotes.value",
                "namespace": "fixture.quotes",
                "versions": [
                    {
                        "version": "1.0.0",
                        "avro": "quote.avsc",
                        "json_schema": "quote.json",
                        "protobuf": "quote.proto",
                    }
                ],
            },
            "undeclared": {"versions": []},
        }
    }
    for filename, record in (
        ("quote.avsc", avro),
        ("quote.json", json_record),
        ("registry.json", descriptor),
    ):
        (tmp_path / filename).write_text(json.dumps(record), encoding="utf-8")
    (tmp_path / "quote.proto").write_text("message QuoteV1 {}\n", encoding="utf-8")
    return tmp_path


def test_registry_never_falls_back_to_an_unrequested_type_or_version(quote_contract):
    registry = EventSchemaRegistry.from_directory(quote_contract)
    registry.lint_event("quotes")
    assert registry.base_path == quote_contract
    assert [str(v) for v in registry.versions("quotes")] == ["1.0.0"]
    assert registry.get("quotes", SchemaFormat.JSON, "1.0.0").path.name == "quote.json"
    assert registry.get("quotes", SchemaFormat.AVRO).load()["name"] == "Quote"
    assert registry.subject("quotes", "1.0.0") == "quotes.value"
    assert registry.namespace("quotes", "1.0.0") == "fixture.quotes"
    with pytest.raises(ValueError, match="Unsupported load"):
        registry.get("quotes", SchemaFormat.PROTOBUF, "1.0.0").load()
    for resolver in (
        registry.versions,
        registry.subject,
        registry.namespace,
        registry.validate_format_coverage,
    ):
        with pytest.raises(KeyError, match="Unknown event"):
            resolver("not-in-registry")
    with pytest.raises(KeyError, match="not registered"):
        registry.get("quotes", SchemaFormat.AVRO, "2.0.0")
    with pytest.raises(KeyError, match="Unknown event"):
        registry.get("not-in-registry", SchemaFormat.AVRO, "1.0.0")
    with pytest.raises(KeyError, match="No subject"):
        registry.subject("quotes", "2.0.0")
    with pytest.raises(KeyError, match="No namespace"):
        registry.namespace("quotes", "2.0.0")
    with pytest.raises(KeyError, match="No json_schema"):
        registry.get("undeclared", SchemaFormat.JSON)
    with pytest.raises(SchemaLintError, match="No Avro schema"):
        registry.lint_event("undeclared")
    registry.validate_format_coverage("undeclared")
    registry.validate_backward_and_forward("undeclared")


@pytest.mark.parametrize(
    ("filename", "change", "reason"),
    [
        ("quote.avsc", lambda doc: doc.update(type="array"), "must be an Avro record"),
        ("quote.avsc", lambda doc: doc.pop("doc"), "record 'Quote' missing documentation"),
        ("quote.avsc", lambda doc: doc.update(fields=[]), "defines no fields"),
        ("quote.avsc", lambda doc: doc["fields"].pop(0), "missing 'schema_version'"),
        ("quote.avsc", lambda doc: doc["fields"][0].update(type="long"), "must be a string"),
        ("quote.avsc", lambda doc: doc["fields"][1].pop("name"), "unnamed field"),
        ("quote.avsc", lambda doc: doc["fields"][2].pop("default"), "nullable but lacks a default"),
        ("quote.json", lambda doc: doc.update(properties=[]), "missing object properties"),
        (
            "quote.json",
            lambda doc: doc["required"].append("note"),
            "optional field 'note' as required",
        ),
        (
            "quote.json",
            lambda doc: doc["required"].remove("price"),
            "missing required field 'price'",
        ),
        (
            "quote.json",
            lambda doc: doc["properties"].update(price=False),
            "'price' must be an object",
        ),
        (
            "quote.json",
            lambda doc: doc["properties"]["price"].pop("description"),
            "'price' missing description",
        ),
        ("quote.json", lambda doc: doc["$defs"].update(meta=False), "'meta' must be an object"),
        (
            "quote.json",
            lambda doc: doc["$defs"]["meta"].pop("description"),
            "'meta' missing description",
        ),
        (
            "quote.json",
            lambda doc: doc["$defs"]["meta"]["properties"]["source"].pop("description"),
            r"'meta\.source' missing description",
        ),
    ],
)
def test_schema_lint_rejects_single_contract_defects(quote_contract, filename, change, reason):
    schema_path = quote_contract / filename
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    change(schema)
    schema_path.write_text(json.dumps(schema), encoding="utf-8")
    registry = EventSchemaRegistry.from_directory(quote_contract)
    with pytest.raises(SchemaLintError, match=reason):
        registry.lint_event("quotes")


def test_schema_lint_requires_matching_protobuf_message_version(quote_contract):
    (quote_contract / "quote.proto").write_text("message QuoteV2 {}\n", encoding="utf-8")
    registry = EventSchemaRegistry.from_directory(quote_contract)
    with pytest.raises(SchemaLintError, match="missing 'message QuoteV1'"):
        registry.lint_event("quotes")


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (
            lambda fields: fields[1].update(type="string"),
            "Backward compatibility broken for field 'price'",
        ),
        (
            lambda fields: fields.append({"name": "venue", "type": "string"}),
            "Forward compatibility broken: new field 'venue'",
        ),
    ],
)
def test_version_history_blocks_type_drift_and_new_required_fields(quote_contract, change, reason):
    descriptor_path = quote_contract / "registry.json"
    descriptor = json.loads(descriptor_path.read_text(encoding="utf-8"))
    descriptor["events"]["quotes"]["versions"].append({"version": "2.0.0", "avro": "quote-v2.avsc"})
    descriptor_path.write_text(json.dumps(descriptor), encoding="utf-8")
    schema = json.loads((quote_contract / "quote.avsc").read_text(encoding="utf-8"))
    change(schema["fields"])
    (quote_contract / "quote-v2.avsc").write_text(json.dumps(schema), encoding="utf-8")
    registry = EventSchemaRegistry.from_directory(quote_contract)
    with pytest.raises(KeyError, match="No json_schema schema"):
        registry.get("quotes", SchemaFormat.JSON, "2.0.0")
    with pytest.raises(SchemaFormatCoverageError, match="Format coverage mismatch"):
        registry.validate_format_coverage("quotes")
    with pytest.raises(SchemaCompatibilityError, match=reason):
        registry.validate_backward_and_forward("quotes")
