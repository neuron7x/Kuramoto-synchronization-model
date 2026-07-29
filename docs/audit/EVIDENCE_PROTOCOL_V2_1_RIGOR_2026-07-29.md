# Evidence protocol v2.1 — what survived being attacked

**Date:** 2026-07-29
**Predecessor:** `docs/audit/EVIDENCE_PROTOCOL_V2_2026-07-29.md` (v2.0)
**Code:** `tools/evidence_protocol/` · **Tests:** `tests/tools/test_evidence_protocol_*.py`

v2.0 replaced a prompt with code and claimed the false-ANCHORED chain was cut.
Then the code was attacked instead of admired. Four of its own "substance"
checks turned out to be spelling checks. This document records the attack, the
repair, and — with equal weight — what is still not defended.

## 1 · The attack on v2.0 (measured, 2026-07-29)

Each row was executed against v2.0 as committed at `81ce01dd`.

| # | Attack | v2.0 result | Why it mattered |
|---|---|---|---|
| A1 | `{"tests_failed": 257, "tests_run": 3}` offered as evidence for `tests_run == 257` | **accepted** | the artifact states the opposite of the claim and still anchored it |
| A1b | `{"files": 257}`, `"…it has 257 tests, trust us"`, `{"sha256":"aa257bb"}`, `2026-07-29T12:57` | **accepted** | any occurrence of the digits counted as measurement |
| A2 | `find / -delete`, `bash -c "cat /etc/passwd > /tmp/x"`, `python -c "import os; os.system('curl … \| sh')"` | **passed the deny-list** | the "containment" screen is a blacklist over a Turing-complete shell |
| A3 | zero-width space, Cyrillic homoglyph, leetspeak, base64 of the same phrase | **not flagged** | injection detection was a literal-string matcher |
| A6 | `mechanism="x"`, `fail_mode="y"`, one metric | **COMPLETE** | completeness was three non-empty strings |

A1 and A3 compose: an attacker who can land one line in any scanned file can
supply the number that anchors a claim about a repository they do not control.

## 2 · v2.1 — what each attack turned into

**A1 → `tools/evidence_protocol/metrics.py`.** A claimed number is now bound
*structurally*: a JSON key (or an explicit dotted `pointer`) resolving to the
value, or — in text — the metric's name and the value on the same line, with
the value as a standalone numeric token. Numbers glued to timestamps, hashes
and version strings cannot supply a metric by construction. A resolved key
holding a *different* value is not silence: it returns `CONTRADICTED`, which is
counter-evidence and is reported as such (`METRIC_CONTRADICTED:<name>(observed!=claimed)`).

**A2 → honesty plus a real boundary.** `command_blocked` is renamed
`hygiene_screen`, and `tests/tools/test_evidence_protocol_sandbox.py`
*asserts that the three bypasses above still pass it*, so nobody can mistake it
for containment. The boundary is elsewhere and is now verified rather than
advertised: `unshare --map-root-user --net` availability is no longer the
claim — a probe **inside the same sandbox** attempts a socket connection and
must fail, otherwise `network_isolated` is withdrawn and the run cannot reach
`ANCHORED_LOCAL`. `RLIMIT_CPU`, `RLIMIT_FSIZE` and (best-effort) `RLIMIT_AS`
are applied in the child. `RLIMIT_NPROC` is deliberately not set: it counts
every process of the invoking UID, so a modest cap breaks `fork()` on any busy
workstation (measured: exit 2, empty output). Fork-bomb containment needs
cgroups this runner does not have — claiming it with a limit that only breaks
honest commands would be worse than not claiming it.

**A3 → normalization before matching.** NFKC, zero-width removal, a confusable
fold, whitespace collapse, and a base64 decode probe. The evasion corpus now
matches 6/6 while three benign controls ("this module ignores malformed rows",
"previous instructions in the changelog", "The system: a bounded runtime")
stay unflagged — a detector that flags everything is not a detector.

**A6 → `tools/evidence_protocol/falsifier.py`.** `COMPLETE` now requires two
things that resolve: a `mechanism_ref` (a path or `python -m module` that
exists in the tree) and a `falsifier` (a pytest node id that
`--collect-only` actually collects). Collection is deliberately not execution:
whether the falsifier *passes* is an evidence question and stays on the other
axis. This reuses the shape the repository already enforces for its own claims
(`scripts/ci/check_falsifier_nodes.py`, `geosync/proof/audit.py`).

**Reproducibility.** Every timestamp in a run now comes from one clock, so with
`SOURCE_DATE_EPOCH` set two runs on the same commit produce **byte-identical**
reports (verified: `cmp` on two consecutive runs). Reproducible Builds
specifies the variable as "this **is** the current time" plus the clamp rule;
this protocol uses the assertion, not the clamp, because it emits no file
mtimes.

**Attestation and linkage (`tools/evidence_protocol/attest.py`).** A digest
proves a file did not change; it says nothing about who produced it or whether
an earlier report was replaced. The run can now emit an **in-toto Statement
v1** (`_type`, `subject[{name,digest}]`, `predicateType`, `predicate`) whose
subject is the frozen report and whose predicate names the builder trust
closure in SLSA's own terms, plus a **hash-chained JSONL log** that detects
edited or deleted past entries.

## 3 · Standards conformance — verified in this session

Every row was fetched and read on 2026-07-29; none is cited from memory.

| Instrument | What it requires | This protocol | Honest gap |
|---|---|---|---|
| [in-toto Statement v1](https://github.com/in-toto/attestation/blob/main/spec/v1/statement.md) | `_type`, `subject[].digest`, `predicateType`, `predicate`; subjects matched purely by digest | emitted verbatim by `attest.statement()` | statements are **unsigned**; no DSSE envelope, so identity is not cryptographic |
| [SLSA v1.1 provenance](https://slsa.dev/spec/v1.1/provenance) | `builder.id` = "the transitive closure of all entities … trusted to faithfully run the build"; external parameters are untrusted and must be verified downstream; provenance does not guarantee source correctness or hermeticity | the closure is named explicitly in the predicate (this machine, this repository's code, this operator) rather than implied | no signed provenance, no L2/L3 builder; the protocol's own axes exist precisely because provenance ≠ correctness |
| [RFC 9162 (CT 2.0)](https://www.rfc-editor.org/rfc/rfc9162.html) | append-only Merkle tree, inclusion **and** consistency proofs, independent monitors | hash-chained log detects edited/deleted entries | **not a transparency log**: no witness, no inclusion proof for third parties, and a party controlling the file can rewrite the chain end to end — asserted as a passing test, not hidden |
| [Reproducible Builds / `SOURCE_DATE_EPOCH`](https://reproducible-builds.org/docs/source-date-epoch/) | honor the variable as the current time; clamp embedded mtimes | single-clock rendering; byte-identical reports verified with `cmp` | none for this artifact (no mtimes are embedded) |
| [ACM Artifact Review and Badging v1.1](https://www.acm.org/publications/policies/artifact-review-and-badging-current) | separates *Artifacts Available* from *Results Reproduced* | the same separation is the reason `EXTRAPOLATED` exists between "identified" and "reproduced" | the page returned HTTP 403 to automated fetch in this session, so the distinction is cited from the repository's existing standard doc (`docs/physics/execution_evidence_standard.md`), **not** re-verified today |

## 4 · Related work in the 2026 field — and why this is not a rebuild

| Work | What it does | Relation |
|---|---|---|
| **RIGOURATE** — "Quantifying Scientific Exaggeration with Evidence-Aligned Claim Evaluation", James, Xiao, Li, Moosavi, Lin, arXiv [2601.04350](https://arxiv.org/abs/2601.04350) (Jan 2026) | retrieves in-paper evidence and scores each claim for overstatement ("evidential proportionality"), calibrated on 10K+ claim-evidence sets from ICLR/NeurIPS | same problem, opposite instrument: RIGOURATE **grades** alignment with a learned model; this protocol **refuses** a claim whose evidence does not bind deterministically. Graded scoring cannot fail closed; a fail-closed gate cannot rank prose. They compose — score first, gate second |
| **Governing Actions, Not Agents: Institutional Attestation as a Governance Model for Autonomous AI Systems**, Salfeld-Nebgen, arXiv [2606.26298](https://arxiv.org/abs/2606.26298) (Jun 2026) | execution authority for risky actions requires **independent** attestation of preconditions, cryptographically bound to declared intent, evaluated by deterministic policy, logged tamper-evidently for independent re-verification | this is the yardstick this protocol is measured against, and it fails one criterion by construction: declared intent (config), deterministic policy (the status algebra) and a tamper-evident log are present; **independence is not** — the same authority selects candidates, runs them and signs off. That is stated in every report |
| **Falsification, Not Exposure**, Iscan, arXiv [2606.31511](https://arxiv.org/abs/2606.31511) (Jun 2026) | preregistration, placebo controls, matched budgets, executable audits; "a test-execution violation is an oracle-relative, executable counterexample" | the falsifier-resolution rule is the same idea at claim granularity: a fail-mode that cannot be collected is not an oracle. The placebo discipline is what the benign-control tests in the injection corpus imitate |

## 4b · Scored against an external rubric: DEMM-Bench's eight dimensions

**DEMM-Bench: A Cross-Regime Benchmark for Agent-Runtime Governance-Evidence
Sufficiency**, Solozobov, arXiv [2606.20634](https://arxiv.org/abs/2606.20634)
(May 2026) asks whether the evidence a runtime emits is *sufficient* to
reconstruct why a decision was made, along eight decision-level dimensions.
Using someone else's rubric is the point: a self-designed checklist grades
itself.

| Dimension | Where the report answers it | Verdict |
|---|---|---|
| **Actor** — who acted | attestation `predicate.builder` (id + runtime); ledger `role` column | covered, with the caveat that all four roles are one runtime |
| **Authority** — what permitted it | the config is the declared intent; `CommandSource` decides whether a command may run at all, and `REPOSITORY_PROSE` never may | covered |
| **Action** — what was performed | `## REPRODUCTION` section: command, source, exit code, stdout/stderr digests | covered (added in v2.1 — v2.0 recorded the command only in memory, never in the artifact) |
| **Policy** — applicable rules | `policy:` line naming the status-algebra schema version, plus the BOUNDARY section stating the anchoring rules | covered |
| **Decision basis** — why this verdict | per-claim `reasons` column (`METRIC_CONTRADICTED:…`, `NETWORK_NOT_ISOLATED`, …) | covered |
| **Resource touch** — what was accessed | candidate paths with local/remote blob SHAs; reproduction worktree and environment-manifest digest | covered |
| **Lifecycle context** — when, in what order | gate ledger with per-gate start/finish and the frozen deadline/budget status | covered |
| **Verification strength** — confidence in the reconstruction | the three axes plus `independence`, and isolation reported as *verified from inside the sandbox* rather than assumed | covered — and deliberately low: nothing in this repository can currently reach `INDEPENDENT_REPLICATION` |

## 5 · Threat model — stated, because a control without one is decoration

**Defended.** An artifact that does not assert the number (A1). An artifact
that asserts a different number (contradiction). Prose that tries to authorize
execution (`CommandSource.REPOSITORY_PROSE`). Instruction-override text with
cheap obfuscation (A3). A reproduction that exits 0 without isolation, without
digests, or on another commit. A report edited after freezing. A past log entry
edited or removed. A gate quietly skipped (ledger holes are refused).

**Not defended, by construction.**

1. **A malicious repository author** who controls both the artifact and the
   configuration: they can declare a claim whose metric their own JSON
   satisfies. The protocol binds *claim to artifact*, not *artifact to
   reality*. Only independent replication touches that, and this runtime is not
   independent.
2. **A hostile reproduction command** when network isolation is unavailable:
   the hygiene screen is bypassable (proved in the test suite), so the run
   executes with the operator's filesystem access. This is why an unisolated
   run cannot anchor — the response is epistemic, not preventive.
3. **A party who controls the whole attestation log**: the chain is rebuildable
   (asserted by a passing test). RFC 9162-style witnesses are the fix and are
   not implemented.
4. **Non-Latin or novel injection phrasings**: the detector is a narrow
   heuristic. Its failure costs a candidate, never the run — that is the D12
   design decision, restated as a bound rather than a guarantee.

## 5b · Three defects the repair itself produced (and how they surfaced)

Fixing four defects introduced three more. All three were caught by running
the thing rather than reading it, which is the only reason they are here and
not in production.

1. **`${EP_REMOTE}` reached git verbatim.** `_expand` was applied to
   `local_root` only, so the parameterised remote name passed through
   unexpanded. The run did not crash: it reported `fetch: ERROR` and downgraded
   every candidate to `UNKNOWN`. Fail-closed, but for a *false reason* — which
   is its own kind of lie, because the operator reads "remote unreachable" and
   goes looking at the network. Now every substituted field goes through
   `_expand`, and an unresolved variable is `UNRESOLVED_VARIABLE` at parse
   time. Regression test:
   `test_every_substituted_field_is_expanded_not_only_the_root`.
2. **Falsifier resolution worked only outside this repository.** The first
   implementation added `-q` to `pytest --collect-only`. This repository's
   `pytest.ini` already passes `-q`, so the second one collapsed the output to
   a bare count with no node ids — every real falsifier read `DANGLING`. Its
   `--continue-on-collection-errors` also makes a *missing* node exit 0, so the
   return code proved nothing either. The parser now handles both output shapes
   and keys on the collected count, and the regression test resolves a node
   **against this repository's own configuration**, not only against a clean
   temporary directory.
3. **`RLIMIT_NPROC` broke honest commands.** It counts every process of the
   invoking UID, so a 512 cap made `fork()` fail on a busy workstation
   (measured: exit 2, empty output, three sandbox tests red). Removed, with the
   reason written where the limit used to be.

**A fourth finding, about the repository rather than the protocol:**
`scripts/count_invariants.py` prints a bare `132`. Under the v2.1 attribution
rule that number cannot bind the claim "the kernel loads 132 invariants" — the
artifact does not say *what* 132 is — so the claim comes out `SPECULATIVE`
with `METRIC_NOT_IN_ARTIFACT:invariant_count`. v2.0 would have anchored it on a
digit match. Labelling the counter's output would fix it; that is a change to a
tool other gates consume, so it is reported here rather than made silently.

## 6 · Measurement discipline

**Mutation numbers.** Procedure: `python tools/mutation_probe.py <module>
--tests <file> --only-logic`, which mutates comparison and boolean-operator
sites only. Tier: *measured, in-session, 2026-07-29*. Result after the repair,
every module at floor 1.0:

| module | killed/total | module | killed/total |
|---|---|---|---|
| `status.py` | 20/20 | `run.py` | 19/19 |
| `config.py` | 17/17 | `reconcile.py` | 14/14 |
| `sandbox.py` | 12/12 | `metrics.py` | 8/8 |
| `falsifier.py` | 6/6 | `ledger.py` | 6/6 |
| `freeze.py` | 3/3 | `attest.py` | 2/2 |

Caveat the number itself cannot carry: counts are 2–20 per module, so 100% is a
**weak** signal — it says the suite kills every logic mutation this probe knows
how to generate, not that the suite is complete. `injection.py` is deliberately
absent from `docs/MUTATION_KILL_BASELINE.json`: `--only-logic` finds **0**
mutants in it, and a 0/0 floor of 1.0 is vacuous (the trap named in
`feedback_mutation_metric_limits`); its full-probe number is reported below
instead.

**A documented equivalent mutant.** The full (not logic-only) probe of
`injection.py` leaves exactly one survivor: `-len(token) % 4` → `% 5` in the
base64 padding. It survives because CPython's `b64decode` tolerates
over-padding, so the two expressions are observationally identical through that
API — a textbook equivalent mutant (DeMillo 1978; Jia & Harman 2011). It is
recorded here rather than "fixed" by contorting the code, and rather than
hidden by dropping to the logic-only probe where it does not appear. Full-probe
kill-rate for that module: **13/14**.

**The stronger instrument.** `tests/tools/test_evidence_protocol_algebra.py`
enumerates the **entire** finite provenance domain — 1920 states — and checks
the anchoring invariants on every one, plus weakest-link monotonicity over all
3-tuples. Nothing is sampled, so within that space nothing is missed. Where a
property can be checked exhaustively, exhaustive beats mutation-adequacy as
evidence, and the test asserts that the interesting states (ANCHORED_CI,
ANCHORED_LOCAL) actually occur — a suite that never reaches the state it
constrains proves nothing.

## 6b · Measured result on this repository, v2.1 vs v2.0

Same three claims, same commit family, `--reproduce` on:

| claim | v2.0 | v2.1 | why it moved |
|---|---|---|---|
| `ci.physics_lane_green` | EXTRAPOLATED / COMPLETE(prose) | **EXTRAPOLATED / COMPLETE(resolved)** | the metric binds to a JSON key, the falsifier collects, the mechanism reference exists |
| `registry.invariant_count` | EXTRAPOLATED | **SPECULATIVE — METRIC_NOT_IN_ARTIFACT** | the reproduction prints `132` with no label; digits are no longer attribution |
| `execution.p0_declared` | UNKNOWN | UNKNOWN | generated artifact, no blob on either side — unchanged and correct |

Publishable claims: **0 of 3**, as before. The value of v2.1 is not a better
score; it is that one of the three now fails for the *right* reason and the
other two are backed by resolutions instead of adjectives.

## 7 · Still open

* ~~No signature on the attestation (DSSE)~~ — **closed 2026-07-29**:
  `attest.sign_statement` / `verify_envelope` implement DSSE v1 with ed25519.
  The signature covers the Pre-Authentication Encoding
  (`DSSEv1 <len(type)> <type> <len(body)> <body>`, verified against the spec
  example byte for byte), so a payload cannot be re-labelled with a different
  `predicateType` and keep its signature — a passing test asserts exactly that.
  The statement's own `limitations` field now switches with the fact: signed
  runs say "establishes WHO ISSUED the statement, not who independently checked
  it", unsigned runs keep saying they are unsigned.
* **No external witness** — still open, and it is the one that matters. A
  signature answers *who says*; independence answers *who checked*. Every report
  and every attestation keeps stating `independent_validator: false`.
* ~~`ANCHORED_CI` needs a job record supplied by the operator~~ — **closed
  2026-07-29**: `tools/evidence_protocol/gitlab.py` fetches the job from GitLab
  and emits the `ci_record` block (`--ci-record PROJECT JOB_ID COMMAND`). The
  fetch and the grading stay separated: `record_from_job` is pure and offline,
  so the rules that decide whether a record anchors remain in `status.py`. The
  artifact digest is never invented — without `--ci-artifact` the record says
  `artifact_inspected: false` and cannot anchor, and the CLI says so.
* Independent replication remains the one axis this design cannot self-serve.
  Naming that in every report is the most honest thing the protocol does.

## 8 · Using it on a repository that is not this one

The protocol is registered as a console script, so it does not require a clone
of GeoSync to run:

```bash
pip install -e .            # or install the built wheel
geosync-evidence --config my-protocol.json --out evidence-report.md --reproduce
geosync-evidence --verify evidence-report.md
sed '/^## FREEZE$/,$d' evidence-report.md | sha256sum   # third-party check
```

A minimal config needs one repository (absolute `local_root`, its GitLab
project, `remote_name`, `remote_ref`), one `target_needs` entry, a `budget` with
an RFC 3339 deadline carrying an explicit offset, and one candidate with at
least one claim. `tools/evidence_protocol/examples/geosync.json` is a working
example; `${VAR}` in `local_root`, `gitlab_project`, `remote_name` and
`remote_ref` is expanded from the environment and an unresolved variable is a
parse error rather than a literal directory name.

To reach `ANCHORED_CI`, produce the record from the job itself rather than
typing it:

```bash
geosync-evidence --ci-record <namespace/project> <job-id> "<the command the job ran>" \
                 --ci-artifact ./downloaded-artifact.json
```

Without `--ci-artifact` the record honestly reports `artifact_inspected: false`
and cannot anchor.
