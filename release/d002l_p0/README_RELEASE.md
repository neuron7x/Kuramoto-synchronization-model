# GeoSync D-002L-P0 Full Reconstructed Package

This package is a **full reconstructed repository**, not a falsely claimed byte-exact archive of the 2026-08-28 GitHub branch.

## Composition

- Full base snapshot: `GeoSync-main (15).zip`, 2026-06-27, SHA-256 `027d59388afdd0433d68ec2334e501cdbb941f3c3bb29886cd8805799d4ce176`.
- Current D-002L P0 overlay: PR #2823, branch `feat/x10r-d002l-p0-repeated-settlement-pressure`, head `214fb8f226917da74db21a2ba183f99c635358db`.
- Critical D-002J / D-002K preregistration anchors were verified byte-exact before packaging.

## Scientific state

- D-002J: terminally REFUSED.
- D-002K: terminally REFUSED (`POWER_GATE_REFUSED_UNDERPOWERED`).
- D-002L-P0: PASS only as a preregistration/governance contract.
- Canonical scientific run: **NOT AUTHORIZED**.
- Confirmatory D-002L outcomes: **FORBIDDEN before D002L-P2 power PASS**.
- Next legal node: `D002L-P1`.

## Verification boundary

The package runs 35 targeted D-002L/governance guards. The full repository suite is not promoted to PASS because the available sandbox has pandas 2.2.3 while the repository-wide contract requires pandas >=2.3.0, and GitHub-hosted Actions currently fail before runner assignment. See `VERIFICATION_REPORT.json`.

## Integrity

The external `.sha256` sidecar authenticates package integrity only. It is not publisher identity or code correctness.
