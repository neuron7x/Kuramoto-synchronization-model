# Decision logic and the action gate

Implemented in [`policy.py`](../policy.py). Verified by
[`test_cdi_policy.py`](../../../tests/services/cdi/test_cdi_policy.py).

---

## 1. The gate

```
                    ┌─────────────────────────────┐
   hypotheses  ───► │                             │
   predictions ───► │          decide()           │ ───► ABSTAIN | ASK | RECOMMEND
   questions   ───► │                             │
   candidate   ───► └─────────────────────────────┘
```

Evaluated in order; the first matching rule wins:

| # | Condition | Mode | Rationale |
|---|---|---|---|
| R0 | no surviving hypothesis | ABSTAIN | nothing left to reason from |
| R1 | ≥2 survivors **and** a question splits ≥2 of them | **ASK** | one question costs less than acting on the wrong model |
| R2 | no survivor is ACTIONABLE | ABSTAIN | no distinction pays for a decision |
| R3 | ≥2 survivors are ACTIONABLE and nothing separates them | ABSTAIN | report the deadlock rather than break it by preference |
| R4 | exactly one ACTIONABLE, no candidate action supplied | ABSTAIN | an insight with no bounded action is not a decision |
| R5 | candidate is not REVERSIBLE and the hypothesis is SPECULATIVE | ABSTAIN | the asymmetry forbids it |
| R6 | otherwise | **RECOMMEND** | one actionable survivor, bounded action |

**ASK outranks RECOMMEND** (R1 before R6) by design. When a cheap probe would change the
answer, asking is strictly better than acting; the ordering makes that structural rather
than a matter of the operator's mood.

## 2. Execution permission

```python
Decision.execute_allowed == (mode is RECOMMEND and reversibility is REVERSIBLE)
```

This is a **floor**, not a permission. Nothing in the package executes anything; a runtime
that integrates CDI must apply its own authorisation on top. `COSTLY_TO_REVERSE` and
`IRREVERSIBLE` recommendations still ship — with `requires_approval = True` — because
withholding them would hide the analysis, not the risk.

## 3. Question selection

```
score(q) = |splits(q) ∩ alive| / max(burden(q), 1)
```

- prohibited questions are removed before scoring;
- a question splitting fewer than 2 survivors is not a probe, it is a formality;
- ties broken toward the lower burden;
- **empty result → `None`**, and the packet records that no observable currently separates
  the survivors. That sentence is the product's most honest output.

Burden is an ordinal 1–5 supplied by the operator, not inferred. A question that would
require asking about a protected attribute is marked `prohibited` with a reason and is
never selected — verified by
`test_a_prohibited_question_is_never_selected_even_if_it_splits_everything`.

## 4. Contradiction reporting

An observation appearing as `supporting` for one survivor and `contradicting` for another
is emitted verbatim into `packet.contradictions`. It is **not** resolved, weighted, or
averaged away. Tombstoned and refuted hypotheses stop generating contradictions, because a
dead model disagreeing with a live one is not a live disagreement.

## 4.1 Domain scope

`build_packet()` takes a mandatory `vertical`. Three refusals:

| Refusal | When |
|---|---|
| `UNSCOPED_DECISION` | no domain named — an unscoped packet is one nobody can refuse on domain grounds |
| `NO_SUCH_VERTICAL` | a domain outside the seven, e.g. `lending` |
| `BLOCKED_DOMAIN` | a domain marked BLOCKED, listing its open dependencies |

A domain field a caller may omit is a policy. One the constructor demands is a
control. See [VERTICALS.md](VERTICALS.md) §3 for why hiring is the blocked case.

## 5. What the gate cannot do

- It cannot rank two actionable hypotheses without a question — by construction (R3).
- It has no utility function. Expected benefit and failure cost are **strings written by a
  human**, not computed quantities. Any future numeric ranking requires a
  `PosteriorWeight`, which requires an engine and a version — currently **UNKNOWN**
  ([PRD.md](PRD.md) §8 D6).
- It does not learn. Nothing in `policy.py` adapts from outcomes; the scoreboard reports
  calibration to humans and stops there.
