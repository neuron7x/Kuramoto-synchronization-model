# SPDX-License-Identifier: MIT
"""FALSIFIED is absorbing, and bulk invalidation is atomic."""

from __future__ import annotations

from pathlib import Path

import pytest

from geosync.epistemic import Claim, ClaimState, EpistemicRuntime


def _rt(tmp_path: Path) -> EpistemicRuntime:
    rt = EpistemicRuntime(tmp_path / "ledger.jsonl")
    for cid in ("a", "b", "c"):
        rt.register_claim(Claim(cid, "P", "d", "s"))
    return rt


def test_falsified_claim_cannot_be_laundered_to_a_weaker_state(tmp_path: Path) -> None:
    rt = _rt(tmp_path)
    rt.degrade("a", ClaimState.FALSIFIED, "counterexample", "artifact:1")
    for weaker in (ClaimState.STALE, ClaimState.OUT_OF_DOMAIN, ClaimState.INCONCLUSIVE):
        with pytest.raises(ValueError, match="absorbing"):
            rt.degrade("a", weaker, "later doubt", "artifact:2")
    assert rt.claim("a").state is ClaimState.FALSIFIED


def test_invalidate_claims_leaves_ledger_untouched_on_an_unknown_id(tmp_path: Path) -> None:
    rt = _rt(tmp_path)
    before = (tmp_path / "ledger.jsonl").read_bytes()
    with pytest.raises(KeyError):
        rt.invalidate_claims(["a", "b", "zz-unregistered"], reason="r", evidence_ref="e")
    assert (tmp_path / "ledger.jsonl").read_bytes() == before
    assert rt.claim("a").state is not ClaimState.STALE


def test_invalidate_claims_skips_falsified_and_degrades_the_rest(tmp_path: Path) -> None:
    rt = _rt(tmp_path)
    rt.degrade("a", ClaimState.FALSIFIED, "counterexample", "artifact:1")
    assert rt.invalidate_claims(["a", "b", "c"], reason="r", evidence_ref="e") == ("b", "c")
    assert rt.claim("a").state is ClaimState.FALSIFIED
