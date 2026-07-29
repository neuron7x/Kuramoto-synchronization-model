# Commercial model: tiers, stages, playbooks, packaging

**No price in this document is a number.** Nothing has been sold, no willingness-to-pay
has been measured, and inventing a figure here would be exactly the unprovenanced number
the product refuses to store. Every price reads `UNKNOWN` with the procedure that would
resolve it.

---

## 1. Three tiers

| | **T1 Analyst-Assisted Pilot** | **T2 Operational Decision Workspace** | **T3 Enterprise Cognitive Decision Runtime** |
|---|---|---|---|
| Buyer | one team lead | a function head (sales ops, risk, CS) | CIO / CRO with compliance in the room |
| What ships | facilitated sessions + packets, run by us on the customer's cases | hosted single-tenant workspace, self-serve | deployed in the customer's environment, integrated with their systems |
| Who operates it | us | the customer's analysts | the customer's platform team |
| Core delivered | `services/cdi` core + human facilitation | + API + UI + scoreboard | + SSO, audit export, retention automation, DPA |
| Build state | **buildable today** (core is done; facilitation is human work) | **NOT BUILT** — needs D2, D3 (PRD §8) | **NOT BUILT** — needs everything in ARCHITECTURE §7 |
| Time to deliver | weeks | **UNKNOWN** | **UNKNOWN** |
| Price | **UNKNOWN** — resolve by running three paid pilots at a rate the customer proposes | **UNKNOWN** — per-seat or per-decision, undecided; resolve after T1 usage data | **UNKNOWN** |

The honest commercial position on 2026-07-29: **only T1 can be sold**, because only T1 can
be delivered. Selling T2 today would be selling a schema.

---

## 2. Twelve-stage pipeline

Each stage has an **exit criterion that can fail**. A stage nobody can be rejected at is
not a stage, it is a feeling.

| # | Stage | Exit criterion (falsifiable) |
|---|---|---|
| 1 | Identified | A named decision type, made ≥10×/quarter, with a cost of being wrong the buyer can state |
| 2 | Contacted | A person who owns that decision replies |
| 3 | Problem confirmed | Buyer describes ≥2 recent decisions where the team's model of the counterparty turned out wrong |
| 4 | Gap verified | Buyer cannot produce a written record of what was expected before those decisions — if they can, exit as `NO_GAP` |
| 5 | Boundary accepted | Buyer restates, unprompted, that this does not predict people's minds |
| 6 | Champion identified | Someone commits their own time to a pilot, not just budget |
| 7 | Economic buyer engaged | The person who can sign has heard the boundary from §5, not a summary of it |
| 8 | Pilot scoped | 3 decision types, ≥20 decisions, success and invalidity criteria signed ([PILOT_PROTOCOL.md](PILOT_PROTOCOL.md)) |
| 9 | Pilot running | ≥1 registered prediction per decision in week 1 — if not, stop and diagnose |
| 10 | Pilot read out | Metrics computed per [EVALUATION_PROTOCOL.md](EVALUATION_PROTOCOL.md), including the ones that came out badly |
| 11 | Commercial terms | Price agreed against measured usage, not against the pitch |
| 12 | Deployed / closed-lost | Either in production with an owner named, or a written reason it failed |

**Stage 4 is the disqualifier and it is meant to be used.** A buyer who already registers
predictions does not need this product.

## 3. Qualification fields

**SPICED**, recorded per opportunity:

| Field | What must be in it |
|---|---|
| Situation | the decision type, its frequency, who makes it |
| Pain | a named wrong decision with a stated cost |
| Impact | what changes if the same decision is made with a registered prediction |
| Critical event | the date by which this matters (quarter close, audit, incident review) |
| Decision | who signs, and what evidence they need |

**MEDDICC** additions where enterprise (T3):

Metrics · Economic buyer · Decision criteria · Decision process · Identified pain ·
Champion · Competition.

**Competition is honestly named:** the incumbent is not another vendor, it is *the status
quo of one implicit model*, plus generic LLM note-summarisers. Against the latter, the
differentiator is exactly the refusals — a summariser will happily emit "he seems
motivated, 80 % likely to close".

## 4. Packaging and pricing

Two different things were being conflated here until the gap audit separated them, and
the distinction is the whole of this section.

**A published fee is a commercial decision. A cost-justified price is a measurement.**
The first can be made today by choosing a number and standing behind it. The second
requires timing a delivery, and nobody has.

| Question | Answer |
|---|---|
| Fee of T1 (fixed-scope pilot) | **$12,000 / 150,000 ₴** — a chosen fee, published at `index.html:1358`. It is **not** derived from measured cost and must never be presented as such. |
| Is that fee cost-covering? | **UNKNOWN.** `PricingInvariant` cannot be evaluated: `delivery_hours_cost` and `sales_cost_per_won_deal` are unmeasured. |
| Price of T2 | **UNKNOWN** — and unsellable regardless, since T2 is not built |
| Price of T3 | **UNKNOWN** |
| Unit of value | **UNDECIDED** — candidates: per consequential decision, per analyst seat, per pilot |
| Procedure to resolve the cost question | time one full T1 delivery end to end — every facilitation hour, every packet, every read-out hour — and record the arithmetic before the second quote |

Until that measurement exists, the honest sentence to a buyer is: *"the fee is fixed and
the scope is fixed; whether it covers our cost is something we are still measuring."*
That is a stronger position than a fabricated margin, and it is checkable.

The one thing this document will assert without qualification: **do not price per API
call.** The product's value is concentrated in the packets it refuses to produce, and a
per-call meter pays us for noise.

### 4.1 The auditor

`services/cbi_audit/` is sold separately as the **Cognitive Business Intelligence Gap
Audit** (`index.html`, $4,200 / 54,000 ₴ — again a chosen fee, not a costed one). It is
the same discipline pointed at someone else's system, and its first published run is
pointed at this one:
[`artifacts/cbi_audit/SELF_AUDIT_2026-07-29.md`](../../../artifacts/cbi_audit/SELF_AUDIT_2026-07-29.md).
That run currently returns **FAIL**, and publishing it is the demonstration.

## 5. Playbooks

### 5.1 Discovery (stage 3–4)

Ask in this order; the sequence is the point.

1. "Tell me about a decision in the last quarter about a customer or counterparty that
   turned out to be based on a wrong read."
2. "Before that decision, what did the team expect to happen?"
3. "Where is that written down?" — **the silence after this question is the product.**
4. "Was there a second explanation on the table? Who argued it?"
5. "If the second explanation had been right, what would you have seen first?"

Do not describe the product before question 5.

### 5.2 The boundary conversation (stage 5)

Say all of this out loud, before any commercial talk:

- It does not read minds. It reads records of what people did and said.
- It will often say *I don't know* and *no question here separates these two stories*.
- It will refuse to score anyone on protected attributes, and refuses at the type level,
  not by policy.
- It will not give a probability unless something computed one; today, nothing does.
- If your team already writes down what it expects before deciding, you do not need us.

A buyer who is disappointed by this conversation is a buyer who will be disappointed by
the product. Losing them at stage 5 is a successful stage 5.

### 5.3 Objection handling

| Objection | Answer |
|---|---|
| "Our CRM already scores deals" | A score is one model with no rival and no registered prediction. Ask what the score predicted last quarter and where that is recorded. |
| "Can't ChatGPT do this?" | It can draft the hypotheses — that is why drafting is the one place we allow an LLM. It will not refuse an unfalsifiable one, and it will invent a percentage on request. |
| "Too slow, my reps won't do it" | One prediction per consequential decision. If the team will not write one sentence about what they expect, the pilot has already told you something about the decision quality. |
| "We need a probability" | You need a defensible one. Below 20 resolved predictions the number is noise; we will show you the counts and the interval when there is one. |
| "What's the ROI?" | **UNKNOWN.** No pilot has run. What we can commit to is measurement: [EVALUATION_PROTOCOL.md](EVALUATION_PROTOCOL.md) defines the numbers, including the ones that would kill the product. |

### 5.4 Rules for the seller

1. Never quote a price that is not in this document. There are none.
2. Never demo a capability that is SPEC-ONLY without saying the word.
3. Never say "should work".
4. Disqualify at stage 4 rather than discount at stage 11.
