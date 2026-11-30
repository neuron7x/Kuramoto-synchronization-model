# Cognitive Decision Intelligence — Product Requirements

Schema version: `cdi/2026.07.29` · Status: **specification + executable core** ·
Code: [`services/cdi/`](../) · Tests: [`tests/services/cdi/`](../../../tests/services/cdi/)

---

## 1. The problem, stated so it can be wrong

Organisations make consequential decisions about *people* — buyers, counterparties,
candidates, defaulting borrowers, escalating customers — on the basis of one implicit
model of what that person wants and what is stopping them. That model is:

1. **singular** — one story, formed early, rarely competed against a second;
2. **unregistered** — nobody wrote down what it predicted, so it is never wrong;
3. **confirmation-fed** — new evidence is read as support because the story arrived first;
4. **untraceable** — six weeks later nobody can reconstruct why the call was made.

The failure this causes is not "bad prediction". It is **unfalsifiable confidence**: a
team that cannot distinguish a model that survived evidence from one that was never tested.

**What we sell is not a better guess. It is the machinery that makes a guess checkable.**

### 1.1 Falsification of the problem statement

The problem claim is wrong if, in a pilot, an organisation's existing decisions already
show: ≥2 competing explanations recorded per consequential decision, predictions
registered before outcomes, and a retrievable trace. Then this product has no gap to fill
and the pilot terminates as `NO_GAP` (see [PILOT_PROTOCOL.md](PILOT_PROTOCOL.md) §5).

---

## 2. What the product does — the exact claim

> Given a set of **recorded observations** about an actor, the system maintains **several
> competing explanations** of that actor's goals and constraints, states **what each
> predicts differently**, selects **the question that best separates them**, and produces a
> **decision packet** in which every inference is traceable to an observation or marked
> UNKNOWN.

Every noun in that sentence is a type in [`model.py`](../model.py) or
[`registry.py`](../registry.py). The claim is deliberately narrow.

### 2.1 What it explicitly is not

| Not this | Why |
|---|---|
| Mind-reading / emotion detection | No access to internal states. Only records of behaviour and speech exist. |
| Personality or psychometric profiling | Out of boundary; refused at the type level for protected attributes. |
| A "probability this deal closes" scorer | A number without an engine and a version is unauditable — refused by `PosteriorWeight`. |
| An autonomous actor | Nothing in the package executes. `Decision.execute_allowed` is a floor, not a permission. |
| A therapy, diagnostic or clinical tool | Health inference is refused by `refuse_protected()`. |

---

## 3. Users and the job each one hires it for

| Role | Job | What they touch |
|---|---|---|
| **Analyst / deal lead** | "Which explanation of this account am I actually running on?" | Packet, hypothesis board, next question |
| **Manager** | "Is my team's judgement calibrated, or lucky?" | Scoreboard, prediction ledger |
| **Reviewer / QA** | "Why was this decision made in March?" | Immutable packet + event log |
| **Compliance / DPO** | "What is inferred about people, on what basis, retained how long?" | Latent-variable register, refusal log, retention policy |
| **Integrator** | "How does this sit next to the CRM/ticketing system?" | API, events, webhooks |

---

## 4. Functional requirements

Each requirement carries its **verification**: the test that fails if it is not met.

| ID | Requirement | Verified by |
|---|---|---|
| FR-1 | Every observation carries a source; a sourceless record is refused | `test_source_is_mandatory_because_a_sourceless_record_is_a_rumour` |
| FR-2 | A statement is stored as evidence about speech, never about belief | `test_a_statement_is_marked_as_speech_not_as_belief` |
| FR-3 | A hypothesis without a stated failure condition cannot exist | `test_a_hypothesis_with_no_failure_condition_cannot_be_constructed` |
| FR-4 | ≥2 competing hypotheses are maintained where the evidence admits them | `test_two_actionable_survivors_with_no_separating_question_is_a_reported_deadlock` |
| FR-5 | A hypothesis predicting nothing distinct from its rivals is NON_ACTIONABLE | `test_a_hypothesis_whose_predictions_all_match_a_rival_is_non_actionable` |
| FR-6 | A hypothesis that survived only because nothing was tried is UNTESTED | `test_a_hypothesis_that_predicts_nothing_is_untested_not_supported` |
| FR-7 | Predictions are registered before their window closes | `test_registering_after_the_window_closed_is_explanation_not_prediction` |
| FR-8 | An outcome preceding its prediction is rejected as leakage | `test_an_outcome_earlier_than_its_prediction_is_leakage` |
| FR-9 | Outcomes are append-only and evidenced | `test_outcomes_are_written_once`, `test_an_outcome_pointing_at_no_evidence_is_refused` |
| FR-10 | The next question is chosen by discrimination per unit of burden | `test_the_cheaper_of_two_equally_discriminating_questions_wins` |
| FR-11 | Where no question separates anything, the system abstains and says so | `test_no_question_is_returned_when_none_separates_two_survivors`, `test_the_packet_states_when_no_question_discriminates` |
| FR-12 | Rejected hypotheses are retained with a reason, never deleted | `test_a_rejected_hypothesis_is_kept_with_its_reason_not_deleted` |
| FR-13 | A recommendation with no registered prediction cannot be packaged | `test_a_recommendation_with_no_registered_prediction_cannot_be_packaged` |
| FR-14 | Irreversible/costly actions require human approval; no self-approval | `test_an_irreversible_action_is_never_execute_allowed`, `test_a_packet_cannot_arrive_pre_approved` |
| FR-15 | Protected attributes cannot be stored as latent variables | `test_protected_attributes_cannot_be_stored_whatever_the_intent` |
| FR-16 | A probability exists only with its engine and model version | `test_a_number_without_the_engine_that_made_it_cannot_be_stored` |
| FR-17 | Contradictory readings of one observation are reported, not resolved | `test_the_same_observation_read_two_ways_is_reported_not_resolved` |
| FR-18 | A hit-rate is withheld below 20 resolved predictions | `test_a_rate_is_not_reportable_on_a_handful_of_predictions` |
| FR-19 | Every packet serialises with all reviewer-facing fields | `test_the_packet_serialises_to_json_with_every_field_a_reviewer_needs` |
| FR-20 | All timestamps carry explicit offsets | `test_naive_timestamps_are_refused_on_both_clocks` |

**Measured status 2026-07-29:** 85 tests pass; mutation probe (`--only-logic`) 23 mutants,
23 killed, 0 survivors across `model.py`, `registry.py`, `policy.py`, `packet.py`.

```bash
python -m pytest tests/services/cdi -q
python tools/mutation_probe.py services/cdi/policy.py --tests tests/services/cdi --only-logic
```

---

## 5. Non-functional requirements

| ID | Requirement | Status |
|---|---|---|
| NFR-1 | Core is stdlib-only, no network, no LLM call in the invariant path | **MET** — `services/cdi/*.py` imports only stdlib |
| NFR-2 | `mypy --strict` clean | **MET** |
| NFR-3 | Deterministic: same inputs → same packet bytes | **MET** for the core (`to_json` sorts keys); **UNKNOWN** for any future LLM-assisted hypothesis drafting |
| NFR-4 | Packet generation p95 < 300 ms at 200 observations / 5 hypotheses | **NOT MEASURED** — no benchmark exists yet (see §8) |
| NFR-5 | Single-tenant deployment; no cross-account inference | **DESIGN** — enforced by schema (`account_id` on every row), not yet by a running service |
| NFR-6 | Data retention default 180 days for observations, 24 months for packets | **DESIGN** — see [SECURITY.md](SECURITY.md) §4 |

---

## 6. Boundary conditions — where the product must refuse

Encoded in code, not in a policy document:

1. Protected-attribute inference → `PROTECTED_ATTRIBUTE_REFUSED`
2. Confident estimate with no observation → `UNGROUNDED_ESTIMATE`
3. Probability without provenance → `UNATTRIBUTED_WEIGHT`
4. Unfalsifiable hypothesis → `UNFALSIFIABLE`
5. Silent rejection of a hypothesis → `SILENT_REJECTION`
6. Backdated prediction → `LATE_REGISTRATION`
7. Outcome before prediction → `OUTCOME_PRECEDES_PREDICTION`
8. Unevidenced outcome → `UNEVIDENCED_OUTCOME`
9. Recommendation nobody could be wrong about → `UNFALSIFIABLE_RECOMMENDATION`
10. Self-approval → `SELF_APPROVAL`

---

## 7. Success criteria for the product itself

The product is falsified — not "needs iteration", falsified — if any of these hold after
three completed pilots:

- **S1** Analysts' registered predictions resolve at a rate indistinguishable from their
  pre-pilot baseline **and** the reviewers report no increase in decision traceability.
- **S2** The abstention rate exceeds 70 % of packets, i.e. the system almost never has
  anything usable to say.
- **S3** Median time from observation intake to packet exceeds the decision's own clock
  (the recommendation arrives after the decision was already made).
- **S4** Users systematically bypass the prediction registry (fewer than 1 registered
  prediction per consequential decision).

S1–S4 are measured in [EVALUATION_PROTOCOL.md](EVALUATION_PROTOCOL.md); none has been
measured yet — no pilot has run.

---

## 8. Open dependencies (nothing here is claimed as done)

| # | Dependency | Blocks |
|---|---|---|
| D1 | No pilot customer | every outcome metric in §7 |
| D2 | No persistence layer implemented (schema written, not run) | multi-session use |
| D3 | No HTTP service for CDI (only the schema/API spec exists) | integration |
| D4 | No latency benchmark | NFR-4 |
| D5 | Hypothesis *drafting* is manual; LLM-assisted drafting is designed but not built | analyst throughput |
| D6 | No inference engine wired; `PosteriorWeight` has no producer yet | any numeric weight |
| D7 | No legal review of the protected-attribute list against GDPR Art. 9 / EU AI Act Annex III | commercial deployment in the EU |
| D8 | Pricing undetermined | see [GTM.md](GTM.md) §4 |
