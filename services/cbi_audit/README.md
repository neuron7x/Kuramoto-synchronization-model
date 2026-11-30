# Cognitive Business Intelligence Gap Auditor

An adversarial audit of a cognitive or AI system **together with its business model**,
delivered as executable code rather than a prompt.

**Why code.** An auditor written as a prompt is a style: it can be argued into a number,
and its verdict depends on how the question was asked. Here the verdict is a property
computed from the records — there is no setter — so an auditor who likes a claim cannot
promote it, and a prettier report cannot become a kinder one.

---

## The three refusals

1. **UNKNOWN never becomes an estimate.** `Quantity` has no way to hold a value without
   its metric, unit, window, source, procedure and owner; arithmetic over any unmeasured
   input returns UNKNOWN rather than a plausible figure.
2. **A name is not a function.** `classify_function()` reads artifacts only: a diagram, a
   prompt or a mockup yields `SPECIFIED_NOT_IMPLEMENTED`, code without a test yields
   `PARTIALLY_IMPLEMENTED`.
3. **An invariant that cannot be evaluated has not been satisfied.** `Holds.UNKNOWN` sets
   `blocks_release`, so an unmeasurable plan is treated as an unproven one.

Plus: pipeline may not be added to revenue, revenue may not be added to cash
(`KIND_CONFLATION`); a severity with no named consequence is refused; a finding with no
minimal corrective delta is refused; a claim may not be buried without a test, a result
and a cause.

## Run it

```bash
python -m services.cbi_audit.self_audit
python -m pytest tests/services/cbi_audit -q
```

The self-audit points the tool at this project's own product line. It exits non-zero while
the gate reads FAIL, so a commercial contradiction is a red build.

## What it produces

Seventeen sections and one verdict — `PASS` / `PASS_WITH_CAVEATS` / `FAIL` — with every
unresolved dependency listed:

INTENT · VERIFIED STATE · CLAIM INVENTORY · ACTUAL IMPLEMENTATION · INTELLIGENCE MECHANISM
MAP · INTELLECTUAL GAP REGISTER · COMPETING EXPLANATIONS · DISTINCT PREDICTIONS ·
DISCRIMINATIVE TESTS · FINANCIAL CONTRADICTION MATRIX · SALES AND DELIVERY CONSISTENCY ·
RESOURCE-RATIONALITY AUDIT · MINIMAL Δ · EVIDENCE REQUIRED · RISKS AND FAILURE MODES ·
TOMBSTONES · EVAL-GATE

## Modules

| File | Holds |
|---|---|
| [`evidence.py`](evidence.py) | provenance tags, weakest-link aggregation, artifact classification, `Quantity` and symbolic arithmetic |
| [`ledger.py`](ledger.py) | `ClaimRecord` with a computed verdict, 16 gap classes, tombstones, the eval-gate |
| [`financial.py`](financial.py) | 15 money kinds that refuse to be added, 4 invariants, 15 contradiction classes |
| [`report.py`](report.py) | the seventeen-section renderer |
| [`self_audit.py`](self_audit.py) | this project audited by its own tool |

## Evidence

| Check | Result (2026-07-29) |
|---|---|
| `pytest tests/services/cbi_audit -q` | 112 passed |
| `mypy --strict` / `ruff` | clean |
| Logic-mutation probe, 5 modules | 27 mutants, 27 killed, 0 survivors |
| Third-party imports at runtime | none — stdlib only, enforced by test |

## The first published run

[`artifacts/cbi_audit/SELF_AUDIT_2026-07-29.md`](../../artifacts/cbi_audit/SELF_AUDIT_2026-07-29.md)

It opened at **FAIL** with two CRITICAL findings against our own storefront: a published
price contradicting our own published pricing policy, and an offer describing a workspace
that does not exist. Both were closed by changing the artifacts — the offer copy and
`spec/GTM.md` §4 — and the prior claims are tombstoned rather than deleted. The gate now
reads **PASS_WITH_CAVEATS** with five HIGH gaps still open, including the one that matters
most: *"accuracy is measured, not asserted"* is itself, so far, asserted.
