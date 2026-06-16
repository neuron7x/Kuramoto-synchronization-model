#!/usr/bin/env python3
"""Robustness CLI — bootstrap CI / DSR / ADF / MI on the Ricci edge.

Consumes one L2 substrate; produces a robustness JSON that answers:
    R1 — block-bootstrap 95 % CI on IC
    R2 — deflated Sharpe ratio vs multiple-testing
    R3 — ADF stationarity test on κ_min
    R4 — mutual information between κ_min and fwd-return
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np

from core.utils.logging import get_logger
from research.microstructure.killtest import (
    _forward_log_return,
    cross_sectional_ricci_signal,
)
from research.microstructure.l2_cli import (
    SubstrateError,
    add_common_args,
    load_substrate,
    setup_logging,
)
from research.microstructure.robustness import (
    DEFAULT_BLOCK_SIZE,
    DEFAULT_MI_BINS,
    DEFAULT_N_BOOTSTRAPS,
    adf_stationarity,
    block_bootstrap_ic,
    deflated_sharpe,
    microstructure_trial_ledger,
    mutual_information,
)

_log = logging.getLogger("l2_robustness")
# StructuredLogger (kwargs-only, no %-format) for the auditable ledger event.
_slog = get_logger("l2_robustness.trial_ledger")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_common_args(parser, output_default=Path("results/L2_ROBUSTNESS.json"))
    parser.add_argument("--horizon-sec", type=int, default=180)
    parser.add_argument("--block-size", type=int, default=DEFAULT_BLOCK_SIZE)
    parser.add_argument("--n-bootstraps", type=int, default=DEFAULT_N_BOOTSTRAPS)
    parser.add_argument("--mi-bins", type=int, default=DEFAULT_MI_BINS)
    # --- Declared multiple-testing search cardinalities -------------------
    # The honest n_trials fed to DSR is the SUM of every independent sweep
    # axis searched during signal discovery (Lopez de Prado 2014). These
    # defaults reproduce the legacy n_trials=15 (regime + diurnal + horizon)
    # PLUS the four graph-construction degrees of freedom that were also
    # searched (correlation threshold/window, curvature variant, universe).
    parser.add_argument(
        "--regime-quantiles",
        type=int,
        default=5,
        help="Number of regime-quantile sweep points searched (DSR trial axis).",
    )
    parser.add_argument(
        "--diurnal-variants",
        type=int,
        default=5,
        help="Number of diurnal-bucket variants searched (DSR trial axis).",
    )
    parser.add_argument(
        "--horizons",
        type=int,
        default=5,
        help="Number of forward horizons searched (DSR trial axis).",
    )
    parser.add_argument(
        "--corr-thresholds",
        type=int,
        default=1,
        help="Number of correlation thresholds searched for graph edges "
        "(graph-construction DOF). Default 1 = optimistic; set the true "
        "searched cardinality for an honest DSR.",
    )
    parser.add_argument(
        "--corr-windows",
        type=int,
        default=1,
        help="Number of correlation-window lengths searched "
        "(graph-construction DOF). Default 1 = optimistic.",
    )
    parser.add_argument(
        "--curvature-variants",
        type=int,
        default=1,
        help="Number of curvature variants searched (Forman vs Ollivier = 2) "
        "(graph-construction DOF). Default 1 = optimistic; honest value is 2.",
    )
    parser.add_argument(
        "--symbol-universes",
        type=int,
        default=1,
        help="Number of symbol-universe sizes searched "
        "(graph-construction DOF). Default 1 = optimistic.",
    )
    parser.add_argument(
        "--sharpe-observed",
        type=float,
        default=0.276,
        help="Observed Sharpe per-trade for DSR. Default taken from "
        "REGIME_Q75+DIURNAL pnl simulation (mean_net / std_net per trade).",
    )
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    setup_logging(str(args.log_level))

    try:
        loaded = load_substrate(Path(args.data_dir), str(args.symbols))
    except SubstrateError as exc:
        _log.error("%s", exc)
        return 2
    features = loaded.features

    signal_1d = cross_sectional_ricci_signal(features.ofi)
    signal_panel = np.repeat(signal_1d[:, None], features.n_symbols, axis=1)
    target_panel = _forward_log_return(features.mid, int(args.horizon_sec))

    # R1 — bootstrap CI
    boot = block_bootstrap_ic(
        signal_panel.ravel(),
        target_panel.ravel(),
        block_size=int(args.block_size) * features.n_symbols,
        n_bootstraps=int(args.n_bootstraps),
        seed=int(args.seed),
    )

    # R2 — deflated Sharpe
    # Honest multiple-testing accounting: assemble an auditable trial ledger
    # from the declared sweep cardinalities. The total — NOT a magic constant —
    # is fed to DSR. The four graph-construction axes (corr threshold/window,
    # curvature variant, symbol universe) were also searched during signal
    # discovery; under-counting them would inflate DSR.
    ledger = microstructure_trial_ledger(
        regime_quantiles=int(args.regime_quantiles),
        diurnal_variants=int(args.diurnal_variants),
        horizons=int(args.horizons),
        corr_thresholds=int(args.corr_thresholds),
        corr_windows=int(args.corr_windows),
        curvature_variants=int(args.curvature_variants),
        symbol_universes=int(args.symbol_universes),
    )
    # Backward-compat: any graph-construction axis defaulted to 1 means that
    # degree of freedom was NOT charged to the multiple-testing burden, which
    # is OPTIMISTIC (it raises DSR). Log it so the omission is auditable.
    optimistic_axes = [
        name
        for name, count in ledger.entries
        if name in ("corr_thresholds", "corr_windows", "curvature_variants", "symbol_universes")
        and count == 1
    ]
    if optimistic_axes:
        _slog.warning(
            "graph_construction_dof_defaulted_to_one_optimistic_dsr",
            optimistic_axes=optimistic_axes,
            honest_n_trials=ledger.total,
        )
    # Canonical input: IC itself is the per-observation-scale Sharpe under the
    # normal-return simplification, which matches the DSR unit contract.
    dsr = deflated_sharpe(
        sharpe_observed=float(boot.ic_point),
        n_trials=ledger.total,
        n_observations=int(features.n_rows),
    )

    # R3 — ADF on κ_min
    adf = adf_stationarity(signal_1d)

    # R4 — mutual information κ_min vs fwd-return (flat)
    mi = mutual_information(
        signal_panel.ravel(),
        target_panel.ravel(),
        n_bins=int(args.mi_bins),
    )

    payload: dict[str, Any] = {
        "n_rows": features.n_rows,
        "n_symbols": features.n_symbols,
        "horizon_sec": int(args.horizon_sec),
        "bootstrap": asdict(boot),
        "deflated_sharpe": asdict(dsr),
        "trial_ledger": ledger.to_dict(),
        "adf": asdict(adf),
        "mutual_information": asdict(mi),
    }

    body = json.dumps(payload, indent=2, sort_keys=True, default=str)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(body, encoding="utf-8")
    print(body)

    _log.info(
        "bootstrap IC=%.4f 95%%CI=[%.4f,%.4f] sig=%s  DSR=%.2f Pr_real=%.2f  "
        "ADF=%s p=%.4f  MI=%.4f nats",
        boot.ic_point,
        boot.ci_lo_95,
        boot.ci_hi_95,
        boot.significant_at_95,
        dsr.deflated_sharpe,
        dsr.probability_sharpe_is_real,
        adf.verdict,
        adf.pvalue,
        mi.mutual_information_nats,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
