#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Delta-4: a freeze block that is not recursively undefined.

v1 asked the report to carry ``sha256: <hash of this file>``. Inserting the
hash changes the bytes it was computed over, so the published value can never
match the published file (BLOCKER-1). It is not a rounding error in the
protocol; it is a fixed-point equation with no solution.

The fix is to hash a *prefix*, not the whole. ``payload_sha256`` covers every
byte before the line ``## FREEZE``. That prefix is immutable once the freeze
block is appended, so the value is stable, and — the part that matters — it is
checkable by a third party with two stdlib-free commands::

    sed '/^## FREEZE$/,$d' evidence-report.md | sha256sum

Canonicalization is declared in the block itself (UTF-8, NFC, LF) and applied
before writing, so the bytes on disk *are* the bytes hashed. No sidecar file is
needed, so the "one markdown file" constraint survives.

Guard: a payload that already contains a ``## FREEZE`` line would make ``sed``
cut at the wrong place and produce a hash nobody can reproduce. That is refused
rather than emitted.
"""

from __future__ import annotations

import hashlib
import unicodedata
from dataclasses import dataclass

FREEZE_MARKER = "## FREEZE"
_MARKER_LINE = FREEZE_MARKER + "\n"
VERIFY_COMMAND = "sed '/^## FREEZE$/,$d' {path} | sha256sum"


class FreezeError(ValueError):
    """Raised when a report cannot be frozen in a reproducible way."""


@dataclass(frozen=True)
class FreezeBlock:
    payload_sha256: str
    generated_at: str
    deadline: str
    budget_timebox_status: str

    def render(self) -> str:
        return (
            f"{FREEZE_MARKER}\n"
            f"payload_sha256: {self.payload_sha256}\n"
            "canonicalization:\n"
            "  encoding: UTF-8\n"
            "  unicode: NFC\n"
            "  newline: LF\n"
            "  scope: every byte before the line '## FREEZE'\n"
            f"generated_at: {self.generated_at}\n"
            f"deadline: {self.deadline}\n"
            f"budget_timebox_status: {self.budget_timebox_status}\n"
            f"verify: {VERIFY_COMMAND.format(path='<this file>')}\n"
        )


def canonicalize(text: str) -> str:
    """UTF-8 / NFC / LF, with exactly one trailing newline."""
    normalized = unicodedata.normalize("NFC", text)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    return normalized if normalized.endswith("\n") else normalized + "\n"


def payload_digest(payload: str) -> str:
    """SHA-256 over the canonical payload bytes — the prefix, nothing else."""
    return hashlib.sha256(canonicalize(payload).encode("utf-8")).hexdigest()


def render_report(payload: str, *, generated_at: str, deadline: str, budget_status: str) -> str:
    """Canonicalize, hash the prefix, append the freeze block."""
    canonical = canonicalize(payload)
    for line in canonical.split("\n"):
        if line == FREEZE_MARKER:
            raise FreezeError(
                "FREEZE_MARKER_IN_PAYLOAD: the payload already contains a '## FREEZE' line, "
                "which would make the documented sed verification cut at the wrong place"
            )
    block = FreezeBlock(
        payload_sha256=hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        generated_at=generated_at,
        deadline=deadline,
        budget_timebox_status=budget_status,
    )
    return canonical + block.render()


def split_report(data: bytes) -> tuple[bytes, bytes]:
    """Split raw report bytes exactly where ``sed '/^## FREEZE$/,$d'`` cuts."""
    marker = _MARKER_LINE.encode("utf-8")
    if data.startswith(marker):
        return b"", data
    index = data.find(b"\n" + marker)
    if index < 0:
        raise FreezeError("FREEZE_BLOCK_MISSING: no '## FREEZE' line in report")
    return data[: index + 1], data[index + 1 :]


def declared_payload_sha256(data: bytes) -> str:
    """Read the value the report claims for itself."""
    _, block = split_report(data)
    for line in block.decode("utf-8").split("\n"):
        if line.startswith("payload_sha256:"):
            return line.partition(":")[2].strip()
    raise FreezeError("PAYLOAD_SHA_MISSING: freeze block has no payload_sha256")


def verify_report(data: bytes) -> tuple[bool, str, str]:
    """Recompute the prefix digest and compare with the declared value.

    Returns ``(ok, computed, declared)``. Byte-level only: the report is
    trusted for nothing except what it can be made to prove.
    """
    payload, _ = split_report(data)
    computed = hashlib.sha256(payload).hexdigest()
    declared = declared_payload_sha256(data)
    return computed == declared, computed, declared
