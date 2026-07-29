#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Attestation and linkage — what a lone digest cannot give you.

``payload_sha256`` proves that *this* file has not changed since someone wrote
down that number. It proves nothing about who produced it, under what
conditions, or whether an earlier report was quietly replaced. Two established
shapes cover the gap, and this module implements the parts that are honestly
implementable offline:

**in-toto Statement v1** (verified against the spec 2026-07-29): required
fields ``_type = https://in-toto.io/Statement/v1``, ``subject`` (array of
``{name, digest}``), ``predicateType``, ``predicate``; the Statement's job is
to bind a predicate to specific artifact digests, matched "purely by digest,
regardless of content type". The report becomes the subject; the run conditions
become the predicate.

**SLSA v1.1 provenance** (verified 2026-07-29) supplies the honest vocabulary
for the builder: ``builder.id`` denotes "the transitive closure of all entities
that are, by necessity, trusted to faithfully run the build and record the
provenance". For this protocol that closure is: the operator's workstation or
the GitLab runner, this repository's code, and the person who ran it. That is
written into the predicate rather than implied — SLSA also states plainly that
provenance does not guarantee source correctness or hermeticity, which is
exactly why the protocol's own axes stay separate from it.

**RFC 9162 (Certificate Transparency 2.0)** describes what is still missing: an
append-only Merkle log with inclusion and consistency proofs, watched by
independent monitors. This module keeps a local hash-chained JSONL log, which
detects *modification or deletion of past entries by anyone who does not hold
the chain*. It is NOT a transparency log: there is no independent witness, no
inclusion proof for a third party, and a party who controls the whole file can
rewrite the chain end to end. That limitation is stated in the artifact itself
rather than left for a reader to discover.
"""

from __future__ import annotations

import hashlib
import json
import platform
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

STATEMENT_TYPE = "https://in-toto.io/Statement/v1"
PREDICATE_TYPE = "https://neuron7x.dev/attestations/EvidenceProtocolRun/v2"


class ChainError(RuntimeError):
    """Raised when the append-only log does not verify."""


@dataclass(frozen=True)
class BuilderIdentity:
    """The transitive trust closure, named rather than implied (SLSA v1.1)."""

    id: str
    runtime: str
    independent_validator: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "runtime": self.runtime,
            "independent_validator": self.independent_validator,
            "note": (
                "Trust closure: this machine, this repository's code, and the operator "
                "who ran it. Same authority as the code under evidence — execution "
                "isolation, not independent replication."
            ),
        }


def statement(
    *,
    report_name: str,
    report_sha256: str,
    builder: BuilderIdentity,
    config_sha256: str,
    repositories: dict[str, str],
    gate_ledger_sha256: str,
    generated_at: str,
    tool_version: str,
) -> dict[str, Any]:
    """Build an in-toto Statement v1 whose subject is the frozen report."""
    return {
        "_type": STATEMENT_TYPE,
        "subject": [{"name": report_name, "digest": {"sha256": report_sha256}}],
        "predicateType": PREDICATE_TYPE,
        "predicate": {
            "builder": builder.as_dict(),
            "protocol": {"tool_version": tool_version, "generated_at": generated_at},
            "inputs": {
                "config_sha256": config_sha256,
                "repository_commits": dict(sorted(repositories.items())),
            },
            "gate_ledger_sha256": gate_ledger_sha256,
            "environment": {
                "python": sys.version.split()[0],
                "platform": platform.platform(terse=True),
            },
            "limitations": [
                "No independent witness: this attestation is self-issued (RFC 9162 "
                "inclusion/consistency proofs are NOT provided).",
                "Not signed: integrity here is chain-local, not cryptographic identity.",
                "Provenance does not assert the claims are true, only how the report "
                "was produced (SLSA v1.1 makes the same disclaimer for builds).",
            ],
        },
    }


def canonical(payload: dict[str, Any]) -> bytes:
    """One serialization, so two parties compute the same digest."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def digest(payload: dict[str, Any]) -> str:
    return hashlib.sha256(canonical(payload)).hexdigest()


def append(log_path: Path, entry_statement: dict[str, Any]) -> dict[str, Any]:
    """Append a chained entry: each row commits to the digest of the previous."""
    previous = "0" * 64
    if log_path.is_file():
        rows = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if rows:
            previous = json.loads(rows[-1])["entry_sha256"]
    body = {"prev_sha256": previous, "statement": entry_statement}
    row = {**body, "entry_sha256": digest(body)}
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")
    return row


def verify_chain(log_path: Path) -> tuple[int, str]:
    """Recompute the whole chain. Returns (entries, head digest) or raises."""
    if not log_path.is_file():
        raise ChainError(f"CHAIN_MISSING: {log_path}")
    previous = "0" * 64
    count = 0
    for index, line in enumerate(log_path.read_text(encoding="utf-8").splitlines()):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ChainError(f"CHAIN_UNPARSEABLE at row {index}: {exc}") from exc
        if row.get("prev_sha256") != previous:
            raise ChainError(
                f"CHAIN_BROKEN at row {index}: prev={row.get('prev_sha256')!r} expected {previous!r}"
            )
        recomputed = digest({"prev_sha256": row["prev_sha256"], "statement": row["statement"]})
        if recomputed != row.get("entry_sha256"):
            raise ChainError(f"ENTRY_TAMPERED at row {index}: digest mismatch")
        previous = recomputed
        count += 1
    return count, previous
