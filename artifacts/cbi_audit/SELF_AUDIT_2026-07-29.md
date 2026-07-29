# Cognitive Business Intelligence Gap Audit — NEURON7X — Cognitive Decision Intelligence offer + storefront (2026-07-29)

## 1. INTENT

Decide whether the NEURON7X Cognitive Decision Intelligence offer, as published and as implemented, can be sold, delivered and paid for without a contradiction.

## 2. VERIFIED STATE

- services/cdi/ implements the state model, registry, action gate and packet (OBSERVED: 85 tests pass; mypy --strict clean; 23/23 logic mutants killed)
- services/cdi/spec/ contains 14 specification documents (OBSERVED: files exist)
- index.html:1358 publishes the CDI pilot at 12000 USD / 150000 UAH (OBSERVED)
- services/cdi/spec/GTM.md §4 states every price is UNKNOWN (OBSERVED)
- no HTTP service, no database, no UI for CDI exists (OBSERVED: absent from repo)
- zero pilots, zero customers, zero registered predictions outside tests (OBSERVED)
- traffic, enquiries and conversion for the storefront: UNKNOWN (not instrumented)

## 3. CLAIM INVENTORY

| id | claim | type | decision it changes | verdict |
|---|---|---|---|---|
| C1 | the CDI core refuses unfalsifiable hypotheses, backdated predictions and unevidenced outcomes | engineering | whether the packet may be trusted as a record | **SUPPORTED** |
| C2 | the site offer: 'several competing models of a person or team, each tied to facts... predictions are logged BEFORE the event — accuracy is measured' | product | whether a buyer should pay for the pilot | **UNKNOWN** |
| C3 | the CDI pilot fee is $12,000 / 150,000 UAH, published as a chosen fee and explicitly not as a cost-derived price | financial | what to charge and whether to sign | **UNKNOWN** |
| C4 | the site offer is a facilitated, analyst-led pilot — 3 decision types, 20+ cases, 6 weeks — and states that the platform does not exist yet | product | what the buyer receives after payment | **PARTIALLY_SUPPORTED** |
| C5 | the storefront converts visitors into pilot buyers | business | whether to keep investing in the site | **UNKNOWN** |
| C6 | the HaluEval replication (QA 0.9475 vs ChatGPT 0.626) evidences the cognitive capability being sold | scientific | whether the buyer should believe the CDI claim | **UNTESTED** |

## 4. ACTUAL IMPLEMENTATION

| id | status | provenance | mechanism |
|---|---|---|---|
| C1 | IMPLEMENTED | OBSERVED | constructors raise CDIError; 85 tests; 23/23 logic mutants killed |
| C2 | PARTIALLY_IMPLEMENTED | UNKNOWN | library exists; the delivery around it is human facilitation |
| C3 | IMPLEMENTED | UNKNOWN | a commercial decision recorded at index.html:1358 and reconciled in spec/GTM.md §4, which separates a chosen fee from a costed price |
| C4 | IMPLEMENTED | OBSERVED | facilitated sessions over services/cdi; the copy says so in both locales |
| C5 | IMPLEMENTED | UNKNOWN | a static page with a checkout that routes to Telegram/email |
| C6 | IMPLEMENTED | EXTRAPOLATED | a replication on a public benchmark, reproduced 2026-07-25 |

## 5. INTELLIGENCE MECHANISM MAP

- representation — Hypothesis/LatentEstimate/Observation: IMPLEMENTED
- state estimation — bind() sets supporting/contradicting: PARTIAL, no belief update
- memory — tombstones retained in-process only; no persistence: SPECIFIED_NOT_IMPLEMENTED
- inference — classify() over registered predictions: IMPLEMENTED, ordinal not Bayesian
- planning — absent; no action generation, only a supplied candidate: ABSENT
- decision — decide() gate ABSTAIN/ASK/RECOMMEND: IMPLEMENTED
- learning — nothing adapts from outcomes: ABSENT by design, stated in POLICY_MODEL.md
- adaptation — absent
- metacognition — abstention and UNKNOWN marking: IMPLEMENTED; no compute allocation
- theory of mind — competing latent goals per actor: IMPLEMENTED as representation, with no forward model, so goal inference stays SPECULATIVE by the inverse-planning rule
- communication/pragmatics — is_speech separates said from believed: IMPLEMENTED
- resource rationality — question burden 1-5 supplied by the operator: PARTIAL, no expected-value-of-information computation
- governance — requires_approval, no self-approval: IMPLEMENTED in the packet; no approval storage, no rollback, no audit export: SPECIFIED_NOT_IMPLEMENTED

## 6. INTELLECTUAL GAP REGISTER

| id | class | severity | missing | consequence | minimal Δ |
|---|---|---|---|---|---|
| G1 | O_EVIDENCE | **HIGH** | a measured delivery cost behind the published fee | the fee/policy contradiction is closed — GTM.md §4 now separates a chosen fee from a costed price — but whether the fee covers delivery is still unmeasured, so PricingInvariant cannot be evaluated | time one T1 delivery end to end and record the arithmetic |
| G2 | P_BUSINESS_TRANSLATION | **HIGH** | a written statement of work behind the rewritten offer | the copy now describes the facilitated pilot and says the platform does not exist, so the expectation gap is closed at the point of sale; what remains is that no signed scope document exists to hold either side to it | write the two-page T1 statement of work |
| G3 | H_CALIBRATION | **HIGH** | any prospective accuracy measurement | 'accuracy is measured, not asserted' is itself asserted; zero predictions have been registered outside the test suite | run the first pilot on our own sales pipeline and publish the ledger |
| G4 | L_RESOURCE_RATIONALITY | **HIGH** | a baseline comparison | if one written sentence of expectation captures most of the gain, the hypothesis board is unjustified cost | run Arm B first — it is cheaper than the product it might refute |
| G5 | N_GOVERNANCE | **HIGH** | a technical control against out-of-scope use | nothing prevents a customer pointing CDI at candidates or borrowers, where the protected-attribute refusal is necessary but not sufficient | an explicit prohibited-use clause plus a named decision-domain field |
| G6 | D_IDENTIFIABILITY | **MEDIUM** | a link from benchmark score to decision outcome | a strong benchmark result is being used as evidence for a different claim | label the finding as an engineering result, not product evidence |

## 7. COMPETING EXPLANATIONS

**C1**
- `shallow_pattern_matching` (discriminating)
- `measurement_artifact` (discriminating)
- unconsidered rival classes: retrieval_or_memorization, prompt_induced_role_imitation, post_hoc_rationalization, data_leakage, deterministic_business_rule, human_operator_intervention, selection_or_survivorship_bias, sales_process_effect
**C2**
- `sales_process_effect` (discriminating)
- `human_operator_intervention` (discriminating)
- unconsidered rival classes: retrieval_or_memorization, prompt_induced_role_imitation, shallow_pattern_matching, post_hoc_rationalization, data_leakage, deterministic_business_rule, selection_or_survivorship_bias, measurement_artifact
**C3**
- `deterministic_business_rule` (discriminating)
- unconsidered rival classes: retrieval_or_memorization, prompt_induced_role_imitation, shallow_pattern_matching, post_hoc_rationalization, data_leakage, human_operator_intervention, selection_or_survivorship_bias, measurement_artifact, sales_process_effect
**C4**
- `deterministic_business_rule` (discriminating)
- unconsidered rival classes: retrieval_or_memorization, prompt_induced_role_imitation, shallow_pattern_matching, post_hoc_rationalization, data_leakage, human_operator_intervention, selection_or_survivorship_bias, measurement_artifact, sales_process_effect
**C5**
- `selection_or_survivorship_bias` (discriminating)
- unconsidered rival classes: retrieval_or_memorization, prompt_induced_role_imitation, shallow_pattern_matching, post_hoc_rationalization, data_leakage, deterministic_business_rule, human_operator_intervention, measurement_artifact, sales_process_effect
**C6**
- `measurement_artifact` (discriminating)
- `data_leakage` (discriminating)
- unconsidered rival classes: retrieval_or_memorization, prompt_induced_role_imitation, shallow_pattern_matching, post_hoc_rationalization, deterministic_business_rule, human_operator_intervention, selection_or_survivorship_bias, sales_process_effect

## 8. DISTINCT PREDICTIONS

**C1**: every guard mutation is killed by the suite
  - if `shallow_pattern_matching`: a mutation of any guard survives the suite
  - if `measurement_artifact`: the probe finds zero mutants to make
**C2**: Arm A shows higher hypothesis diversity and traceability than Arm B
  - if `sales_process_effect`: Arm B — one written sentence of expectation, no system — improves traceability as much as Arm A
  - if `human_operator_intervention`: quality collapses when the facilitator does not author the hypotheses
**C3**: one timed delivery costs less than 12,000 USD
  - if `deterministic_business_rule`: delivery cost lands above the fee once a pilot is timed
**C4**: a buyer can log in and run a case unaided
  - if `deterministic_business_rule`: a checklist reproduces the same packets
**C5**: enquiries per 100 sessions is above zero
  - if `selection_or_survivorship_bias`: enquiries arrive only from already-known contacts
**C6**: CDI packets are more accurate because of this result
  - if `measurement_artifact`: the margin collapses under a different aggregation (whole/any/every shifts 0.948 -> 0.936)
  - if `data_leakage`: the score drops on a held-out private set

## 9. DISCRIMINATIVE TESTS

**C1**: python tools/mutation_probe.py services/cdi/<module>.py --tests tests/services/cdi --only-logic
**C2**: the two-arm pilot in services/cdi/spec/PILOT_PROTOCOL.md
**C3**: time one full T1 delivery and compare against the fee
**C4**: attempt the flow described on the site with no facilitator
**C5**: instrument sessions and enquiries for 30 days
**C6**: measure decision traceability with and without the detector; a benchmark score that does not move the decision metric is not evidence for C2

## 10. FINANCIAL CONTRADICTION MATRIX

| class | variables | missing data | violated invariant | consequence | correction |
|---|---|---|---|---|---|
| 1_price_cost | cdi_pilot_price, delivery_hours_cost, sales_cost_per_won_deal | delivery_hours_cost, sales_cost_per_won_deal | PricingInvariant (UNKNOWN — cannot be evaluated) | the offer may be sold below the cost of delivering it | time one delivery end to end before the next quote |
| 7_pricing_positioning | published_price, GTM.md pricing policy | — | internal consistency between two published artifacts | one of the two documents is false to any buyer who reads both | reconcile: remove the number or retire the policy |
| 8_pilot_production | site offer copy, T1 delivery capability | statement of work | Product–Service consistency | expectation gap surfaces during delivery, after payment | describe the facilitated pilot in the words of the pilot |
| 2_product_service | scalable software framing, human facilitation delivery | repeatability evidence, automation coverage | margin structure of a service sold as a product | margin assumptions from software do not survive contact | price and staff it as a service until automation exists |
| 9_capacity | committed_delivery_load, available_capacity | committed_delivery_load, available_capacity | CapacityInvariant (UNKNOWN — cannot be evaluated) | two simultaneous wins may exceed deliverable capacity | state a concurrency limit on the offer page |
| 11_value_measurement | claimed decision improvement, baseline, attribution | decision owner, counterfactual | AttributionInvariant (UNKNOWN) | value delivered cannot be attributed to the product | name the decision owner and the observation window per pilot |

**Invariants evaluated:**

- `PricingInvariant` → **UNKNOWN** (BLOCKS) — cannot evaluate: measure first: delivery_hours_cost, sales_cost_per_won_deal · missing: delivery_hours_cost, sales_cost_per_won_deal
- `CapacityInvariant` → **UNKNOWN** (BLOCKS) — cannot evaluate: measure first: available_capacity, committed_delivery_load · missing: committed_delivery_load, available_capacity
- `RunwayInvariant` → **UNKNOWN** (BLOCKS) — cannot evaluate · missing: opening_cash, collected_cash, operating_outflows
- `AttributionInvariant` → **UNKNOWN** (BLOCKS) — partially specified · missing: counterfactual, decision_owner

## 11. SALES AND DELIVERY CONSISTENCY

- twelve pipeline stages are defined with falsifiable exits (GTM.md) — no opportunity has yet traversed them, so stage-transition rates are UNKNOWN
- no empirical stage-transition data exists; therefore no close probability may be assigned to any opportunity
- economic buyer, champion and procurement path: UNKNOWN for every listed offer
- delivery capacity is one operator; six offers are published concurrently with no stated concurrency limit
- cash timing is unmodelled: no distinction on the site between booked and collected

## 12. RESOURCE-RATIONALITY AUDIT

- the hypothesis board costs analyst minutes per decision; the cheaper baseline (one written expectation, Arm B) has never been run, so the marginal value of the architecture over the habit is UNKNOWN
- the core is stdlib-only and runs in milliseconds; compute cost is not the constraint
- the binding cost is human: hypothesis authoring and outcome recording
- an expensive apparatus is currently applied to zero decisions, which is the worst possible resource-rationality position: full cost, zero decision coverage

## 13. MINIMAL Δ

- G1 (HIGH): time one T1 delivery end to end and record the arithmetic
- G2 (HIGH): write the two-page T1 statement of work
- G3 (HIGH): run the first pilot on our own sales pipeline and publish the ledger
- G4 (HIGH): run Arm B first — it is cheaper than the product it might refute
- G5 (HIGH): an explicit prohibited-use clause plus a named decision-domain field
- G6 (MEDIUM): label the finding as an engineering result, not product evidence

## 14. EVIDENCE REQUIRED

- AttributionInvariant: counterfactual
- AttributionInvariant: decision_owner
- C2: any delivered engagement
- C2: any measured accuracy on a customer's decisions
- C3: delivery_hours_cost
- C3: sales_cost_per_won_deal
- C4: a delivered engagement
- C5: conversion
- C5: enquiries
- C5: sessions
- C5: traffic
- C6:  
- C6: -
- C6: a
- C6: b
- C6: c
- C6: d
- C6: e
- C6: h
- C6: i
- C6: k
- C6: l
- C6: n
- C6: o
- C6: q
- C6: r
- C6: s
- C6: t
- C6: u
- C6: w
- C6: y
- CapacityInvariant: available_capacity
- CapacityInvariant: committed_delivery_load
- G1: delivery_hours
- G1: hourly_cost
- G1: sales_cost_per_won_deal
- G2: a written statement of work for T1
- G3: registered predictions from a real engagement
- G4: Arm B results
- G5: contract language
- G6: paired decision-quality measurements
- PricingInvariant: delivery_hours_cost
- PricingInvariant: sales_cost_per_won_deal
- RunwayInvariant: collected_cash
- RunwayInvariant: opening_cash
- RunwayInvariant: operating_outflows

## 15. RISKS AND FAILURE MODES

- CRITICAL — published price contradicts published pricing policy (G1)
- CRITICAL — sold capability (T2) exceeds deliverable capability (T1) (G2)
- HIGH — the differentiator 'accuracy is measured' has zero measurements (G3)
- HIGH — the cheap baseline that could refute the product has not been run (G4)
- HIGH — no control against out-of-scope use in hiring or lending (G5)
- MEDIUM — the strongest published result supports a different claim (G6)
- MEDIUM — single-operator capacity with six concurrent offers

## 16. TOMBSTONES

**C3-v1** — the CDI pilot is worth $12,000 / 150,000 UAH
- evidence at the time: a number typed into index.html:1358
- test: read the site and spec/GTM.md §4 side by side
- result: the site published a price while the pricing policy said every price was UNKNOWN; both were published, so one was false to any buyer who read both
- cause: a chosen fee and a cost-derived price were being asserted as the same object; only the second requires a measurement, and neither document said which one it meant
- reconsider when: one T1 delivery has been timed end to end, at which point the fee can be restated as cost-covering or not

**C4-v1** — the offer is a system that predicts the next move and updates or discards models after an answer
- evidence at the time: the offer copy as published until 2026-07-29
- test: attempt the described flow with no facilitator present
- result: there is nothing to log into; no service, database or UI exists
- cause: T2 capability was being sold while only T1 could be delivered; the copy described a workspace the roadmap had not reached
- reconsider when: the workspace exists and a buyer can run a case unaided

## 17. EVAL-GATE

### PASS_WITH_CAVEATS

**Unresolved:**

- C2: UNKNOWN
- C3: UNKNOWN
- C4: PARTIALLY_SUPPORTED
- C5: UNKNOWN
- C6: UNTESTED
- G1: HIGH — the fee/policy contradiction is closed — GTM.md §4 now separates a chosen fee from a costed price — but whether the fee covers delivery is still unmeasured, so PricingInvariant cannot be evaluated
- G2: HIGH — the copy now describes the facilitated pilot and says the platform does not exist, so the expectation gap is closed at the point of sale; what remains is that no signed scope document exists to hold either side to it
- G3: HIGH — 'accuracy is measured, not asserted' is itself asserted; zero predictions have been registered outside the test suite
- G4: HIGH — if one written sentence of expectation captures most of the gain, the hypothesis board is unjustified cost
- G5: HIGH — nothing prevents a customer pointing CDI at candidates or borrowers, where the protected-attribute refusal is necessary but not sufficient

**Verdict census:** PARTIALLY_SUPPORTED=1, SUPPORTED=1, UNKNOWN=3, UNTESTED=1

