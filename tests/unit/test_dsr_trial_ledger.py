"""Falsifiers for the honest Deflated-Sharpe trial ledger.

These tests pin the multiple-testing-accounting fix for the OFI-Ricci edge.
The headline DSR=15.1 was computed with n_trials=15 = regime + diurnal +
horizon sweeps only. The graph-construction degrees of freedom (correlation
threshold/window, curvature variant, symbol-universe size) were ALSO searched
and must enter the trial count. Under-counting trials inflates DSR.

The decisive test is ``test_graph_construction_dof_lowers_dsr``: adding the
four graph axes strictly raises the honest trial total AND strictly lowers the
DSR at fixed Sharpe and observations — preserving the negative evidence that
the headline figure was optimistic.

Deterministic, seed-free (the ledger and DSR are pure analytic functions).
"""

from __future__ import annotations

import pytest

from research.microstructure.robustness import (
    TrialLedger,
    deflated_sharpe,
    microstructure_trial_ledger,
)


def test_ledger_total_sums_entries_and_rejects_zero() -> None:
    """total == Σ counts; any count < 1 fails closed; empty ledger rejected."""
    ledger = TrialLedger(entries=(("a", 3), ("b", 5), ("c", 7)))
    assert ledger.total == 3 + 5 + 7 == 15
    # Serialisation round-trips the entries and the total honestly.
    as_dict = ledger.to_dict()
    assert as_dict == {"entries": {"a": 3, "b": 5, "c": 7}, "total": 15}

    with pytest.raises(ValueError, match="count=0 < 1"):
        TrialLedger(entries=(("a", 3), ("zero_axis", 0)))
    with pytest.raises(ValueError, match="count=-2 < 1"):
        TrialLedger(entries=(("neg_axis", -2),))
    with pytest.raises(ValueError, match="empty"):
        TrialLedger(entries=())


def test_constructor_sums_seven_axes() -> None:
    """microstructure_trial_ledger sums all seven declared search axes."""
    ledger = microstructure_trial_ledger(
        regime_quantiles=5,
        diurnal_variants=5,
        horizons=5,
        corr_thresholds=3,
        corr_windows=2,
        curvature_variants=2,
        symbol_universes=4,
    )
    assert ledger.total == 5 + 5 + 5 + 3 + 2 + 2 + 4 == 26
    assert [name for name, _ in ledger.entries] == [
        "regime_quantiles",
        "diurnal_variants",
        "horizons",
        "corr_thresholds",
        "corr_windows",
        "curvature_variants",
        "symbol_universes",
    ]


def test_dsr_monotone_nonincreasing_in_n_trials() -> None:
    """DSR is non-increasing as n_trials grows (mathematical core of honesty).

    More searched trials → larger expected max of noise t-stats → smaller
    deflated Sharpe. This is monotone non-increasing for fixed Sharpe and
    observations, and strictly decreasing across the swept range.

    The grid starts at n_trials=2: with a single trial the Blanchet-Scaillet
    expected-max term reduces to Φ⁻¹(1 − 1/1) = Φ⁻¹(0), which is undefined
    (the expected maximum of one draw is degenerate). The honest ledger has
    seven axes each ≥ 1, so the real path never produces n_trials=1 — testing
    it would assert against an undefined value, not the honesty property.
    """
    sharpe = 0.05
    n_obs = 400
    trial_grid = [2, 5, 15, 25]
    dsr_values = [
        deflated_sharpe(
            sharpe_observed=sharpe, n_trials=n, n_observations=n_obs
        ).deflated_sharpe
        for n in trial_grid
    ]
    for lower, higher in zip(dsr_values, dsr_values[1:]):
        assert higher <= lower, (
            f"DSR-MONOTONE VIOLATED: DSR rose {lower:.6f} -> {higher:.6f} "
            f"as n_trials grew. Expected non-increasing. "
            f"More trials must not inflate significance. "
            f"At sharpe={sharpe}, n_obs={n_obs}, grid={trial_grid}."
        )
    # Strictly decreasing across the full swept range (n=1 vs n=25).
    assert dsr_values[-1] < dsr_values[0], (
        f"DSR-STRICT VIOLATED: DSR(n=25)={dsr_values[-1]:.6f} not < "
        f"DSR(n=1)={dsr_values[0]:.6f}. Trial count must bite. "
        f"More trials must deflate the Sharpe. "
        f"At sharpe={sharpe}, n_obs={n_obs}."
    )


def test_graph_construction_dof_lowers_dsr() -> None:
    """THE WHOLE POINT: charging the graph-construction DOF lowers the DSR.

    ledger_optimistic counts only regime + diurnal + horizon (graph axes = 1,
    i.e. uncharged). ledger_honest charges all four graph axes. The honest
    total must exceed the optimistic total, and the DSR computed with the
    honest total must be strictly lower at fixed Sharpe and observations.
    This preserves the negative evidence that the headline DSR was inflated.
    """
    sharpe = 0.05
    n_obs = 400

    ledger_optimistic = microstructure_trial_ledger(
        regime_quantiles=5,
        diurnal_variants=5,
        horizons=5,
        corr_thresholds=1,
        corr_windows=1,
        curvature_variants=1,
        symbol_universes=1,
    )
    ledger_honest = microstructure_trial_ledger(
        regime_quantiles=5,
        diurnal_variants=5,
        horizons=5,
        corr_thresholds=3,
        corr_windows=3,
        curvature_variants=2,
        symbol_universes=3,
    )

    assert ledger_honest.total > ledger_optimistic.total, (
        f"LEDGER VIOLATED: honest total {ledger_honest.total} not > "
        f"optimistic total {ledger_optimistic.total}. "
        f"Charging graph-construction DOF must raise the trial count. "
        f"Honest entries={ledger_honest.to_dict()['entries']}."
    )

    dsr_optimistic = deflated_sharpe(
        sharpe_observed=sharpe,
        n_trials=ledger_optimistic.total,
        n_observations=n_obs,
    ).deflated_sharpe
    dsr_honest = deflated_sharpe(
        sharpe_observed=sharpe,
        n_trials=ledger_honest.total,
        n_observations=n_obs,
    ).deflated_sharpe

    assert dsr_honest < dsr_optimistic, (
        f"DSR-HONESTY VIOLATED: honest DSR={dsr_honest:.6f} not < "
        f"optimistic DSR={dsr_optimistic:.6f}. "
        f"Counting graph-construction DOF must deflate the DSR. "
        f"At sharpe={sharpe}, n_obs={n_obs}, "
        f"n_trials {ledger_optimistic.total} -> {ledger_honest.total}."
    )
