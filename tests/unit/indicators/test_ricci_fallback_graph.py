# SPDX-License-Identifier: MIT
"""The networkx-free fallback graph in core.indicators.ricci must count like networkx."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import networkx as nx
import pytest

_SRC = Path(__file__).resolve().parents[3] / "core" / "indicators" / "ricci.py"


@pytest.fixture()
def fallback_module(monkeypatch: pytest.MonkeyPatch):
    import builtins

    real_import = builtins.__import__

    def _no_networkx(name, *args, **kwargs):
        if name == "networkx" or name.startswith("networkx."):
            raise ImportError("networkx hidden for the fallback probe")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _no_networkx)  # force the fallback branch
    spec = importlib.util.spec_from_file_location("core.indicators._ricci_fallback_probe", _SRC)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    # @dataclass(slots=True) resolves its class's module through sys.modules.
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    assert hasattr(module, "_SimpleGraph"), "fallback branch not taken"
    return module


def test_fallback_edge_count_matches_networkx_with_a_self_loop(fallback_module) -> None:
    edges = [(0, 1), (1, 2), (2, 2)]
    simple = fallback_module._SimpleGraph()
    reference = nx.Graph()
    for u, v in edges:
        simple.add_edge(u, v)
        reference.add_edge(u, v)
    assert simple.number_of_edges() == reference.number_of_edges() == 3
