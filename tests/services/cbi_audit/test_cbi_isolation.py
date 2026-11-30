#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""An auditor that can phone a model is an auditor that can be talked into a number.

Same discipline as the CDI core, for a sharper reason: this package's output is
a verdict about someone's business. If a verdict could depend on a generation,
its provenance would be unauditable — which is the failure the package exists
to name in other people's systems.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

CORE = Path(__file__).resolve().parents[3] / "services" / "cbi_audit"
MODULES = sorted(p for p in CORE.glob("*.py"))

ALLOWED = frozenset({"__future__", "dataclasses", "enum", "typing"})

FORBIDDEN = ("requests", "httpx", "urllib", "socket", "openai", "anthropic", "subprocess")


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
    return found


def test_the_module_set_is_not_empty() -> None:
    assert {p.name for p in MODULES} >= {
        "evidence.py",
        "ledger.py",
        "financial.py",
        "report.py",
        "self_audit.py",
    }


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
def test_the_auditor_imports_only_stdlib_and_itself(path: Path) -> None:
    external = {n for n in _imports(path) if n not in ALLOWED and n != "services"}
    assert external == set(), (
        f"{path.name} imports {sorted(external)}; a verdict about someone's business "
        "may not depend on anything that could be unavailable or non-deterministic"
    )


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
def test_no_network_or_model_vendor_is_named_anywhere(path: Path) -> None:
    source = path.read_text(encoding="utf-8").lower()
    hits = [needle for needle in FORBIDDEN if needle in source]
    assert hits == [], f"{path.name} mentions {hits}"


def test_the_allowlist_names_nothing_unused() -> None:
    used: set[str] = set()
    for path in MODULES:
        used |= _imports(path)
    assert ALLOWED - used - {"__future__"} == set()


def test_importing_the_auditor_pulls_in_no_third_party_module() -> None:
    before = set(sys.modules)
    import services.cbi_audit  # noqa: F401

    added = {n.split(".")[0] for n in set(sys.modules) - before}
    third = {
        n
        for n in added
        if n not in set(sys.stdlib_module_names) and n != "services" and not n.startswith("_")
    }
    assert third == set(), f"importing services.cbi_audit pulled in {sorted(third)}"
