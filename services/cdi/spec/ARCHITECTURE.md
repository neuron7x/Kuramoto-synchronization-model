# System architecture, deployment topology and monitoring

**Implementation status: the core library exists; the service around it does not.**
Everything in §2–§6 is a design to be built, and is labelled SPEC-ONLY where that is so.
See [PRD.md](PRD.md) §8 for the dependency list this section rests on.

---

## 1. Layering

```
┌──────────────────────────────────────────────────────────────┐
│ L4  Surfaces        analyst UI · CRM panel · API clients     │ SPEC-ONLY
├──────────────────────────────────────────────────────────────┤
│ L3  Service         HTTP API · authn/z · tenancy · webhooks  │ SPEC-ONLY
├──────────────────────────────────────────────────────────────┤
│ L2  Assist          hypothesis drafting · question drafting  │ SPEC-ONLY
│                     (LLM lives ONLY here)                    │
├──────────────────────────────────────────────────────────────┤
│ L1  Core            model · registry · policy · packet       │ ★ BUILT
│                     stdlib-only · no network · deterministic │
├──────────────────────────────────────────────────────────────┤
│ L0  Store           append-only events · packets · ledger    │ SPEC-ONLY (schema written)
└──────────────────────────────────────────────────────────────┘
```

**The load-bearing rule: L1 has no dependency on L2.** Every refusal, every status
transition, every gate decision is computed by stdlib code that cannot call a model. An
LLM outage degrades drafting throughput; it cannot degrade a single invariant.

Verify the rule mechanically:

```bash
python -m pytest tests/services/cdi -q
```

`services/cdi/*.py` imports `hashlib`, `json`, `re`, `dataclasses`, `datetime`, `enum`,
`typing` — nothing else.

---

## 2. LLM role boundary

| Task | LLM allowed | Why |
|---|---|---|
| Draft candidate hypotheses from a case narrative | **yes** | generation is cheap and reviewable |
| Draft candidate questions | **yes** | same |
| Summarise an observation for display | **yes** | lossy but not load-bearing |
| Decide which hypothesis survives | **no** | that is `classify()` over registered predictions |
| Select the next question | **no** | that is `select_question()`, a ranked computation |
| Emit a probability | **no** | `PosteriorWeight` requires a named engine + version |
| Write a failure condition | **assist only** | a human must accept it; an unfalsifiable hypothesis is refused at construction, so a bad draft fails loudly |
| Approve an action | **never** | `SELF_APPROVAL` |

Every LLM-drafted object enters the system as `Confidence.SPECULATIVE` and carries the
drafting model's identifier. **SPEC-ONLY:** the drafting service is not implemented; today
hypotheses are authored by callers.

---

## 3. Probabilistic inference boundary

Three tiers, only the first of which exists:

1. **Ordinal (BUILT).** `Confidence` tags plus counts. No arithmetic on beliefs.
2. **Enumerated posterior (SPEC-ONLY).** With a finite hypothesis set and a hand-specified
   likelihood table, a Bayes update is exact and auditable; the result is a
   `PosteriorWeight(engine="bayes-enumerate", model_version=…)`. Requires a likelihood
   table nobody has yet elicited — **UNKNOWN**.
3. **Learned likelihoods (NOT PLANNED).** Would require outcome volume that no pilot will
   produce within the first year. Listed so it is not silently assumed.

Until tier 2 ships, the honest answer to "how likely is it?" is a count of resolved
predictions and the word UNKNOWN.

---

## 4. Deployment topology (SPEC-ONLY)

```
        ┌────────────┐        ┌─────────────────────────────┐
client ─►  reverse   ├────────►  cdi-api (stateless)        │
        │  proxy/TLS │        │  uid 10001 · read-only fs   │
        └────────────┘        │  no egress except store     │
                              └───────┬──────────┬──────────┘
                                      │          │
                            ┌─────────▼───┐  ┌───▼──────────────┐
                            │ Postgres    │  │ object store     │
                            │ append-only │  │ packets (WORM)   │
                            └─────────────┘  └──────────────────┘
```

- **Single tenant per database.** Cross-account inference is prevented by not having the
  data in the same place, not by a `WHERE` clause.
- **No outbound network from the API container** other than to the store. Drafting (L2), if
  ever built, runs as a separate service with its own egress policy and its own audit log.
- Container hardening follows the pattern already used for `evidence_api`: read-only root
  filesystem, non-root uid, pinned dependencies, memory and CPU caps.

## 5. Monitoring plan (SPEC-ONLY)

Signals that would actually catch this product failing — not uptime theatre:

| Signal | Alert condition | What it means |
|---|---|---|
| `cdi_abstain_ratio` | > 0.70 over 7 days | the system almost never has anything to say (PRD §7 S2) |
| `cdi_predictions_per_decision` | < 1.0 over 7 days | users are bypassing the registry (S4) |
| `cdi_untested_survivor_ratio` | > 0.60 | hypotheses accumulate untested; the board is decorative |
| `cdi_refusals_total{code}` | any new code appearing | a caller is systematically trying something the boundary forbids |
| `cdi_packet_latency_p95` | > 300 ms | NFR-4 — **no baseline measured yet** |
| `cdi_late_registration_attempts` | > 0 | someone is trying to backdate predictions; escalate to §7 |
| `cdi_outcome_lag_days_p50` | > window length | outcomes are recorded so late the ledger is stale |

Deliberately **not** a headline metric: hypothesis accuracy. Below 20 resolved predictions
per analyst the number is noise, and `scoreboard()` refuses to compute it.

## 6. Failure modes and degradation

| Failure | Behaviour | Fail direction |
|---|---|---|
| Store unavailable | reject writes, serve nothing from cache | **closed** |
| Drafting service down | packets still generated from existing hypotheses | degraded, honest |
| Clock skew | naive/skewed timestamps refused at construction | **closed** |
| Malformed input | `CDIError` with a named code, logged as `RefusalEvent` | **closed** |
| Partial packet (some field unknown) | field carries UNKNOWN; packet still ships | **open by design** — silence would be worse than a marked gap |

## 7. What is not designed yet

- Authentication and authorisation model (roles exist in the PRD; no implementation).
- Multi-region, backup/restore, and disaster recovery.
- Rate limiting and abuse handling.
- The drafting service's prompt-injection surface — a case narrative is attacker-controlled
  text in several plausible deployments.
