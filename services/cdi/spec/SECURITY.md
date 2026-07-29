# Security, privacy and the ethical boundary

This product holds inferences about identifiable people. That fact sets the bar, not the
sensitivity label the customer picks.

**Status: the boundary is enforced in code (L1); the service-level controls are
SPEC-ONLY.** Nothing below should be read as an operating control that exists today.

---

## 1. Data classes

| Class | Examples | Handling |
|---|---|---|
| **Observation** | "did not forward the order form", a call transcript line | source mandatory; retention per policy; never emitted in events |
| **Latent estimate** | "budget authority delegated to procurement" | inference about a person — the highest-risk object here |
| **Prediction / outcome** | "procurement joins the next call" | operational, low sensitivity, high audit value |
| **Packet** | the deliverable | contains latents; treated as the most sensitive artefact |
| **Refusal log** | code + endpoint + principal | no personal content by construction |

## 2. Refusals as controls

The following are not policies. They are constructors that raise:

| Control | Mechanism | Test |
|---|---|---|
| No protected-attribute inference | `refuse_protected()` regex over latent variable names | `test_protected_attributes_cannot_be_stored_whatever_the_intent` |
| No ungrounded confident inference | `LatentEstimate.__post_init__` | `test_a_confident_estimate_with_no_observation_behind_it_is_refused` |
| No unattributed probability | `PosteriorWeight.__post_init__` | `test_a_number_without_the_engine_that_made_it_cannot_be_stored` |
| No self-approval | `DecisionPacket.__post_init__` | `test_a_packet_cannot_arrive_pre_approved` |
| No unfalsifiable advice | `DecisionPacket.__post_init__` | `test_a_recommendation_with_no_registered_prediction_cannot_be_packaged` |

The regex is deliberately blunt and will produce false positives (a legitimate variable
named `health_of_the_pipeline` is refused). That trade is chosen: a false refusal costs a
rename, a false acceptance costs a person.

**Known weakness, stated plainly:** the refusal matches *names*, not *meanings*. A latent
variable called `pattern_7` carrying an inference about someone's religion passes. No
regex closes that; it is closed by review of the latent-variable register (§6) and by the
fact that the basis observations are inspectable. This is a real hole and it is not
mitigated by anything in the code.

## 3. Threat model

| Threat | Vector | Mitigation | State |
|---|---|---|---|
| Backdated prediction | client sets `registered_at` | server supplies it; `LATE_REGISTRATION` on closed windows | code ✔ / server SPEC |
| Clock manipulation | host clock moved back | trusted time source; alert on `cdi_late_registration_attempts` | **SPEC-ONLY** |
| Cross-tenant leakage | shared database | one database per account; `account_id` on every key | **SPEC-ONLY** |
| Prompt injection via case narrative | attacker-controlled text reaching a drafting LLM | drafting is isolated at L2, output enters as SPECULATIVE, and a drafted hypothesis with no failure condition is refused | **SPEC-ONLY** (L2 unbuilt) |
| Inference laundering | protected attribute renamed to a neutral variable | latent register review | **weak** — see §2 |
| Packet tampering | edit an emitted packet | `body_sha256`, append-only triggers | schema ✔ / not deployed |
| Insider export | analyst downloads all latents | audit events, export rate limits | **SPEC-ONLY** |
| Scope creep into HR/credit decisions | customer applies it to hiring or lending | contractual prohibition + refusal list; **no technical control exists** | **UNRESOLVED** |

The last row is the one to worry about commercially. Nothing in the code prevents a
customer from pointing this at candidates instead of buyers. That is a contract and
qualification problem ([GTM.md](GTM.md) stage 5), and it should be treated as a real
deployment risk rather than a disclaimer.

## 4. Retention (SPEC-ONLY)

| Object | Default TTL | Basis |
|---|---|---|
| Observation | 180 days | operational necessity |
| Latent estimate | 180 days, or on hypothesis tombstone + 30 days | minimisation |
| Prediction / outcome | 24 months | calibration needs history |
| Decision packet | 24 months | audit and review |
| Audit / refusal events | 24 months | audit |

Deletion emits `cdi.retention.deleted` with a count. A retention policy with no evidence
of deletion is a paragraph, not a control.

## 5. Subject rights (SPEC-ONLY)

- **Access:** export of every observation, latent estimate and packet naming the subject.
- **Rectification:** an observation is superseded, never edited — `cdi.observation.superseded`.
- **Erasure:** deletes observations and latents; retains predictions/outcomes in
  de-identified form, because deleting the calibration record would let an operator erase
  their own error history. This tension is real and is a question for legal review (D7).
- **Objection to automated decision-making:** the product never decides automatically;
  `execute_allowed` is false for anything irreversible and no execution path exists.

## 6. The latent-variable register

Every distinct `variable` name in use, per account, with counts and an owner. Reviewed at
least quarterly. This is the only defence against §2's known weakness, and it depends on a
human actually reading it.

## 7. Regulatory posture — unresolved

| Question | Status |
|---|---|
| EU AI Act classification (Annex III limited/high risk, depending on use) | **UNKNOWN — needs counsel** |
| GDPR Art. 22 (automated decisions) applicability | likely out of scope since a human decides — **not reviewed** |
| GDPR Art. 9 (special categories) vs the refusal list | list drafted by engineers, **not reviewed by counsel** |
| DPIA | **not performed** |
| Sub-processor and hosting terms | **not drafted** |

No claim of compliance is made anywhere in this repository, and none should be made in a
sales conversation until the rows above have owners and dates.
