# SPDX-License-Identifier: MIT
"""BacktestReport.to_dict must serialise a report that contains risk events."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from core.strategies.fete_runtime import BacktestReport, RiskEvent


def _report(events: list[RiskEvent]) -> BacktestReport:
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    t1 = datetime(2026, 1, 2, tzinfo=timezone.utc)
    return BacktestReport(
        symbol="X",
        start=t0,
        end=t1,
        start_equity=100.0,
        final_equity=99.0,
        total_return=-0.01,
        annual_return=-0.5,
        volatility=0.1,
        sharpe=-1.0,
        max_drawdown=0.02,
        num_trades=0,
        win_trades=0,
        win_rate=0.0,
        profit_factor=0.0,
        audit={},
        equity_curve=[(t0, 100.0), (t1, 99.0)],
        trades=[],
        risk_events=events,
        portfolio={},
    )


def test_report_with_risk_events_serialises_to_json() -> None:
    """Used to raise AttributeError: RiskEvent is slots=True and has no __dict__."""
    ts = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
    payload = _report([RiskEvent(timestamp=ts, code="DD_LIMIT", message="drawdown cap hit")])
    out = payload.to_dict()
    assert out["risk_events"] == [
        {"timestamp": ts.isoformat(), "code": "DD_LIMIT", "message": "drawdown cap hit"}
    ]
    json.dumps(out)  # JSON-friendly end to end


def test_report_without_risk_events_is_unchanged() -> None:
    assert _report([]).to_dict()["risk_events"] == []
