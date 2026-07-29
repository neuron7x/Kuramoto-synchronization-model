# Event taxonomy

Append-only. Every row lands in `cdi.audit_event`; refusals additionally land in
`cdi.refusal_event`. **SPEC-ONLY** — no emitter is implemented.

The test of this taxonomy is not completeness. It is: *can a reviewer reconstruct, from
events alone, why a decision was made and what was known at the time?* Anything that does
not serve that reconstruction is not an event here.

---

## 1. Naming

```
cdi.<aggregate>.<past-tense-verb>
```

Past tense only. `cdi.hypothesis.forming` would be a UI state, not a fact.

## 2. Register

| Event | Payload (beyond the envelope) | Why a reviewer needs it |
|---|---|---|
| `cdi.observation.recorded` | kind, source, occurred_at, sensitivity | what was known, and when it entered |
| `cdi.observation.superseded` | replaced_by, reason | corrections are visible, not silent |
| `cdi.hypothesis.formed` | claim, failure_conditions, author | that a rival existed at all |
| `cdi.hypothesis.bound` | supporting[], contradicting[] | which evidence was read which way |
| `cdi.hypothesis.classified` | status, rivals_considered | why it counted as actionable |
| `cdi.hypothesis.tombstoned` | reason | the disagreement, preserved |
| `cdi.latent.estimated` | variable, confidence, basis[] | what was inferred and on what |
| `cdi.latent.refused` | variable, code | that the boundary held |
| `cdi.prediction.registered` | statement, observable, window_closes_at | the ex-ante commitment |
| `cdi.prediction.window_closed` | prediction_id | that the clock ran out unresolved |
| `cdi.outcome.recorded` | happened, evidence_ids[], observed_at | the ex-post fact |
| `cdi.question.selected` | question_id, score, burden, alternatives[] | why this probe and not another |
| `cdi.question.abstained` | reason | that nothing separated the survivors |
| `cdi.decision.generated` | mode, reason, body_sha256 | the packet, byte-identifiable |
| `cdi.decision.approved` | approved_by, acknowledged_stop_conditions | who took responsibility |
| `cdi.decision.overridden` | overridden_by, action_taken, note | the human went the other way — the most valuable event in the set |
| `cdi.refusal.raised` | code, endpoint, principal | attempts to cross the boundary |
| `cdi.retention.deleted` | object_name, count, policy | that deletion actually happened |

## 3. Envelope

```json
{
  "event_id": 10471,
  "event_type": "cdi.prediction.registered",
  "account_id": "acc_…",
  "subject_id": "P1",
  "principal": "user_…",
  "occurred_at": "2026-07-29T12:00:00+00:00",
  "schema_version": "cdi/2026.07.29",
  "payload": { }
}
```

`occurred_at` always carries an offset. Naive timestamps are refused at construction in
the core; the event stream inherits that.

## 4. What is deliberately not an event

- Nothing carries the *body* of an observation. The event says a record with a given
  source and kind arrived; the content lives in `observation` under its retention policy.
- No event carries a `PosteriorWeight` without `engine` and `model_version`; an
  unattributed number cannot be constructed, so it cannot be emitted.
- There is no `cdi.actor.profiled`. There is no profile.

## 5. Consumers (SPEC-ONLY)

| Consumer | Events | Purpose |
|---|---|---|
| Scoreboard projection | `prediction.*`, `outcome.recorded` | calibration counts |
| Monitoring | `refusal.raised`, `question.abstained`, `decision.generated` | the signals in [ARCHITECTURE.md](ARCHITECTURE.md) §5 |
| Compliance export | `latent.*`, `retention.deleted` | what was inferred about whom, and its deletion |
| Override analysis | `decision.overridden` | where the model and the operator disagree, which is where the product either learns or dies |
