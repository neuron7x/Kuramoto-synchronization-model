# Pilot protocol

A pilot that cannot fail is a demo with an invoice attached. This document defines the
conditions under which the pilot is declared **invalid** before anyone argues about the
result, and the conditions under which it counts as a **failure of the product**.

---

## 1. Shape

| Parameter | Value |
|---|---|
| Duration | 8 weeks (6 weeks running + 2 weeks for windows to close) |
| Decision types | exactly 3, named in advance |
| Decisions | ≥20 per type, ≥60 total |
| Participants | ≥4 analysts, ≥2 of whom did not choose to be in the pilot |
| Registered predictions | ≥1 per consequential decision |
| Prediction window | ≤ 4 weeks, so outcomes land inside the pilot |

Sixty decisions is not a sample that supports a rate with a tight interval; it is the
minimum at which the *process* metrics (§4) become readable. Anyone claiming a hit-rate
from 60 decisions is misreading the ledger — `scoreboard()` will refuse below 20 resolved,
and above that the interval is still wide.

## 2. Arms

Assignment is by **decision**, not by analyst, and is made before the decision is
discussed:

- **Arm A (CDI):** hypotheses board, registered prediction, packet.
- **Arm B (control):** the team's normal process, plus one written sentence: *what do you
  expect to happen, observable by when*.

Arm B exists because it isolates the product from its cheapest imitation. If writing one
sentence produces the same improvement as the whole system, the honest conclusion is that
the customer should write one sentence.

**This is not a randomised controlled trial of decision quality.** Analysts are not blind,
assignment is not concealed after the fact, and outcomes are affected by the decisions
themselves. The design measures process differences and states this limit rather than
laundering it.

## 3. Roles

| Role | Who | Commitment |
|---|---|---|
| Champion | customer | 2 h/week, attends every read-out |
| Analysts | customer | ≤10 min per decision |
| Facilitator | us | runs hypothesis sessions in T1 |
| Reviewer | customer, not in the arms | scores traceability blind to arm |
| Data owner | customer | signs the retention and deletion terms before week 1 |

## 4. What is measured

Defined in full in [EVALUATION_PROTOCOL.md](EVALUATION_PROTOCOL.md). Headline set:

| # | Metric | Instrument |
|---|---|---|
| M1 | Registered predictions per consequential decision | ledger count |
| M2 | Competing hypotheses per decision (≥2?) | board count |
| M3 | Share of decisions with a retrievable trace at week 8 | blind reviewer |
| M4 | Abstention rate | packet modes |
| M5 | Overrides: human went against the packet | `cdi.decision.overridden` |
| M6 | Resolved predictions and their counts (hits/misses) | scoreboard, **no rate below 20** |
| M7 | Time per decision, both arms | timestamps |

M5 is not a failure signal. A high override rate with recorded reasons is the system
working: the disagreement is now visible.

## 5. Invalidity conditions — declared before the pilot starts

If any of these hold, the pilot yields **no verdict about the product**:

| ID | Condition | Why it invalidates |
|---|---|---|
| INV-1 | Fewer than 40 decisions completed | the process metrics are unreadable |
| INV-2 | Fewer than 3 analysts participated throughout | one person's habits dominate |
| INV-3 | ≥30 % of predictions registered after the fact was known | the ledger was gamed; note that the code refuses this, so it can only happen by clock manipulation |
| INV-4 | Arm assignment changed after decisions were discussed | selection contaminates both arms |
| INV-5 | A major exogenous event hit the decision domain (reorg, pricing change, layoff) | the outcomes stop being about the decisions |
| INV-6 | The customer's own records already met §M1–M3 at baseline | `NO_GAP`; stage 4 of [GTM.md](GTM.md) should have caught it |
| INV-7 | Facilitator authored ≥50 % of the hypotheses in Arm A | we measured our own analyst, not the product |

INV-7 is the uncomfortable one for T1 and is stated because T1 is the tier we can actually
deliver. A T1 pilot that passes only because a skilled facilitator was in the room has
demonstrated the facilitator.

## 6. Product-failure conditions

Distinct from invalidity: these mean the pilot ran correctly and the product lost.

- **F1** Arm A shows no improvement over Arm B on M2 and M3.
- **F2** Abstention above 70 % of packets (PRD §7 S2).
- **F3** Median analyst time per decision in Arm A exceeds Arm B by more than 10 minutes
  with no M2/M3 gain.
- **F4** Analysts stop registering predictions by week 4 without being told to.

## 7. Read-out

One document, produced by us, containing:

1. every metric in §4, including the ones that came out against us;
2. each invalidity condition, checked and marked;
3. the packets a blind reviewer could not trace, quoted;
4. what remains UNKNOWN and what would resolve it;
5. a verdict from the same vocabulary this project uses everywhere:
   `PASS` / `PASS_WITH_CAVEATS` / `FAIL` / `INVALID`.

Nothing in the read-out is negotiated with the customer before it is written.
