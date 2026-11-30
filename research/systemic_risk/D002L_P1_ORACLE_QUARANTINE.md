# D-002L P1 Treasury announcement oracle — QUARANTINED (negative result)

**Status:** quarantined 2026-11-30 during the canonical GeoSync integration.
**Verdict:** UNVERIFIED — the claim cannot be checked from this repository.

## What existed

The `feat/x10r-d002l-p1-p2-engineering` line (2026-08-30) added:

- `research/systemic_risk/d002l_treasury_announcement_oracle.py` — reconstructs a
  settlement from official Treasury auction announcements, with an authority
  lattice (PARSED_OFFICIAL_PDF_TEXT is diagnostic only; RAW_BYTE_ATTESTED can only
  refuse, never promote);
- `tests/systemic_risk/test_d002l_announcement_oracle.py` — 38 tests;
- `artifacts/d002l/exposure/d002l_p1_oracle_contract_v1.json` — the oracle contract.

All three are preserved byte-for-byte in history at
`4e5e20791ab93d316310777d61c92e83de0be8b9` (reachable from `main`).

## Why it is not on the live tree

Every one of the 38 tests reads the evidence capsule
`artifacts/d002l/exposure/d002l_announcement_oracle_2024-05-31_v1.json`.
That capsule was **never committed** on any line of this project: searched on
2026-11-30 across every branch of the GitHub (`neuron7x`), GitLab and
`neuron7xLab` lines and the local disk — 0 hits. The earlier D-002L salvage
recorded `official_treasurydirect_raw_cashpaydown_retrieval = NOT_EXECUTED`
(BLOCKED_SOURCE_ACCESS).

Shipping the tests would mean either 38 permanent errors or 38 xfails over
missing data — the exact "unavailable data hidden behind skip/xfail" pattern
the skip ratchet forbids. A reconstruction that cannot be run against its own
evidence is not a result.

## Condition to restore (falsifiable)

1. Commit the official-text capsule with its source URLs and SHA-256 of the
   retrieved bytes (RAW_BYTE_ATTESTED, not hand-transcribed).
2. `git checkout 4e5e20791ab93d316310777d61c92e83de0be8b9 -- <the three paths above>`.
3. All 38 tests must pass against the committed capsule with no skip/xfail.
