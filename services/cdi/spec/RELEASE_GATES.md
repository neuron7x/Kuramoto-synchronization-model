# Release gates

Ten gates. A release is blocked when any one fails. Gates 1–5 run today; 6–10 require the
service and are marked so rather than being quietly assumed.

| # | Gate | Check | State |
|---|---|---|---|
| G1 | **Tests green** | `python -m pytest tests/services/cdi -q` | **ACTIVE** — 85 passed |
| G2 | **Types strict** | `python -m mypy --strict services/cdi` | **ACTIVE** — clean |
| G3 | **Lint clean** | `python -m ruff check services/cdi tests/services/cdi` | **ACTIVE** — clean |
| G4 | **Mutation ratchet** | `python tools/mutation_probe.py services/cdi/policy.py --tests tests/services/cdi --only-logic` — kill rate may not fall | **ACTIVE** — 23/23 across four modules |
| G5 | **No LLM in L1** | `tests/services/cdi/test_cdi_core_isolation.py` — AST import scan + runtime `sys.modules` check | **ACTIVE** — executable, 13 assertions |
| G6 | **HTTP↔library agreement** | every refusal code the library raises has a mapped status and code in the API | **BLOCKED** — no service (D3) |
| G7 | **Schema constraints proven** | append-only triggers and the leakage trigger tested against a live Postgres | **BLOCKED** — no database (D2) |
| G8 | **Boundary regression** | every past boundary crossing has a test | **ACTIVE (vacuous)** — zero incidents so far, so the gate has never been exercised |
| G9 | **Docs state their status** | no SPEC-ONLY capability described in the present tense | **MANUAL** — reviewed by hand this release |
| G10 | **No unprovenanced number** | every figure in `spec/` carries an instrument or reads UNKNOWN | **MANUAL** — reviewed by hand this release |

## Honest reading of this table

- **G9 and G10 are not automated.** They are the two gates most likely to decay, because
  they depend on a person noticing. Both are the kind of check this repository already
  automates for the public site (`scripts/audit_public_numeric_claims.py`) and does not
  yet automate here.
- **G5 was manual and is now executable.** The isolation test also guards itself: it fails
  if the module list is empty and fails if the stdlib allowlist names anything nobody
  imports, because both would let it pass while checking nothing.
- **G8 currently passes because nothing has ever gone wrong.** A gate whose passing carries
  no information is worth exactly what it costs to run.
- **G4's kill rate is a ratchet, not a target.** 23 logic mutants is a small population;
  it says the tests distinguish the branches that exist, not that the branches are right.
