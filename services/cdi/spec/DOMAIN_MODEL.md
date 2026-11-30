# Domain model

Every object below is either implemented in [`services/cdi/`](../) or marked
**SPEC-ONLY**. Nothing is described as existing that does not.

---

## 1. Object register

| # | Object | Status | Owner module | One-line meaning |
|---|---|---|---|---|
| 1 | `Actor` | SPEC-ONLY | — | The person or organisation a decision is about |
| 2 | `Account` | SPEC-ONLY | — | The tenant boundary; every row carries `account_id` |
| 3 | `Observation` | **CODE** | `model.py` | Something recorded as having happened, with a source |
| 4 | `ObservationKind` | **CODE** | `model.py` | ACTION / STATEMENT / ARTIFACT / SYSTEM_EVENT |
| 5 | `LatentEstimate` | **CODE** | `model.py` | An inferred goal/constraint, owned by one hypothesis |
| 6 | `Hypothesis` | **CODE** | `model.py` | One competing explanation + the conditions that kill it |
| 7 | `HypothesisStatus` | **CODE** | `model.py` | 10-state lifecycle (§3) |
| 8 | `PosteriorWeight` | **CODE** | `model.py` | A number, with the engine and version that produced it |
| 9 | `Confidence` | **CODE** | `model.py` | ANCHORED / EXTRAPOLATED / SPECULATIVE / UNKNOWN |
| 10 | `Prediction` | **CODE** | `registry.py` | Falsifiable expectation, registered before its window shuts |
| 11 | `Outcome` | **CODE** | `registry.py` | What happened, evidenced, written once |
| 12 | `Question` | **CODE** | `registry.py` | A probe, its burden, and what it would split |
| 13 | `PredictionRegistry` | **CODE** | `registry.py` | Append-only ledger + scoreboard |
| 14 | `Recommendation` | **CODE** | `packet.py` | A bounded action proposal with stop conditions |
| 15 | `Reversibility` | **CODE** | `model.py` | REVERSIBLE / COSTLY_TO_REVERSE / IRREVERSIBLE |
| 16 | `Decision` | **CODE** | `policy.py` | ABSTAIN / ASK / RECOMMEND + the reason |
| 17 | `DecisionPacket` | **CODE** | `packet.py` | The deliverable; immutable once emitted |
| 18 | `Approval` | SPEC-ONLY | — | Human sign-off recorded against a packet, after the fact |
| 19 | `RefusalEvent` | SPEC-ONLY | — | A logged `CDIError`: what was refused and why |
| 20 | `RetentionPolicy` | SPEC-ONLY | — | Per-object TTL and deletion proof |
| 21 | `AuditEvent` | SPEC-ONLY | — | Append-only event stream (see [EVENTS.md](EVENTS.md)) |

---

## 2. The six separations

The model exists to keep these apart. Collapsing any pair is the failure mode:

```
Observation ─┬─ ACTION      "did X"          ← behaviour
             ├─ STATEMENT   "said X"         ← speech, NOT belief
             ├─ ARTIFACT    a document
             └─ SYSTEM_EVENT a log line

LatentEstimate   "wants X" / "is constrained by Y"   ← inference, owned by a hypothesis
Prediction       "if H, then Z by date D"            ← registered ex ante
Recommendation   "do W, stop if S"                   ← proposal, never execution
Outcome          "Z happened / did not"              ← recorded ex post
```

`Observation.is_speech` exists so a caller cannot silently promote *said* to *believes*.

---

## 3. Hypothesis lifecycle

```
                  ┌──────────────────────────────────────┐
                  │                                      │
   FORMED ──bind──► BOUND ──classify──┬──► ACTIONABLE ───┤
     │                                │                  │
     │                                ├──► NON_ACTIONABLE│
     │                                │                  │
     │                                └──► UNTESTED ─────┤
     │                                                   │
     │                          outcome supports ────────┼──► SUPPORTED
     │                          outcome refutes  ────────┼──► REFUTED
     │                          merged with rival ───────┼──► MERGED
     │                          split into two ──────────┼──► SPLIT
     └──tombstone(reason)───────────────────────────────►└──► TOMBSTONED
```

Rules that hold at every edge:

- **No transition to SUPPORTED without a resolved prediction.** Surviving is not support.
- **TOMBSTONED requires a reason string.** `SILENT_REJECTION` otherwise.
- **REFUTED and TOMBSTONED are retained.** Deleting them erases the disagreement, which
  is precisely the artefact a reviewer needs six weeks later.
- **UNTESTED is a terminal embarrassment, not a resting state.** A board where every
  survivor is UNTESTED means nothing was tried, and the packet says so.

Implemented: `FORMED`, `BOUND`, `ACTIONABLE`, `NON_ACTIONABLE`, `UNTESTED`, `TOMBSTONED`.
**SPEC-ONLY:** `SUPPORTED`, `REFUTED`, `MERGED`, `SPLIT` — the enum members exist and the
policy treats `REFUTED` as dead, but no transition function writes them yet (see
[PRD.md](PRD.md) §8 D2).

---

## 4. Actor state (the thing being modelled)

An `ActorState` is **not** a stored record of a person's mind. It is the current set of
surviving hypotheses about them, plus what separates those hypotheses:

```
ActorState(actor_id) := {
    surviving          : [Hypothesis]           # ≥1; if 0 the board is empty and we abstain
    tombstoned         : [Hypothesis]           # retained, with reasons
    open_predictions   : [Prediction]           # windows not yet closed
    resolved           : [(Prediction, Outcome)]
    discriminating_qs  : [Question]             # those that split ≥2 survivors
    unknowns           : [str]                  # named gaps, not silence
}
```

The state is **derived**, never asserted. There is no field anywhere that says what the
actor "is". SPEC-ONLY as a persisted object; computable today from the code objects.

---

## 5. Invariants over the model

| ID | Invariant | Enforced |
|---|---|---|
| CDI-1 | Every `LatentEstimate` with confidence ≠ UNKNOWN has ≥1 basis observation | constructor |
| CDI-2 | Every `Hypothesis` has ≥1 failure condition | constructor |
| CDI-3 | `Prediction.window_closes_at > registered_at` | constructor |
| CDI-4 | `Outcome.observed_at ≥ Prediction.registered_at` | registry |
| CDI-5 | One outcome per prediction | registry |
| CDI-6 | Every `PosteriorWeight` ∈ [0,1] with non-empty engine and version | constructor |
| CDI-7 | No latent variable name matches the protected-attribute pattern | constructor |
| CDI-8 | A packet with a recommendation has ≥1 prediction | constructor |
| CDI-9 | A packet is never emitted approved | constructor |
| CDI-10 | Hit-rate withheld below 20 resolved predictions | `scoreboard()` |

Each row has a test named in [PRD.md](PRD.md) §4.
