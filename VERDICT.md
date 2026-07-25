# GeoSync Physics Validation Verdict

Status: GENERATED_BY_tools/physics_score.py
Score type: `evidence_oracle_with_partial_ci_not_release_proof`
S_total: `75.11`
Target interval: `88.0-92.0`
Verdict: `FAIL_BELOW_TARGET_BLOCKED_FOR_VALIDATION`

## Blockers

- `BLOCK-CI-001` / HIGH: new physics tests and artifacts require CI or local pytest proof Required action: run the physics validation commands and persist logs
- `BLOCK-PR-GATE-001` / HIGH: repository-level PR Gate is not fully green for the recorded physics lane Required action: close repo-policy and deterministic fast-test failures before rank promotion
- `BLOCK-INV-EXEC-002` / HIGH: P0 invariant green coverage 0.398 < 0.90 (59 P0 invariants declare no test, 0 have failing tests) Required action: declare a falsifying test for every P0 invariant and keep it green
- `BLOCK-RICCI-001` / HIGH: Ricci bridge has smoke tests but no full market graph provenance audit Required action: validate graph construction, curvature estimator, and matched nulls
- `BLOCK-BNSYN-MFN-001` / HIGH: BN-Syn and MFN+ source trees are not present in this GeoSync branch Required action: attach immutable source refs before validating those subsystems
- `BLOCK-WEAKEST-AXIS-001` / HIGH: weakest axis S_traceability scores 39.8 < floor 70.0; a weighted total cannot outrank its weakest supporting evidence axis Required action: raise S_traceability to at least 70.0

## Metric table

| metric | weight | score | weighted | status |
|---|---:|---:|---:|---|
| `S_math_object` | 0.12 | 75.0 | 9.0 | PARTIAL_PASS_TRACEABLE |
| `S_dimensional_consistency` | 0.1 | 70.0 | 7.0 | PARTIAL_PASS_NO_TYPED_UNITS |
| `S_numerical_stability` | 0.12 | 82.0 | 9.84 | PARTIAL_PASS_RUNTIME_REQUIRED |
| `S_invariant_preservation` | 0.12 | 80.0 | 9.6 | PARTIAL_PASS_RUNTIME_REQUIRED |
| `S_falsifiability` | 0.14 | 82.0 | 11.48 | PARTIAL_PASS_RUNTIME_REQUIRED |
| `S_baseline_models` | 0.1 | 82.0 | 8.2 | PARTIAL_PASS_RUNTIME_REQUIRED |
| `S_UQ` | 0.08 | 72.0 | 5.76 | SOURCE_DECLARED_ONLY |
| `S_reproducibility` | 0.08 | 78.0 | 6.24 | PARTIAL_PASS_CI_LOGS_REQUIRED |
| `S_interface_contracts` | 0.08 | 70.0 | 5.6 | PARTIAL_PASS_RUNTIME_REQUIRED |
| `S_traceability` | 0.06 | 39.8 | 2.388 | MEASURED_EXECUTION_EVIDENCE |

## Final decision

Physical rank claim is forbidden until the target interval is reached by a computed score and all HIGH blockers are closed.
