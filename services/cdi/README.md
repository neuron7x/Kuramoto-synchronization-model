# Cognitive Decision Intelligence

Competing explanations of a person's goals and constraints, kept falsifiable.

**What exists:** the core library — state model, prediction registry, action gate,
decision packet — plus the seven vertical bindings over it. Stdlib-only, `mypy --strict`
clean, 111 tests, 26/26 logic mutants killed.

**What does not exist:** the HTTP service, the database, the UI, the drafting layer, and
any pilot data. Every specification document below marks SPEC-ONLY where that is so.

---

## The claim

> Given a set of **recorded observations** about an actor, maintain **several competing
> explanations** of their goals and constraints, state **what each predicts differently**,
> select **the question that separates them**, and produce a **decision packet** where
> every inference traces to an observation or reads UNKNOWN.

Not mind-reading, not scoring, not autonomous. See [spec/PRD.md](spec/PRD.md) §2.1.

## The three rules that carry it

1. **A hypothesis with no failure condition cannot be constructed.**
2. **A prediction registered after its window closed is refused.** Hindsight cannot enter
   as foresight.
3. **A recommendation with no registered prediction cannot be packaged.** Advice nobody
   could be wrong about is not decision support.

Each is a constructor that raises, not a paragraph in a policy.

## Run it

```bash
python -m pytest tests/services/cdi -q
python -m mypy --strict services/cdi
python tools/mutation_probe.py services/cdi/policy.py --tests tests/services/cdi --only-logic
```

## Modules

| File | Holds |
|---|---|
| [`model.py`](model.py) | `Observation`, `LatentEstimate`, `PosteriorWeight`, `Hypothesis`, the protected-attribute refusal |
| [`registry.py`](registry.py) | `Prediction`, `Outcome`, `PredictionRegistry`, `classify()`, `select_question()` |
| [`policy.py`](policy.py) | the action gate: ABSTAIN / ASK / RECOMMEND, contradiction reporting |
| [`packet.py`](packet.py) | `Recommendation`, `DecisionPacket`, JSON serialisation |
| [`verticals.py`](verticals.py) | seven domain packs over one core: negotiation, discovery, retention, coordination, committee, hiring, operations |

## Specification

| Document | Covers |
|---|---|
| [spec/PRD.md](spec/PRD.md) | problem, claim, 20 functional requirements with their tests, open dependencies |
| [spec/DOMAIN_MODEL.md](spec/DOMAIN_MODEL.md) | 21 objects, hypothesis lifecycle, model invariants |
| [spec/POLICY_MODEL.md](spec/POLICY_MODEL.md) | the six gate rules, question ranking, what the gate cannot do |
| [spec/ARCHITECTURE.md](spec/ARCHITECTURE.md) | layering, LLM boundary, inference boundary, topology, monitoring |
| [spec/openapi.yaml](spec/openapi.yaml) | HTTP contract (SPEC-ONLY) |
| [spec/schema.sql](spec/schema.sql) | append-only Postgres schema (SPEC-ONLY) |
| [spec/EVENTS.md](spec/EVENTS.md) | event taxonomy |
| [spec/GTM.md](spec/GTM.md) | three tiers, twelve stages, playbooks, packaging — a chosen T1 fee, cost basis UNKNOWN |
| [spec/PILOT_PROTOCOL.md](spec/PILOT_PROTOCOL.md) | pilot design, invalidity conditions, product-failure conditions |
| [spec/EVALUATION_PROTOCOL.md](spec/EVALUATION_PROTOCOL.md) | metric contract, adversarial checks, what would falsify the product |
| [spec/ACCEPTANCE_TESTS.md](spec/ACCEPTANCE_TESTS.md) | 40 A-tests (passing) and 12 B-tests (not run) |
| [spec/SECURITY.md](spec/SECURITY.md) | data classes, threat model, retention, unresolved regulatory questions |
| [spec/RUNBOOK.md](spec/RUNBOOK.md) | how to run a case, daily checks, incident procedure |
| [spec/RELEASE_GATES.md](spec/RELEASE_GATES.md) | ten gates and which of them currently mean anything |
| [spec/VERTICALS.md](spec/VERTICALS.md) | the seven verticals, their readiness, and why hiring is blocked |

## Status of the commercial claim

Zero pilots have run. Every outcome metric is UNKNOWN. The engineering evidence licenses
statements about the code and nothing about its effect on decisions — see
[spec/EVALUATION_PROTOCOL.md](spec/EVALUATION_PROTOCOL.md) §7.
