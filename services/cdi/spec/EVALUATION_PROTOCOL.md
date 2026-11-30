# Evaluation protocol and metric contract

The product's own honesty rules apply to its own evaluation. Every metric here carries
its **instrument**, its **procedure**, and the **condition under which it must not be
reported**. A metric without those three is the kind of number this product refuses to
store.

---

## 1. Why process-level, not outcome-level

The tempting metric is "did decisions get better". It is unavailable, for reasons that do
not go away with more data:

- outcomes are affected by the decisions themselves (no counterfactual);
- the base rate of the interesting outcomes is low and the horizon is long;
- 60 decisions cannot separate a real effect from noise at any usable interval.

So the primary claim is **process-level**: the decision was made against ≥2 competing
explanations, with a registered prediction, and it can be reconstructed later. That claim
is measurable in eight weeks. The outcome claim is not, and is therefore not made.

## 2. Metric contract

| # | Metric | Instrument | Procedure | Do NOT report when |
|---|---|---|---|---|
| M1 | predictions per consequential decision | `cdi.prediction.registered` count ÷ decisions | count over the pilot window, per arm | decisions < 40 |
| M2 | competing hypotheses per decision | surviving-hypothesis count at packet time | median, per arm | — |
| M3 | traceability at week 8 | blind reviewer rubric §3 | 2 reviewers, disagreements adjudicated by a third | inter-rater agreement < 0.6 |
| M4 | abstention rate | share of packets with mode ABSTAIN | over all packets | packets < 20 |
| M5 | override rate | `cdi.decision.overridden` ÷ non-abstaining packets | with reasons, read individually | — |
| M6 | calibration counts | `scoreboard()` | hits/misses; **rate only at ≥20 resolved** | resolved < 20 — the code enforces this |
| M7 | time per decision | first-observation → packet timestamps | median and p90, per arm | — |
| M8 | refusal incidence | `cdi.refusal.raised` by code | count per code | — |

**M6 is the one everybody will ask for and the one most likely to be misread.** At 20
resolved predictions, a 60 % hit rate has a Wilson 95 % interval of roughly ±21
percentage points — wide enough that it cannot distinguish a good analyst from a lucky
one. Report the counts and the interval together, or not at all.

## 3. Traceability rubric (M3)

A reviewer, blind to arm, is given a decision and asked four questions. Each is
yes/no; the decision scores 0–4.

1. Can you name the competing explanations that were live at the time?
2. Can you state what each predicted differently?
3. Can you find what was expected, written before the outcome was known?
4. Can you say why the chosen action was chosen over the alternative?

A decision scoring ≤1 is untraceable regardless of how good the outcome was.

## 4. Adversarial checks — run against our own results

Before any pilot number is shown to anyone:

| Check | What it would reveal |
|---|---|
| **C1 Backdating scan** | any prediction whose `registered_at` is within 5 minutes of its outcome, or whose window is under 1 hour |
| **C2 Trivial-prediction scan** | predictions whose statement matches a rival's verbatim (`classify()` would have flagged NON_ACTIONABLE — count how often it did) |
| **C3 Facilitator dominance** | share of Arm A hypotheses authored by us (INV-7) |
| **C4 Survivorship** | decisions started in the pilot but never completed, and why |
| **C5 Reviewer leakage** | whether arm was inferable from packet formatting — if yes, M3 is compromised |
| **C6 Vacuous abstention** | abstentions where the board had exactly one hypothesis, i.e. we never competed anything |

C6 is the internal analogue of a 0/0 kill-rate reading as 1.0: an abstention on an
uncontested board is not epistemic humility, it is an empty system.

## 5. Statistical treatment

- Counts and medians, with bootstrap intervals where n permits.
- **No p-values.** The design is not powered for a hypothesis test and quoting one would
  imply it was.
- Per-arm comparisons are reported as differences with intervals, described as
  *suggestive* at this n, never as *significant*.
- Any metric computed on fewer than the stated minimum is printed as `UNKNOWN (n=…)`.

## 6. What would falsify the product

Restated from [PRD.md](PRD.md) §7 with instruments attached:

| Falsifier | Instrument | Status |
|---|---|---|
| S1 no traceability gain and no calibration change | M3 + M6 across 3 pilots | **NOT MEASURED** |
| S2 abstention > 70 % | M4 | **NOT MEASURED** |
| S3 packet arrives after the decision | M7 vs decision timestamp | **NOT MEASURED** |
| S4 registry bypassed (< 1 prediction/decision) | M1 | **NOT MEASURED** |

Zero pilots have run. Every row above is UNKNOWN, and no reading of this document should
come away with the impression that any of it has been demonstrated.

## 7. Internal engineering evidence (this one *is* measured)

| Claim | Value | Procedure |
|---|---|---|
| Core test suite | 85 passed, 0 failed | `python -m pytest tests/services/cdi -q`, 2026-07-29 |
| Logic-mutation kill rate | 23/23 mutants killed across 4 modules | `python tools/mutation_probe.py services/cdi/<module>.py --tests tests/services/cdi --only-logic` |
| Type checking | clean | `mypy --strict services/cdi` |
| Lint | clean | `ruff check services/cdi` |

This is evidence about the **code**, not about the **product's effect on decisions**. The
distinction is the whole point of the evidence protocol this repository already enforces:
a green suite is `ANCHORED_LOCAL` for an engineering claim and says nothing at all about a
commercial one.
