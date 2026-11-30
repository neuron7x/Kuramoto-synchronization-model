# Operating handbook and incident procedure

Two audiences: the analyst running a case today with the built core, and the operator who
will run the service if it is built. Sections marked **SPEC-ONLY** describe the latter.

---

## 1. Running a case with what exists today

The core is a library. A session looks like this:

1. **Load observations.** Each needs a source. If you cannot name where it came from, it
   is not an observation — it is something someone remembers, and it goes in as a
   STATEMENT with the person who said it as the source.
2. **Separate speech from action.** Anything the actor *said* is `STATEMENT`. This is the
   discipline that most changes the output; teams routinely record "he's committed" as a
   fact about the buyer rather than a fact about a sentence.
3. **Write ≥2 hypotheses.** Each must state what would make it wrong. If you cannot write
   a failure condition, the constructor refuses it, and that refusal is information:
   the explanation you were about to run on could not have been removed by evidence.
4. **Bind evidence in both directions.** `supporting` and `contradicting`. A hypothesis
   with no `contradicting` list after a real case review has probably not been examined.
5. **Register one prediction per hypothesis**, each with an observable and a window. Where
   two hypotheses predict the same thing, `classify()` marks both NON_ACTIONABLE — that is
   the signal that the distinction you are holding does not pay for a decision.
6. **Ask the selected question, or record that none separates them.**
7. **Record the outcome when the window closes**, with evidence ids. Do not skip the
   misses; the misses are the only thing that makes the hits mean anything.

```bash
python -m pytest tests/services/cdi -q
```

## 2. Daily checks (SPEC-ONLY)

| Check | Threshold | Action if breached |
|---|---|---|
| Predictions whose window closed with no outcome | > 10 % | chase; a stale ledger is a dead ledger |
| `cdi_abstain_ratio` | > 0.70 / 7 days | review boards: is anyone writing rivals? |
| `cdi_untested_survivor_ratio` | > 0.60 | the board is decorative; stop and diagnose |
| New refusal codes appearing | any | investigate the caller |
| `cdi_late_registration_attempts` | > 0 | §4 incident |

## 3. Weekly

- Read every `cdi.decision.overridden` with its reason. This is where the product either
  learns something or is quietly being ignored.
- Review the latent-variable register ([SECURITY.md](SECURITY.md) §6).
- Recompute the scoreboard. Say the counts out loud; do not say a rate below 20 resolved.

## 4. Incident procedure

**Severity is defined by what became unfalsifiable, not by downtime.**

| Sev | Definition | Example |
|---|---|---|
| **S1** | The ledger's integrity is in question | backdating detected; clock moved; outcome recorded before its prediction |
| **S2** | The boundary was crossed | a protected attribute reached storage; a packet emitted approved |
| **S3** | The product is silently useless | abstention > 70 %, or predictions per decision < 1 for two weeks |
| **S4** | Availability or latency | API down, packets slow |

Note the ordering: **an outage is the least severe class.** A system that is down is
honest about being down. A system quietly producing unfalsifiable advice is the failure
this product exists to prevent.

### S1 — ledger integrity

1. **Freeze writes** to `prediction` and `outcome`. Do not repair rows.
2. Export the affected range with `registered_at`, `observed_at`, and server clock samples.
3. Run adversarial check C1 ([EVALUATION_PROTOCOL.md](EVALUATION_PROTOCOL.md) §4) over the
   whole account, not just the reported window.
4. Mark every packet whose predictions fall in the affected range as
   `integrity: DISPUTED`. Do not delete them.
5. Any metric computed from the affected range is withdrawn and reported as `UNKNOWN`,
   including metrics already shown to the customer.
6. Write the post-mortem before restoring writes.

### S2 — boundary crossing

1. Identify the object and the path that admitted it.
2. Delete the offending latent estimate; retain the `RefusalEvent`/audit trail of the
   incident itself.
3. Notify the data owner within the contractual window (**UNKNOWN** — no contract drafted).
4. Add the case as a test in `tests/services/cdi/` before closing. A boundary crossing with
   no regression test is an open door with a note taped to it.

### S3 — silent uselessness

1. Sample 20 recent packets and read them.
2. Check C6 (vacuous abstention): were boards uncontested?
3. If yes, the failure is upstream of the software — hypotheses are not being written. Stop
   the pilot clock and go back to §1 step 3.

### S4 — availability

Standard: page, restore, post-mortem. No packet is served from cache; a stale packet is
worse than no packet.

## 5. What to say to a customer during an incident

The same rule as everywhere else: state what is known, what is unknown, and what would
resolve it. For S1, the sentence is *"we cannot currently vouch for the prediction ledger
in this range, so we have withdrawn the numbers derived from it"* — before they ask.

## 6. Not yet written

- On-call rotation, escalation paths, contact tree.
- Backup and restore procedure, and the test that proves the restore works.
- Contractual notification windows.
