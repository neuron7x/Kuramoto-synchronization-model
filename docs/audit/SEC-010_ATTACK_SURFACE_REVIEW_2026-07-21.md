# SEC-010 — Attack-surface review (API / CLI / filesystem) 2026-07-21

Enumeration of every externally- or operator-reachable entry point into GeoSync, with the
trust boundary and residual risk of each. This is a **research-verification** system with the
live-capital/production path frozen (OPS-001), so "external" here means: an operator running
the CLI/gates, a file the process reads, and the (currently minimal) HTTP API — not an
internet-exposed trading endpoint.

## 1. Console entry points (14) — `[project.scripts]` in pyproject.toml
`geosync-scripts`, `geosync-release-gate`, `geosync-import-architecture`, `geosync-pai`,
`geosync-sync`, `geosync-db`, `geosync-server`, `tp-kuramoto`, `geosync-research`, `mfn`,
`mfn-api`, `mfn-validate`, plus 2 module mains. **Trust boundary:** operator-invoked, local.
**Residual:** args are argparse-typed; no shell interpolation of args found. LOW.

## 2. HTTP API — `application/api/` (3 route-bearing modules)
Route handlers gated by `application/api/authorization.py`, `rate_limit.py`, `idempotency.py`.
`geosync-server` / `mfn-api` expose it. **Trust boundary:** the only network surface.
**Residual:** authorization + rate-limit + idempotency middleware present; not internet-exposed
by default. MEDIUM — a deployment decision, tracked under OPS/SEC-013 (container hardening).

## 3. Subprocess surface (77 files) — overwhelmingly `subprocess.run([...])`
The gates and CLIs shell out to `pytest`, `git`, `pip`. **All use `subprocess.run` with a LIST
argv (no `shell=True` interpolation of untrusted input found).** The single `exec(` hit is a
method named `exec` in `geosync/cli/geosync_cli.py:973`, NOT the `exec()` builtin. `os.system`:
0 in first-party. `eval()` on untrusted input: 0. **Residual:** LOW.

## 4. Deserialization surface — **the one real finding**
- `yaml.load(` unsafe: **0** — every YAML read is `safe_load`. GOOD.
- `pickle.load`: **3 first-party sites** — `core/indicators/cache.py` (cache blob),
  `core/neuro/training.py` (model payload, dump-side), `runtime/recovery_agent.py` (Q-table).
  **Risk:** `pickle.load` executes arbitrary code if the on-disk file is tampered. All three
  read files the process itself wrote to a local path (trusted-local), so exploitation requires
  prior local write access — but that is exactly the "tampered latch" threat the kill-switch
  fail-closed work (OPS-003) takes seriously elsewhere. **Recommended remediation (tracked
  follow-up, SEC-016 corpus):** integrity-tag the pickle files (HMAC over the bytes, verify
  before load) or migrate the Q-table/cache to a non-executable format (json/npz). MEDIUM.

## 5. Filesystem write surface (51 sites: core 28, runtime 11, execution 6, geosync 5, application 1)
Writes are to artifact/cache/state paths; the manifest + inventory + artifact-freshness gates
already detect tampering of the tracked/generated tree. **Residual:** LOW for tracked outputs;
the pickle state-files (§4) are the exception.

## Verdict
Attack surface is **small and mostly hardened**: no unsafe yaml, no os.system, no eval on
untrusted input, list-argv subprocess, auth+rate-limit on the HTTP surface. **One actionable
residual:** 3 `pickle.load` sites are a local-tamper code-exec surface — remediation filed as a
SEC-016 follow-up (integrity-tag or de-pickle). This document is the SEC-010 evidence artifact;
the pickle finding is stated, not hidden.
