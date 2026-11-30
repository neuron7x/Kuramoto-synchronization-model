# Seven verticals over one core

Implemented as data in [`verticals.py`](../verticals.py); verified by
[`test_cdi_verticals.py`](../../../tests/services/cdi/test_cdi_verticals.py).

The decision this document exists to make explicit: **this is one platform with seven
bindings, not seven products.** Every vertical reuses the same eight components; what
changes is the domain vocabulary, the permitted actions, the decision metric, and what
the domain is forbidden to infer.

```
                    ┌──────────────────────────────────────────┐
  domain events ───►│  observation ledger                      │
                    │  hypothesis registry                     │
                    │  prediction registry                     │
                    │  discriminative selector                 │
                    │  action gate (ABSTAIN / ASK / RECOMMEND) │
                    │  outcome capture                         │
                    │  calibration                             │
                    │  decision packet + audit surface         │
                    └───────────────────┬──────────────────────┘
                                        │
   negotiation · discovery · retention · coordination · committee · hiring · operations
```

Seven separate products would rebuild those eight components seven times, and each copy
would drift its own way on the one thing that must not drift: what the system refuses.

---

## 1. Readiness

A pack cannot be constructed without a falsifier, a baseline it must beat, and — where it
is not ready — the dependency that is open. The constructor refuses:

| Refusal | Prevents |
|---|---|
| `UNFALSIFIABLE_VERTICAL` | a domain nobody can refute |
| `NO_BASELINE` | a result unattributable to the architecture |
| `ALL_ACTIONS_IRREVERSIBLE` | a "decision system" whose gate could never recommend anything |
| `CAVEAT_WITHOUT_CAUSE` | a caveat nobody can close |
| `PASS_WITH_OPEN_DEPENDENCIES` | claiming readiness while listing what is missing |
| `PROTECTED_ATTRIBUTE_REFUSED` | a domain smuggling in a protected latent variable |

| Vertical | Decision it changes | Readiness | Open |
|---|---|---|---|
| **operations** | which single experiment to run next | **PASS** | — |
| **committee** | which artifact to put in front of which stakeholder | PASS_WITH_CAVEATS | 3 |
| **coordination** | to whom and in what form to hand off a task | PASS_WITH_CAVEATS | 3 |
| **discovery** | whether to spend the next expensive step | PASS_WITH_CAVEATS | 3 |
| **negotiation** | which single question or micro-move to make now | PASS_WITH_CAVEATS | 3 |
| **retention** | which smallest reversible intervention to run | PASS_WITH_CAVEATS | 3 |
| **hiring** | which evidence gap to close next | **BLOCKED** | 4 |

## 2. Why operations leads

Not because it is the most exciting. Because it has the fewest open dependencies, its
outcomes land inside a single cycle, and its baseline — the PM's own next experiment — is
cheap to log and hard to argue with. `launch_order()` sorts by open dependencies for
exactly this reason: ordering a roadmap by ambition puts the vertical that cannot be
evaluated first.

## 3. Why hiring is blocked

It is the only vertical where the protected-attribute refusal is **necessary and not
sufficient**. The regex matches variable *names*; a latent variable called `pattern_7`
carrying an inference about someone's religion passes it. Everywhere else that residual
risk is carried by review. In an employment decision it is carried by the candidate.

Blocking conditions, all four of which must close before it is offered:

1. no legal review of protected-attribute handling for employment decisions;
2. name-matching refusal is insufficient where the decision is about a livelihood;
3. no retention or deletion policy for candidate inferences;
4. no technical control stops the packet being read as a ranking.

`sellable()` excludes it, and `build_packet()` refuses it: every packet must name
its decision domain, an unknown domain raises `NO_SUCH_VERTICAL`, and a BLOCKED one
raises `BLOCKED_DOMAIN` listing what would have to close first. Hiring is not
discouraged — it is unreachable.

The residual risk is named rather than claimed closed: a customer who names a
permitted domain and applies the output to a hiring decision is invisible to code.
That is a contract problem, and the prohibited-use clause is still unwritten.

## 4. Per-vertical falsifiers

Every one is prospective, and every one names the simpler thing it must beat.

| Vertical | Falsifier | Baseline |
|---|---|---|
| negotiation | the selected question eliminates a hypothesis no more often than the rep's own next question, over 20 logged turns | the rep's unaided next question |
| discovery | packets do not separate qualified from pseudo-qualified opportunities better than existing notes, on a time-split of 40 | LLM summary + rep's stage judgement |
| retention | the packet's risk explanation is right no more often than the CS playbook, against renewal outcomes | the CS health-score playbook |
| coordination | predicted handoff risk is no better than the manager's own call, over 30 handoffs | the manager's unaided judgement |
| committee | the packet identifies the blocking function no earlier than the account plan, on a replay of 20 closed deals | the existing account plan |
| hiring | panels collapse to one narrative as often as panels without the packet | the existing structured scorecard |
| operations | selected experiments eliminate theories no more often than the PM's own choice, over 15 registered experiments | the PM's chosen next experiment |

## 5. What is not built

Every vertical above is a **binding**, not a running system. There is no ingestion for any
channel, no CRM connector, no ticketing connector, no issue-tracker connector, and no
service to receive them — see [ARCHITECTURE.md](ARCHITECTURE.md) §7 and [PRD.md](PRD.md)
§8. A pack tells you what would have to be true for that vertical to work and how you
would find out that it does not. It does not tell you the vertical works.
