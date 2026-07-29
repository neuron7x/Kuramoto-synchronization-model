#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""The core must not be able to call a model, a network, or a clock it does not own.

This is the architectural claim in ARCHITECTURE.md §1 turned into a check that can
fail. Stated as prose it decays the first time somebody adds `import httpx` to
close a deadline; stated here, that import fails CI.

An LLM outage must not be able to change a single status transition. The only way
to keep that true is to make the dependency impossible rather than discouraged.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

CORE = Path(__file__).resolve().parents[3] / "services" / "cdi"
MODULES = sorted(p for p in CORE.glob("*.py"))

#: Everything the invariant path is allowed to reach for. Deliberately short.
ALLOWED = frozenset(
    {
        "__future__",
        "dataclasses",
        "datetime",
        "enum",
        "hashlib",
        "json",
        "re",
        "typing",
    }
)

#: Names that would let the core do something it must never do.
FORBIDDEN_SUBSTRINGS = (
    "requests",
    "httpx",
    "urllib",
    "socket",
    "http",
    "openai",
    "anthropic",
    "boto",
    "sqlalchemy",
    "psycopg",
    "subprocess",
    "os.system",
)


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
    return found


def test_the_core_is_not_empty_so_this_gate_is_not_vacuous() -> None:
    """A file-walking check that walks zero files passes for the wrong reason."""
    assert len(MODULES) >= 4
    assert {p.name for p in MODULES} >= {"model.py", "registry.py", "policy.py", "packet.py"}


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
def test_core_modules_import_only_stdlib_and_each_other(path: Path) -> None:
    external = {name for name in _imports(path) if name not in ALLOWED and name != "services"}
    assert external == set(), (
        f"{path.name} imports {sorted(external)}; the CDI core is stdlib-only so that "
        "no third-party outage or model call can alter a status transition"
    )


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
def test_no_network_model_or_shell_reference_anywhere_in_the_core(path: Path) -> None:
    source = path.read_text(encoding="utf-8").lower()
    # Comments and docstrings are searched too: a commented-out network call is a
    # rehearsal for an uncommented one.
    hits = [needle for needle in FORBIDDEN_SUBSTRINGS if needle in source]
    assert hits == [], f"{path.name} mentions {hits}; L1 may not reach outside the process"


def test_the_stdlib_allowlist_is_actually_exercised() -> None:
    """If the allowlist named modules nobody imports, it would prove nothing."""
    used: set[str] = set()
    for path in MODULES:
        used |= _imports(path)
    unused = ALLOWED - used - {"__future__"}
    assert unused == set(), f"allowlist entries nobody imports: {sorted(unused)}"


def test_importing_the_core_pulls_in_no_third_party_module() -> None:
    """The static check above can be defeated by a runtime import; this catches that."""
    before = set(sys.modules)
    import services.cdi  # noqa: F401  (the import IS the assertion)

    added = {name.split(".")[0] for name in set(sys.modules) - before}
    stdlib = set(sys.stdlib_module_names)
    third_party = {n for n in added if n not in stdlib and n != "services" and not n.startswith("_")}
    assert third_party == set(), f"importing services.cdi pulled in {sorted(third_party)}"
