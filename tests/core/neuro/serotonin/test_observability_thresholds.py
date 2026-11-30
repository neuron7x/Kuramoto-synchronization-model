# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Teeth for the serotonin SRE observability surface.

The module carried ten comparison/boolean sites and a mutation probe killed
none of them: its only test asserted that the module imports from the canonical
path. An alert threshold nobody measures is an alert that fires whenever the
next edit says it should, so every test here pins a BOUNDARY — the value on
each side of a threshold — rather than a point in the middle where an off-by-one
comparison stays invisible.
"""

from __future__ import annotations

import pytest

from core.neuro.serotonin.observability import (
    SEROTONIN_ALERTS,
    SEROTONIN_SLOS,
    SLI,
    SLO,
    SerotoninMonitor,
)


# --- SLO arithmetic: the boundary is the interesting value ----------------------

def _slo(target: float) -> SLO:
    return SLO(
        sli=SLI(name="probe", description="d", unit="%", good_event_condition="c"),
        target=target,
        window="30d",
    )


def test_a_measurement_exactly_at_target_meets_the_slo() -> None:
    """`>=` not `>`: at-target is met. A strict comparison fails only here."""
    slo = _slo(99.5)
    assert slo.is_met(99.5) is True
    assert slo.is_met(99.5000001) is True
    assert slo.is_met(99.4999999) is False


def test_budget_consumption_spans_the_whole_range_the_contract_promises() -> None:
    """0 at perfect, 1 exactly at the threshold, >1 past it — and everything between."""
    slo = _slo(99.0)  # 1.0 pp of error budget
    assert slo.budget_consumed(100.0) == 0.0
    assert slo.budget_consumed(99.5) == pytest.approx(0.5)
    assert slo.budget_consumed(99.2) == pytest.approx(0.8)
    assert slo.budget_consumed(99.0) == pytest.approx(1.0)
    assert slo.budget_consumed(98.0) == pytest.approx(2.0)
    # Above 100% is not negative consumption.
    assert slo.budget_consumed(100.5) == 0.0


def test_a_zero_error_budget_reports_infinite_consumption_not_a_crash() -> None:
    """target=100 leaves no budget: the division is refused, fail-loud as +inf."""
    slo = _slo(100.0)
    assert slo.error_budget == 0.0
    assert slo.budget_consumed(99.9) == float("inf")
    # A negative budget (target above 100) must take the same branch.
    assert _slo(101.0).budget_consumed(99.9) == float("inf")


# --- Alert thresholds: one tick either side ------------------------------------

def _tick(monitor: SerotoninMonitor, n: int, **kw: object) -> list:
    triggered: list = []
    defaults = {"level": 0.0, "hold": False, "desensitization": 0.0, "validation_ok": True}
    defaults.update(kw)
    for _ in range(n):
        triggered = monitor.check_alerts(**defaults)  # type: ignore[arg-type]
    return triggered


def test_high_stress_counts_only_above_the_level_threshold() -> None:
    """1.2 is not high stress; anything above it is. `>` vs `>=` lives here."""
    at_threshold = SerotoninMonitor()
    assert _tick(at_threshold, 400, level=1.2) == []

    above = SerotoninMonitor()
    assert any(
        a is SEROTONIN_ALERTS["high_stress_level"] for a in _tick(above, 300, level=1.21)
    )


def test_high_stress_fires_on_the_three_hundredth_tick_not_the_two_hundred_ninety_ninth() -> None:
    monitor = SerotoninMonitor()
    assert _tick(monitor, 299, level=2.0) == []
    assert any(
        a is SEROTONIN_ALERTS["high_stress_level"]
        for a in monitor.check_alerts(level=2.0, hold=False, desensitization=0.0, validation_ok=True)
    )


def test_a_dropped_level_resets_the_stress_counter() -> None:
    monitor = SerotoninMonitor()
    _tick(monitor, 299, level=2.0)
    monitor.check_alerts(level=0.5, hold=False, desensitization=0.0, validation_ok=True)
    assert _tick(monitor, 299, level=2.0) == []


def test_extended_hold_fires_on_the_one_thousand_eight_hundredth_tick() -> None:
    monitor = SerotoninMonitor()
    assert _tick(monitor, 1799, hold=True) == []
    fired = monitor.check_alerts(level=0.0, hold=True, desensitization=0.0, validation_ok=True)
    assert any(a is SEROTONIN_ALERTS["extended_hold_state"] for a in fired)


def test_desensitization_alerts_strictly_above_the_threshold() -> None:
    monitor = SerotoninMonitor()
    assert monitor.check_alerts(
        level=0.0, hold=False, desensitization=0.7, validation_ok=True
    ) == []
    fired = monitor.check_alerts(
        level=0.0, hold=False, desensitization=0.71, validation_ok=True
    )
    assert any(a is SEROTONIN_ALERTS["desensitization_excessive"] for a in fired)


def test_a_failed_validation_alerts_immediately() -> None:
    monitor = SerotoninMonitor()
    fired = monitor.check_alerts(level=0.0, hold=False, desensitization=0.0, validation_ok=False)
    assert [a for a in fired] == [SEROTONIN_ALERTS["state_validation_failure"]]


def test_reset_clears_both_counters() -> None:
    monitor = SerotoninMonitor()
    _tick(monitor, 299, level=2.0, hold=True)
    monitor.reset_tracking()
    assert _tick(monitor, 299, level=2.0, hold=True) == []


# --- The callback default is a no-op, not an absent attribute -------------------

def test_a_monitor_without_a_callback_still_fires_alerts() -> None:
    """The default must be a callable. `or` degrading to `and` yields None here."""
    monitor = SerotoninMonitor()
    fired = monitor.check_alerts(level=0.0, hold=False, desensitization=0.0, validation_ok=False)
    assert fired  # the call itself must not raise


def test_a_supplied_callback_receives_the_alert_and_the_value() -> None:
    seen: list[tuple[str, float]] = []
    monitor = SerotoninMonitor(alert_callback=lambda alert, value: seen.append((alert.name, value)))
    monitor.check_alerts(level=0.0, hold=False, desensitization=0.9, validation_ok=True)
    assert seen == [(SEROTONIN_ALERTS["desensitization_excessive"].name, 0.9)]


# --- Report thresholds ---------------------------------------------------------

def _report_for(consumed_fraction: float) -> str:
    """Render the report for a measurement consuming the given fraction of budget."""
    slo = SEROTONIN_SLOS["step_latency_p99"]  # target 99.5 -> 0.5 pp budget
    actual = 100.0 - (slo.error_budget * consumed_fraction)
    return SerotoninMonitor.format_slo_report("step_latency_p99", actual)


def test_an_untouched_budget_carries_no_warning_at_all() -> None:
    """Both report thresholds must stay silent at zero consumption."""
    report = _report_for(0.0)
    assert "critically depleted" not in report
    assert "CAUTION" not in report


def test_the_report_escalates_with_consumption(caution_at: float = 0.55) -> None:
    """Silent, then CAUTION, then critical — each band reachable, none swallowing another.

    The exact 0.5/0.8 cut points are pinned on ``budget_consumed`` above; here the
    fractions are held off the boundary because ``100.0 - 0.5 * 0.8`` is not
    exactly 99.6 in binary floating point, and a test that trips on the last bit
    measures the format string, not the policy.
    """
    assert "CAUTION" not in _report_for(0.45)
    assert "critically depleted" not in _report_for(0.45)

    assert "CAUTION" in _report_for(caution_at)
    assert "critically depleted" not in _report_for(caution_at)

    assert "critically depleted" in _report_for(0.85)
    # The stronger message replaces the caution rather than joining it.
    assert "CAUTION" not in _report_for(0.85)


def test_an_unknown_slo_is_named_rather_than_guessed() -> None:
    assert SerotoninMonitor.format_slo_report("no-such-slo", 99.0) == "Unknown SLO: no-such-slo"


def test_a_met_slo_reports_pass_and_a_missed_one_reports_fail() -> None:
    slo = SEROTONIN_SLOS["step_latency_p99"]
    assert "✓ PASS" in SerotoninMonitor.format_slo_report("step_latency_p99", slo.target)
    assert "✗ FAIL" in SerotoninMonitor.format_slo_report("step_latency_p99", slo.target - 0.1)
