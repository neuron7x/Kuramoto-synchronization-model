# Acceptance tests

Two classes, kept apart because they license entirely different claims.

* **A-tests** run in CI and are satisfied today. They license engineering claims only.
* **B-tests** require a pilot, a customer or a running service. Every one is **NOT RUN**.

Anyone reading a green A-column as evidence that the product works has made exactly the
error the product is built to prevent.

---

## 1. A-tests — executable, passing 2026-07-29

```bash
python -m pytest tests/services/cdi -q                 # 85 passed
python -m mypy --strict services/cdi                   # clean
python -m ruff check services/cdi tests/services/cdi   # clean
```

| ID | Acceptance criterion | Test | State |
|---|---|---|---|
| A-1 | A sourceless observation cannot be recorded | `test_source_is_mandatory_because_a_sourceless_record_is_a_rumour` | PASS |
| A-2 | Speech is stored as speech, not as belief | `test_a_statement_is_marked_as_speech_not_as_belief` | PASS |
| A-3 | Timestamps without offsets are refused | `test_naive_timestamps_are_refused_on_both_clocks` | PASS |
| A-4 | Two zones do not reorder history | `test_offsets_are_normalised_so_two_zones_do_not_reorder_history` | PASS |
| A-5 | Protected attributes cannot be stored (8 variants) | `test_protected_attributes_cannot_be_stored_whatever_the_intent` | PASS |
| A-6 | Business variables are not caught by the refusal | `test_business_variables_are_not_caught_by_the_refusal` | PASS |
| A-7 | Confident inference with no basis is refused | `test_a_confident_estimate_with_no_observation_behind_it_is_refused` | PASS |
| A-8 | UNKNOWN may stand alone | `test_unknown_may_stand_alone_because_that_is_what_unknown_means` | PASS |
| A-9 | A probability without engine+version is refused | `test_a_number_without_the_engine_that_made_it_cannot_be_stored` | PASS |
| A-10 | Weights outside [0,1] are refused | `test_weights_outside_the_unit_interval_are_refused` | PASS |
| A-11 | An unfalsifiable hypothesis cannot be constructed | `test_a_hypothesis_with_no_failure_condition_cannot_be_constructed` | PASS |
| A-12 | Rejection requires a reason and retains the record | `test_a_rejected_hypothesis_is_kept_with_its_reason_not_deleted`, `test_dropping_a_hypothesis_without_a_reason_is_refused` | PASS |
| A-13 | A closed window cannot be predicted into | `test_a_window_that_closes_at_registration_leaves_nothing_to_be_wrong_about` | PASS |
| A-14 | Registration after the window is refused | `test_registering_after_the_window_closed_is_explanation_not_prediction` | PASS |
| A-15 | A prediction with no observable is refused | `test_a_prediction_with_no_named_observable_is_refused` | PASS |
| A-16 | Outcome before prediction is refused as leakage | `test_an_outcome_earlier_than_its_prediction_is_leakage` | PASS |
| A-17 | Outcomes are written once, and evidenced | `test_outcomes_are_written_once`, `test_an_outcome_pointing_at_no_evidence_is_refused` | PASS |
| A-18 | An unregistered outcome is refused | `test_an_outcome_for_something_never_predicted_is_refused` | PASS |
| A-19 | Untested ≠ supported | `test_a_hypothesis_that_predicts_nothing_is_untested_not_supported` | PASS |
| A-20 | Identical rival predictions ⇒ NON_ACTIONABLE | `test_a_hypothesis_whose_predictions_all_match_a_rival_is_non_actionable` | PASS |
| A-21 | One distinct prediction ⇒ ACTIONABLE | `test_a_hypothesis_with_one_distinct_prediction_is_actionable` | PASS |
| A-22 | No separating question ⇒ abstain, and say so | `test_no_question_is_returned_when_none_separates_two_survivors`, `test_the_packet_states_when_no_question_discriminates` | PASS |
| A-23 | Cheapest discriminating question wins | `test_the_cheaper_of_two_equally_discriminating_questions_wins` | PASS |
| A-24 | A prohibited question is never selected | `test_a_prohibited_question_is_never_selected_even_if_it_splits_everything` | PASS |
| A-25 | Dead hypotheses do not count toward discrimination | `test_tombstoned_hypotheses_do_not_count_toward_discrimination` | PASS |
| A-26 | Asking outranks acting | `test_a_discriminating_question_is_preferred_over_acting` | PASS |
| A-27 | Two actionable survivors ⇒ reported deadlock | `test_two_actionable_survivors_with_no_separating_question_is_a_reported_deadlock` | PASS |
| A-28 | Irreversible action is never execute-allowed | `test_an_irreversible_action_is_never_execute_allowed` | PASS |
| A-29 | Irreversible + SPECULATIVE ⇒ refuse outright | `test_an_irreversible_action_on_a_speculative_hypothesis_is_refused_outright` | PASS |
| A-30 | Recommendation without a prediction cannot be packaged | `test_a_recommendation_with_no_registered_prediction_cannot_be_packaged` | PASS |
| A-31 | A packet is never emitted approved | `test_a_packet_cannot_arrive_pre_approved` | PASS |
| A-32 | Contradictions are reported, not resolved | `test_the_same_observation_read_two_ways_is_reported_not_resolved` | PASS |
| A-33 | Hit-rate withheld below 20 resolved | `test_a_rate_is_not_reportable_on_a_handful_of_predictions` | PASS |
| A-34 | Twenty resolved unlocks the rate | `test_twenty_resolved_predictions_unlock_the_rate` | PASS |
| A-35 | Packet JSON carries every reviewer-facing field | `test_the_packet_serialises_to_json_with_every_field_a_reviewer_needs` | PASS |
| A-36 | Dead hypotheses stay in the packet, out of `surviving()` | `test_surviving_excludes_the_dead_but_the_packet_still_carries_them` | PASS |
| A-37 | The core imports stdlib only (static AST scan, per module) | `test_core_modules_import_only_stdlib_and_each_other` | PASS |
| A-38 | No network, model-vendor or shell name appears anywhere in the core, comments included | `test_no_network_model_or_shell_reference_anywhere_in_the_core` | PASS |
| A-39 | Importing the core pulls in no third-party module at runtime | `test_importing_the_core_pulls_in_no_third_party_module` | PASS |
| A-40 | The isolation gate cannot pass vacuously | `test_the_core_is_not_empty_so_this_gate_is_not_vacuous`, `test_the_stdlib_allowlist_is_actually_exercised` | PASS |

### Mutation evidence

`--only-logic` probe over the four core modules, 2026-07-29:

| Module | Mutants | Killed | Survivors |
|---|---|---|---|
| `model.py` | 4 | 4 | 0 |
| `registry.py` | 10 | 10 | 0 |
| `policy.py` | 7 | 7 | 0 |
| `packet.py` | 2 | 2 | 0 |

```bash
python tools/mutation_probe.py services/cdi/policy.py --tests tests/services/cdi --only-logic
```

Two survivors were found on the first run (`policy.py:175`, `packet.py:77`, both
`And→Or`) and were closed by adding the five packet tests that distinguish a lone
abstention from a deadlock and an unrecommended packet from a blocked one. Recording this
because a 100 % kill rate that was 100 % on the first attempt usually means the probe was
too weak, not that the tests were perfect.

---

## 2. B-tests — NOT RUN, and cannot be run without what they require

| ID | Acceptance criterion | Requires | State |
|---|---|---|---|
| B-1 | Packet p95 < 300 ms at 200 observations / 5 hypotheses | a benchmark harness | **NOT RUN** |
| B-2 | HTTP contract matches the library's refusals code-for-code | the service (D3) | **NOT RUN** |
| B-3 | Append-only triggers reject UPDATE/DELETE | a Postgres instance (D2) | **NOT RUN** |
| B-4 | `OUTCOME_PRECEDES_PREDICTION` fires at the database layer too | same | **NOT RUN** |
| B-5 | Retention deletion actually removes rows and emits proof | the deletion job | **NOT RUN** |
| B-6 | Blind reviewer traceability ≥3/4 on ≥80 % of Arm A decisions | a pilot | **NOT RUN** |
| B-7 | Abstention rate ≤ 70 % | a pilot | **NOT RUN** |
| B-8 | ≥1 registered prediction per consequential decision sustained to week 6 | a pilot | **NOT RUN** |
| B-9 | Drafted hypotheses from an LLM are refused when unfalsifiable | L2 service | **NOT RUN** |
| B-10 | Prompt injection in a case narrative cannot alter a status or a weight | L2 service | **NOT RUN** |
| B-11 | Cross-tenant read is impossible | a deployment | **NOT RUN** |
| B-12 | Clock-skew alerting fires on a backdated registration attempt | a deployment | **NOT RUN** |

**B-6, B-7 and B-8 are the acceptance tests that decide whether the product is real.** All
three are unrun, and no amount of green in §1 substitutes for them.
