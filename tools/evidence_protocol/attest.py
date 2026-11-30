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

import base64
import binascii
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
    signed: bool = False,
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
                (
                    "Signed by the operator: this establishes WHO ISSUED the statement, "
                    "not who independently checked it."
                    if signed
                    else "Not signed: integrity here is chain-local, not cryptographic identity."
                ),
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


# ── DSSE signing ──────────────────────────────────────────────────────────
# An unsigned statement says what happened; it does not say who says so. DSSE
# (Dead Simple Signing Envelope) is the shape in-toto/SLSA use, and the part
# that matters is the Pre-Authentication Encoding: the signature covers
# "DSSEv1 <len(type)> <type> <len(body)> <body>", so a payload cannot be
# re-labelled with a different predicateType and keep its signature. Verified
# against the DSSE protocol spec on 2026-07-29.
#
# This is identity, NOT independence: the operator signs their own statement.
# It closes "who produced this" and leaves "who checked it" exactly where the
# report already says it is.

PAYLOAD_TYPE = "application/vnd.in-toto+json"


def pae(payload_type: str, body: bytes) -> bytes:
    """DSSE Pre-Authentication Encoding. Binds the body to its type."""
    type_bytes = payload_type.encode("utf-8")
    return b"DSSEv1 %d %s %d %s" % (len(type_bytes), type_bytes, len(body), body)


def sign_statement(
    entry_statement: dict[str, Any], private_key_pem: bytes, key_id: str
) -> dict[str, Any]:
    """Wrap a statement in a signed DSSE envelope (ed25519)."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    key = serialization.load_pem_private_key(private_key_pem, password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ChainError("SIGNING_KEY_NOT_ED25519")
    body = canonical(entry_statement)
    signature = key.sign(pae(PAYLOAD_TYPE, body))
    return {
        "payloadType": PAYLOAD_TYPE,
        "payload": base64.b64encode(body).decode("ascii"),
        "signatures": [{"keyid": key_id, "sig": base64.b64encode(signature).decode("ascii")}],
    }


def verify_envelope(envelope: dict[str, Any], public_key_pem: bytes) -> dict[str, Any]:
    """Verify a DSSE envelope and return the statement it carries.

    Raises ChainError on any failure. A caller that catches this and continues
    has decided to trust an unverified statement, which is a decision worth
    having to write down.
    """
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        payload_type = envelope["payloadType"]
        body = base64.b64decode(envelope["payload"], validate=True)
        signatures = envelope["signatures"]
    except (KeyError, TypeError, binascii.Error) as exc:
        raise ChainError(f"ENVELOPE_MALFORMED: {exc}") from exc
    if not signatures:
        raise ChainError("ENVELOPE_UNSIGNED: no signatures present")

    key = serialization.load_pem_public_key(public_key_pem)
    if not isinstance(key, Ed25519PublicKey):
        raise ChainError("VERIFY_KEY_NOT_ED25519")
    encoded = pae(payload_type, body)
    for entry in signatures:
        try:
            key.verify(base64.b64decode(entry["sig"], validate=True), encoded)
        except (InvalidSignature, KeyError, binascii.Error):
            continue
        return json.loads(body.decode("utf-8"))
    raise ChainError("SIGNATURE_INVALID: no signature verified against this key")


def generate_keypair() -> tuple[bytes, bytes]:
    """Ed25519 keypair as (private_pem, public_pem). Convenience for operators."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    private = Ed25519PrivateKey.generate()
    return (
        private.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ),
        private.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ),
    )
