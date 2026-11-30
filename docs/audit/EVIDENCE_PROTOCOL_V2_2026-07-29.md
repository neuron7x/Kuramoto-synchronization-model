# Evidence protocol v2 — from a prompt that could not hold to code that can fail

**Date:** 2026-07-29
**Code:** `tools/evidence_protocol/`
**Tests:** `tests/tools/test_evidence_protocol_*.py`
**Status of v1:** rejected as a production evidence protocol. Four blocking
contradictions, eleven operational holes. This document records what each one
was, what replaced it, and which executable predicate now falsifies a
regression.

The v1 protocol was a prompt. Its failure mode was not sloppiness — it was that
a prompt cannot fail closed. Every rule below is now a function with an input it
can refuse.

## 1 · Blocking contradictions

### BLOCKER-1 — the freeze block hashed the file it was inside

v1 required `sha256: <hash of this file>`. Writing the hash changes the bytes
the hash covers; the equation has no fixed point. The published value could
never match the published file.

**Replacement.** `payload_sha256` covers every byte *before* the line
`## FREEZE`. That prefix is immutable once the block is appended, and it is
checkable by two programs this repository did not write:

```bash
sed '/^## FREEZE$/,$d' evidence-report.md | sha256sum
```

`tools/evidence_protocol/freeze.py` refuses a payload that already contains a
`## FREEZE` line, because `sed` would then cut early and the published digest
would be unreproducible. Canonicalization (UTF-8, NFC, LF) is declared inside
the block and applied before writing, so the bytes on disk are the bytes hashed.

**Falsifier.** `test_external_tools_reproduce_the_declared_digest` shells out to
`sed` and `sha256sum` and compares against the declared value. If the digest
ever becomes self-referential again, that test cannot pass.

### BLOCKER-2 — provenance and completeness graded on one axis

v1's ladder mixed *is this artifact really what it says it is* with *is it
enough for the sentence I want to publish*. A test report that really ran and
was really hashed could be demoted to `SPECULATIVE` for lacking the word
"mechanism".

**Replacement.** Four independent axes in `status.py`:

| axis | values |
|---|---|
| `evidence_status` | ANCHORED_CI · ANCHORED_LOCAL · EXTRAPOLATED · SPECULATIVE · CONFLICT · UNKNOWN |
| `claim_boundary` | COMPLETE · INCOMPLETE |
| `reproduction_status` | CI_RECORDED · LOCALLY_REPRODUCED · NOT_REPRODUCED · BLOCKED |
| `independence` | SELF_ATTESTED · EXECUTION_ISOLATED_SAME_AUTHORITY · INDEPENDENT_REPLICATION |

The separation is structural, not conventional: `assign_evidence_status` takes
`ProvenanceFacts` and cannot reach claim text; `assign_claim_boundary` takes a
`Claim` and cannot reach a commit SHA. `(ANCHORED_LOCAL, INCOMPLETE)` is now a
representable, and common, state.

**Falsifier.** `test_claim_content_cannot_move_the_evidence_axis` sweeps the
cartesian product of mechanism × fail-mode × metrics against one fixed
provenance and asserts a single evidence status comes back.

### BLOCKER-3 — repository divergence read as artifact conflict

v1 compared local HEAD with GitLab HEAD. HEADs differ for reasons that say
nothing about the candidate: an unrelated commit, another branch, a detached
head, a fast-forwardable checkout.

**Replacement.** `reconcile.py` resolves both HEADs, records ancestry
(EQUAL / LOCAL_AHEAD / LOCAL_BEHIND / DIVERGENT), and then compares the
**candidate blob** on both sides plus the working-tree digest. `CONFLICT` is
assigned only when the candidate's content differs or provenance cannot be
resolved at all.

**Falsifier.** `test_divergent_heads_with_identical_candidate_are_not_a_conflict`
builds a real local tree and bare remote, commits an unrelated file locally, and
asserts `RESOLVED`.

### BLOCKER-4 — CI called independent

A GitLab job is a different execution context, not a different authority. The
pipeline, the tests and the thresholds share an author with the code.

**Replacement.** CI evidence tops out at
`EXECUTION_ISOLATED_SAME_AUTHORITY`. `INDEPENDENT_REPLICATION` requires a job
record naming a validator outside the repository's authority.

**Falsifier.** `test_ci_is_isolation_never_independence`.

## 2 · Operational holes

| ID | Hole | Closure |
|---|---|---|
| D5 | one runtime played all four roles | ledger rows carry `role`, and the report states plainly that role separation is declarative |
| D6 | a lockfile treated as permission to execute | deny-list + prose-is-not-authority + detached worktree (`sandbox.py`) |
| D7 | timezone-less budget, no per-command bound | RFC 3339 deadline with a mandatory offset; `Budget.command_timeout` clamps every child to the remaining budget |
| D8 | no gate ledger | `ledger.py`: ordered, single-write, `assert_complete()` refuses holes, `NOT_REACHED` rows are rendered |
| D9 | dirty working tree | `git status --porcelain -- <path>`; a dirty candidate never reconciles as RESOLVED |
| D10 | LFS pointers, symlinks, submodules | `classify_path` names them; only REGULAR files are digested |
| D11 | one status per candidate | one `ClaimAssessment` per claim; aggregate is weakest-link |
| D12 | injection halted the whole pipeline | `injection.py`: prose rejects the candidate, execution-path or containment breach halts |
| D13 | unhashed stdout/stderr | `LocalRun` carries digests of both plus an environment manifest digest |
| D14 | `namespace/project` without a ref | `remote_ref` is a required field |
| D15 | untyped coverage numbers | a metric whose name mentions coverage must declare `branch`/`line`/`statement`/`combined` |

## 3 · The false-ANCHORED chain

The v1 audit named the real danger — not a missed artifact but a fabricated
anchor:

```
README claim -> nearby report file -> local command exits 0 -> HEAD recorded -> ANCHORED
```

Three cuts are now in the code:

1. **The artifact must contain the number.** `locate_metrics` searches the
   candidate's bytes (and, when a reproduction ran, its hashed stdout) for each
   claimed value. A miss forces `SPECULATIVE` with
   `METRIC_NOT_IN_ARTIFACT:<name>` regardless of how green the run was.
2. **Exit 0 is not enough.** `LocalRun.is_usable` additionally requires an
   isolated worktree, network isolation, no timeout, no block, and non-empty
   digests for stdout, stderr and the environment.
3. **The commit must match.** A run or a job on another commit yields
   `EXTRAPOLATED` with `*_COMMIT_MISMATCH`, never an anchor.

## 4 · Running it

```bash
GEOSYNC_ROOT=$PWD python -m tools.evidence_protocol.run \
    --config tools/evidence_protocol/examples/geosync.json \
    --out /tmp/evidence-report.md --reproduce
python -m tools.evidence_protocol.run --verify /tmp/evidence-report.md
```

Exit codes: `0` written/verified, `1` halted fail-closed, `2` digest mismatch,
`4` invocation error.

## 5 · Measured result on this repository (2026-07-29)

Run against `neuron7x-group/GeoSync` at `8af5d1ad`, local and remote HEADs
EQUAL, three real candidates, `--reproduce` enabled:

| claim | evidence_status | boundary | why |
|---|---|---|---|
| `registry.invariant_count` (132 invariants) | EXTRAPOLATED | COMPLETE | reproduction ran and printed 132, but the host denied `unshare --net`, so the run is not isolation-anchored |
| `ci.physics_lane_green` | EXTRAPOLATED | COMPLETE | artifact identified, not reproduced |
| `execution.p0_declared` (39/98) | UNKNOWN | COMPLETE | the artifact is generated and untracked — no blob on either side, so provenance is unresolvable |

**Publishable claims: 0 of 3.** That is the honest state of this evidence set,
and it is the point of the exercise: v1 would have anchored the first two.

Note the third row. `artifacts/physics_validation/invariant_execution_evidence.json`
is a generated file, so nothing binds it to a commit on either side. Anchoring
it requires either committing it or attaching a CI job record — which is exactly
the choice the protocol is supposed to force into the open.

## 6 · Residual caveats, not closed

* **One runtime still selects candidates and reproduces them.** That is
  execution isolation, not independent replication, and the ledger says so on
  every run.
* **Network isolation depends on the host.** Where `unshare --map-root-user
  --net` is denied (this workstation, and any Docker daemon with a restrictive
  seccomp profile), no local reproduction can reach `ANCHORED_LOCAL`. The run is
  still executed and recorded; it simply does not anchor.
* **`ANCHORED_CI` needs a real job record.** The ingestion is a pure function
  over a job mapping (`pipeline_id`, `job_id`, `commit_sha`, `command`,
  `exit_code`, `artifact_sha256`, `artifact_inspected`); fetching it live is the
  operator's step, and an uninspected artifact does not anchor.

Related: `docs/physics/execution_evidence_standard.md` (declared → present →
executed → green), `tools/invariant_execution_evidence.py` (the same attestation
shape applied to the invariant registry).
