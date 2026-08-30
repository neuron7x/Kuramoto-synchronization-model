# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Execution guard for the scripts under ``bench/``.

``bench/`` held a benchmark that had rotted: ``bench_indicators.run_ricci``
called ``mean_ricci`` with a raw ``np.ndarray`` while ``mean_ricci`` takes an
``nx.Graph``, so every run died with ``AttributeError: 'numpy.ndarray' object
has no attribute 'number_of_edges'``. Nothing in ``tests/`` ever executed those
scripts, so the breakage was invisible for as long as it existed.

These tests run each script as a subprocess with the smallest legal workload
and assert a zero exit code plus one output line per benchmarked unit. They
measure nothing — timings are not asserted — they only prove the benchmarks
still run and still cover every unit they claim to cover.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT: Path = Path(__file__).resolve().parents[2]
_BENCH_DIR: Path = _REPO_ROOT / "bench"

_INDICATOR_UNITS: tuple[str, ...] = (
    "entropy",
    "hurst_exponent",
    "compute_phase",
    "mean_ricci",
)
_PIPELINE_UNITS: tuple[str, ...] = (
    "normalize_df",
    "ricci_feature",
    "strategy_simulation",
    "matching_engine_submit",
)


def _run(script: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed argv, no shell
        [sys.executable, str(_BENCH_DIR / script), *args],
        cwd=_REPO_ROOT,
        env={"PYTHONPATH": str(_REPO_ROOT), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        timeout=900,
    )


@pytest.mark.slow
def test_bench_indicators_runs_and_covers_every_unit() -> None:
    """``bench_indicators.py`` exits 0 and reports all four indicators."""
    result = _run("bench_indicators.py", "--repeat", "1", "--warmup", "0")

    assert result.returncode == 0, (
        f"bench/bench_indicators.py exited {result.returncode}\n"
        f"--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
    )
    missing = [unit for unit in _INDICATOR_UNITS if unit not in result.stdout]
    assert not missing, (
        f"bench/bench_indicators.py produced no line for {missing}; "
        f"a unit that stops printing is a unit that stopped being benchmarked\n"
        f"--- stdout ---\n{result.stdout}"
    )


@pytest.mark.slow
def test_bench_pipeline_runs_and_covers_every_unit() -> None:
    """``bench_pipeline.py`` exits 0 and reports all four pipeline stages."""
    result = _run("bench_pipeline.py")

    assert result.returncode == 0, (
        f"bench/bench_pipeline.py exited {result.returncode}\n"
        f"--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
    )
    missing = [unit for unit in _PIPELINE_UNITS if unit not in result.stdout]
    assert not missing, (
        f"bench/bench_pipeline.py produced no line for {missing}\n"
        f"--- stdout ---\n{result.stdout}"
    )
