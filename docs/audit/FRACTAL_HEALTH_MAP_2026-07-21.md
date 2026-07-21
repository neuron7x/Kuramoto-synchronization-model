# Fractal Health Map of `main` — full gate X-ray (2026-07-21)

Ran **every** gate (81 `scripts/ci/check_*.py` + 12 `scripts/check_*.py`) against the full
`main` tree — not the 26-gate CI `integrity` subset, and not `make verify` (changeset-only).
CI is `ci_quota_exceeded`, so this whole-tree view had never been taken. Result: **78 GREEN,
13 non-green, 2 need-args**. The non-green are not 13 unrelated bugs — they collapse into
**five self-similar generating functions** that recur at every scale of the system.

## The generating functions (why the same defect keeps appearing)

**G1 — registry desync.** A file-set change must ripple to *every* parallel registry, but a
change syncs only some. The registries are self-similar: root `MANIFEST.sha256`, `INVENTORY.json`,
`examples_manifest.yaml`, dataset manifests, the evidence-provenance contract, the import-arch
baseline, the debt budget. MR !22 (recovery) updated the tree but not all registries → root
manifest drifted (fixed in !23), then **INVENTORY.json** drifted (fixed here), and fixing
INVENTORY re-drifts the manifest — the ripple is the function itself.

**G2 — dangling reference.** A config/manifest names a path that (dis)appeared. Same shape at
every scale: connectome `import_roots` → non-existent `geosync/*` (fixed in !23); config
templates → missing modules; coverage surfaces → empty dirs (fixed in !23); examples manifest →
resolution mismatch.

**G3 — standalone / packaging binding.** First-party code not importable without repo-root on
`sys.path`. Fixed for 6 gates via `_ensure_pkg` file-location loads (!24). Still latent:
`check_governance_kernel_binding` (`import governance` fails standalone though `governance/` is a
valid package with `__init__.py`).

**G4 — fail-closed catch (gate working as designed).** Not a gate defect — the gate refusing
ungoverned input. `check_dataset_manifests`: `askar-instruments-v1`, `askar-market-panel-v1`
carry `license=UNKNOWN` → UNLICENSED, fail-closed. Correct behaviour; needs a licensing decision,
not a code fix.

**G5 — environmental / frozen evidence.** Gate needs a CI-produced receipt or reads frozen
calibration. `check_release_evidence` (missing coverage/mutation/sbom/tests/wheel receipts —
produced by CI lanes), `check_artifact_freshness` (REL-004 provenance), dopamine contract/promotion
state. Must not be recomputed locally (frozen-calibration discipline).

## Disposition
| gate(s) | G | status |
|---|---|---|
| root `MANIFEST.sha256` | G1 | ✅ !23 |
| connectome roots, coverage surfaces, config refs | G2 | ✅ !23 |
| 6 sys.path gates → `_ensure_pkg` | G3 | ✅ !24 |
| `check_inventory_sync` (INVENTORY.json ← !22 residue) | G1 | ✅ this branch |
| `check_examples_manifest` (6 unregistered `examples/*.py` + 4 mis-filed `docs/examples/*.md`) | G1/G2 | ✅ 2026-07-21 — registered the 6 demos (real seed/deps), removed the 4 doc entries (manifest governs `examples/*.py` only) |
| `check_governance_kernel_binding` | G3 | ✅ 2026-07-21 — `_ensure_pkg('governance')` file-location bootstrap; PASS standalone |
| `check_dataset_manifests` (askar-*/binance-* UNKNOWN/PUBLIC_NO_LICENSE) | G4 | ⏳ licensing decision (P5) |
| `check_artifact_freshness` | G5 | ✅ 2026-07-21 (P6) — classified REL-004 receipt as `generated-but-excluded` (timestamped verdict-gate output, same as law_witness_index); regenerated artifacts/manifest.json bookkeeping (no deterministic/frozen artifact recomputed) |
| `check_release_evidence` (coverage/mutation/sbom/wheel receipts) | G5 | ⏳ produced by CI release lanes — release-context/env, not faked |
| dopamine contract / claim_promotion | G5/gov | ⏳ 2026-07-21: ran the recovered `generate_dopamine_component_artifacts.py` (fail-closed, real checks). config/schema/properties/backtest/slo/performance = **PASS**; claim_promotion = **FAIL** on `docs/CLAIMS.yaml` 'tested/anchored' wording for geosync.dopamine lacking a formal promotion manifest -> security **BLOCKED** (depends on claim_promotion). A genuine claims-promotion governance state, not a bug; the gate checks verdict CONTENT so BLOCKED artifacts cannot false-green it. Owner decision: soften the claim wording to P2_RESEARCH level, or complete the promotion evidence chain. Generating fake PASS evidence would have hidden this. |
| debt-ratchet | — | ⬇️ 2026-07-21: **noqa reduced 534→338** (197 dead directives removed via `ruff --extend-select RUF100 --fix`, ruff error count unchanged at 20 = proven dead; budget tightened 510→338). **type_ignore 709→703 (P1, 2026-07-21)**: 6 real mypy-verified fixes — `message: Any` on 2 event_bus broker handlers, `func: Any` on 2 no-op njit-fallback decorators (kuramoto/ricci), `cast()` on 2 cli return-narrowings. All runtime no-ops (annotations/casts); mypy 'Success' each. **Debt gate GREEN** (both classes under budget; budgets tightened noqa 510→338, type_ignore 704→703). |

## The actual root cause (the function above the functions)
**Gates exist but do not run.** CI is quota-blocked, `make verify` is changeset-only, and no
local target runs the full gate set against the whole tree. So every ratchet silently slips and
every registry silently desyncs — invisibly. The highest-leverage fix is not any single gate; it
is **restoring a whole-tree gate run** (self-hosted runner, or a `make gates-all` target that
executes this X-ray) so drift is caught the moment it appears, at every scale, instead of
accumulating unseen. Until then, this map is the manual X-ray; re-run it after any file-set change.

## P2/P3/P4 (2026-07-21)
- **check_governance_kernel_binding** ✅ bootstrap fix (G3).
- **check_feature_debt_lock**: now fails *clean* (exit 2, guidance) when base-ref shares no merge-base with HEAD — a stale/unrelated `origin` (github) instead of a raw traceback; classified NEEDS_ARGS. In CI `origin/main`=gitlab resolves normally.
- **check_audit_report_paths**: an INVERTED tripwire (exit 1 = healthy). run_all_gates now models `_INVERTED` gates. Baseline 9→6.
