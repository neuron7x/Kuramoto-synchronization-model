# Execution-Evidence Standard

Status: NORMATIVE for `tools/invariant_execution_evidence.py` and the
`S_traceability` axis of `tools/physics_score.py`.

## The defect this closes

Until 2026-07-25 the physics score answered a question nobody should be paid to
answer: *do the right files exist?* `S_traceability` awarded 88.0 whenever four
carrier documents were present on disk. An empty file with a conforming name
scored exactly like a suite that falsifies the physics, and the composite
`S_total` (81.5) was published on that basis.

The registry made the same category error at a larger scale. `invariant-count-sync`
fail-closes on a drift in the *number* of invariants — 132 — while never asking
whether any invariant has an executable falsifier. Measured for the first time
here: **39 of 98 P0 invariants declare a test carrier (0.398); 59 declare none.**

Existence is not evidence. This document defines what counts instead.

## What was borrowed, and from where

| Source | The strongest thing it does | How it lands here |
|---|---|---|
| ACM Artifact Review and Badging v1.1 | Separates *Artifacts Available* from *Results Reproduced* — the top badge requires the result to be obtained again, not the artifact to be present | The evidence chain scores `executed`/`green`, never `present` |
| NASA-STD-7009A (Models & Simulations) | Composite model credibility is capped by its **weakest** factor, not averaged | `AXIS_FLOOR` + `BLOCK-WEAKEST-AXIS-001`: a weighted total may not outrank its lowest axis |
| SLSA / in-toto attestation | Provenance names the builder, the materials, and the exact command, and is verified against the artifact digest | The run attestation records commit, command, and `junit_sha256`; a swapped report is rejected |
| Reproducible Builds | `SOURCE_DATE_EPOCH` removes wall-clock nondeterminism from artifacts | `deterministic_timestamp()` — same commit, byte-identical artifact |
| TOP Guidelines (Nosek et al. 2015) | Transparency is graded in levels, and the level is stated, not implied | Coverage is reported per priority tier, with the shortfall named (`unbacked_p0`) |
| Mutation testing (DeMillo 1978; Jia & Harman 2011) | A test that survives a mutant did not test anything | Every falsifier in `tests/tools/` was verified by mutating the code it guards |

## The evidence chain

Four links, each independently falsifiable, evaluated per invariant:

```
declared   the registry entry carries a `tests:` path
present    every declared path exists on disk
executed   every declared path appears in a JUnit report bound to HEAD
green      those files ran >= 1 non-skipped test with 0 failures and 0 errors
```

`green` is the only link that scores.

## Fail-closed rules

1. **No attestation → zero.** Absent `invariant_execution_attestation.json`, all
   execution and green coverage is 0 regardless of what is on disk.
2. **Foreign commit → zero.** An attestation whose `commit` differs from
   `$CI_COMMIT_SHA`/`$GITHUB_SHA`/`git rev-parse HEAD` is evidence about some
   other tree.
3. **Digest mismatch → zero.** If the JUnit report's SHA-256 no longer matches
   the attested digest, the report was replaced after the run.
4. **A skip is not a pass.** A file whose tests all skipped is `executed` but
   never `green`. Unrunnable tests are the classic way a suite goes green
   without testing anything.
5. **Partial execution is not execution.** If an invariant declares two files
   and only one ran, the invariant is not `executed`.

## Reproducing the measurement

```bash
python tools/invariant_execution_evidence.py --run --write   # execute + attest
python tools/physics_score.py --write                        # rescore + VERDICT.md
python -m pytest tests/tools/test_invariant_execution_evidence.py \
                 tests/tools/test_physics_score_weakest_axis.py -q
```

CI job: `invariant-execution-evidence` (`.gitlab-ci.yml`), advisory until
`p0_green_coverage` clears the 0.90 threshold already enforced as
`BLOCK-INV-EXEC-002`.

## What this does NOT claim

* It does not claim the physics is right. It claims a declared falsifier ran and
  did not fire.
* It does not measure test *strength*. A green test that asserts nothing still
  counts as green here; mutation testing is the separate instrument for that.
* 0.398 P0 coverage is not a passing number. It is the first honest one.
