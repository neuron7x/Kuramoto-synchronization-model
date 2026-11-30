"""Shadow runner operational contracts using synthetic input and isolated output."""

from __future__ import annotations

import csv
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

REPO = Path(__file__).resolve().parents[2]
RUNNER = REPO / "scripts" / "run_cross_asset_kuramoto_shadow.py"
RUNNER_MODULE = "scripts.run_cross_asset_kuramoto_shadow"
SYNTHETIC_ASSETS = ("btc_usdt", "eth_usdt", "spy", "qqq", "gld", "tlt", "dxy", "vix")

REQUIRED_DAILY_FILES = (
    "run_manifest.json",
    "signal_snapshot.csv",
    "target_weights.csv",
    "turnover.csv",
    "cost_estimate.csv",
    "realized_pnl.csv",
    "invariant_status.csv",
    "pipeline_status.csv",
    "run_log.txt",
)


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """Create independent, seeded price paths for the operational tests."""
    data = tmp_path / "synthetic_prices"
    data.mkdir()
    dates = pd.bdate_range("2000-01-03", periods=256)
    rng = np.random.default_rng(42)
    for asset in SYNTHETIC_ASSETS:
        prices = 100.0 * np.exp(np.cumsum(rng.normal(0.0, 0.01, len(dates))))
        with (data / f"{asset}_1d.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(("timestamp", "close"))
            writer.writerows(zip(dates.strftime("%Y-%m-%d"), prices, strict=True))
    return tmp_path


def _run_runner(workspace: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    # The frozen runner has no artifact-directory flag. Redirect its output
    # and paper-state paths in the child while retaining its real CLI and lock.
    isolated_entrypoint = """
import sys
from pathlib import Path
from scripts import run_cross_asset_kuramoto_shadow as runner

root = Path(sys.argv[1])
runner.SHADOW_DIR = root / "shadow"
runner.DAILY_ROOT = runner.SHADOW_DIR / "daily"
runner.INCIDENTS = runner.SHADOW_DIR / "operational_incidents.csv"
runner.LIVE_STATE = runner.SHADOW_DIR / "LIVE_STATE.json"
runner.PAPER_STATE = root / "paper_state"
raise SystemExit(runner.main(["--data-dir", str(root / "synthetic_prices"), *sys.argv[2:]]))
"""
    return subprocess.run(
        [sys.executable, "-c", isolated_entrypoint, str(workspace), *extra],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        check=False,
    )


def test_runner_invokes_as_module_from_checkout() -> None:
    completed = subprocess.run(
        [sys.executable, "-m", RUNNER_MODULE, "--help"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert "--data-dir" in completed.stdout and "--verify-only" in completed.stdout


def test_verify_only_exits_0(workspace: Path) -> None:
    completed = _run_runner(workspace, "--verify-only")
    assert completed.returncode == 0, completed.stderr
    assert "verify-only: OK" in completed.stdout
    assert list((workspace / "shadow" / "daily").iterdir()) == []
    assert not (workspace / "shadow" / "LIVE_STATE.json").exists()


def test_daily_run_creates_all_required_files(workspace: Path) -> None:
    completed = _run_runner(workspace)
    assert completed.returncode == 0, completed.stderr
    manifest = json.loads(completed.stdout)
    (run,) = (workspace / "shadow" / "daily").iterdir()
    assert run.name == manifest["run_date"]
    for name in REQUIRED_DAILY_FILES:
        assert (run / name).stat().st_size > 0, f"empty artifact {name}"
    assert json.loads((run / "run_manifest.json").read_text(encoding="utf-8")) == manifest
    assert manifest["paper_state_seen"] is False
    assert math.isfinite(manifest["R_last"])


def test_daily_runner_is_idempotent(workspace: Path) -> None:
    first = _run_runner(workspace)
    assert first.returncode == 0, first.stderr
    daily = workspace / "shadow" / "daily"
    (run,) = daily.iterdir()
    second = _run_runner(workspace)
    assert second.returncode == 0, second.stderr
    assert "already written; idempotent no-op" in second.stdout
    assert list(daily.iterdir()) == [run]


def test_daily_runner_never_overwrites_existing_artifact(workspace: Path) -> None:
    """Re-running appends only to the audit log, preserving each completed artifact."""
    first = _run_runner(workspace)
    assert first.returncode == 0, first.stderr
    (run,) = (workspace / "shadow" / "daily").iterdir()
    payloads = tuple(run / name for name in REQUIRED_DAILY_FILES if name != "run_log.txt")
    before = {path: path.read_bytes() for path in payloads}
    audit_log = run / "run_log.txt"
    audit_before = audit_log.read_bytes()
    second = _run_runner(workspace)
    assert second.returncode == 0, second.stderr
    assert {path: path.read_bytes() for path in payloads} == before
    audit_after = audit_log.read_bytes()
    assert audit_after.startswith(audit_before) and b"idempotent call:" in audit_after


def test_missing_asset_does_not_publish_run(workspace: Path) -> None:
    (workspace / "synthetic_prices" / "btc_usdt_1d.csv").unlink()
    completed = _run_runner(workspace)
    assert completed.returncode == 2, completed.stderr
    assert list((workspace / "shadow" / "daily").iterdir()) == []
    assert not (workspace / "shadow" / "LIVE_STATE.json").exists()
    with (workspace / "shadow" / "operational_incidents.csv").open(
        encoding="utf-8", newline=""
    ) as handle:
        (incident,) = csv.DictReader(handle)
    assert incident["incident_type"] == "missing_asset"
    assert "BTC" in incident["description"]


def test_runner_module_imports_from_core_only() -> None:
    """AST scan: runner must not import from backtest/execution/strategies."""
    import ast

    text = RUNNER.read_text()
    tree = ast.parse(text)
    forbidden = {"backtest", "execution", "strategies"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            root = node.module.split(".")[0]
            assert root not in forbidden, f"forbidden import from {node.module}"
        elif isinstance(node, ast.Import):
            for a in node.names:
                root = a.name.split(".")[0]
                assert root not in forbidden, f"forbidden import {a.name}"
