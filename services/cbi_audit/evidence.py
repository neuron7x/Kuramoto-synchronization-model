#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Evidence tags and the numeric discipline, as objects that refuse.

An audit is worth exactly as much as its weakest unchallenged assertion. The
tags below exist so that "we measured it", "we derived it" and "we think so"
cannot be written in the same sentence and read as one claim.

The load-bearing refusal: **UNKNOWN never becomes an estimate.** A `Quantity`
with no measured value carries no number at all — there is no field to put one
in — and arithmetic over any UNKNOWN input yields UNKNOWN rather than a
plausible figure. That is the single behaviour that separates an audit from a
business plan.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Iterable


class AuditError(ValueError):
    """Raised when the auditor is asked to record something it must refuse."""


class Tag(Enum):
    """What kind of thing a statement is. Ordered weakest-last on purpose."""

    OBSERVED = "OBSERVED"  # present in supplied data, code, logs, artifacts
    DERIVED = "DERIVED"  # computed from observed inputs by a named procedure
    ANCHORED = "ANCHORED"  # backed by a named source or verified artifact
    EXTRAPOLATED = "EXTRAPOLATED"  # bounded extension, assumptions explicit
    SPECULATIVE = "SPECULATIVE"  # hypothesis without sufficient evidence
    UNKNOWN = "UNKNOWN"  # required information absent or unverifiable


#: Weakest-link order. An aggregate is never stronger than its weakest input.
_STRENGTH = {
    Tag.OBSERVED: 5,
    Tag.DERIVED: 4,
    Tag.ANCHORED: 4,
    Tag.EXTRAPOLATED: 2,
    Tag.SPECULATIVE: 1,
    Tag.UNKNOWN: 0,
}


def weakest(tags: Iterable[Tag]) -> Tag:
    """Aggregate provenance. No inputs means UNKNOWN, not OBSERVED."""
    collected = list(tags)
    if not collected:
        return Tag.UNKNOWN
    return min(collected, key=lambda tag: _STRENGTH[tag])


class Status(Enum):
    """Implementation status of a claimed function. A name is not a function."""

    IMPLEMENTED = "IMPLEMENTED"
    PARTIALLY_IMPLEMENTED = "PARTIALLY_IMPLEMENTED"
    SPECIFIED_NOT_IMPLEMENTED = "SPECIFIED_NOT_IMPLEMENTED"
    CLAIMED_NOT_VERIFIED = "CLAIMED_NOT_VERIFIED"
    ABSENT = "ABSENT"
    UNKNOWN = "UNKNOWN"


#: Artifact kinds that can move a function out of CLAIMED_NOT_VERIFIED.
_REAL_EVIDENCE = frozenset(
    {"implementation", "test", "runtime_trace", "deployment", "api_contract"}
)

#: Things that look like evidence and are not.
_FAKE_EVIDENCE = frozenset(
    {"diagram", "prompt", "mockup", "pseudocode", "placeholder", "marketing", "name"}
)


@dataclass(frozen=True)
class Artifact:
    """One piece of supplied material, with what it can and cannot support."""

    kind: str
    locator: str
    supplied: bool

    def __post_init__(self) -> None:
        if not self.locator:
            raise AuditError("NO_LOCATOR: an artifact nobody can open is not an artifact")
        if self.kind not in _REAL_EVIDENCE | _FAKE_EVIDENCE:
            raise AuditError(
                f"UNKNOWN_ARTIFACT_KIND: {self.kind!r} is neither evidence nor a known "
                "non-evidence genre; classify it before citing it"
            )

    @property
    def counts_as_evidence(self) -> bool:
        """A diagram is not an implementation, however good the diagram is."""
        return self.supplied and self.kind in _REAL_EVIDENCE


def classify_function(artifacts: Iterable[Artifact], claimed: bool = True) -> Status:
    """Status from artifacts alone. Intent, naming and confidence do not enter."""
    supplied = [a for a in artifacts if a.supplied]
    real = [a for a in supplied if a.counts_as_evidence]
    if not claimed:
        return Status.ABSENT
    if not supplied:
        return Status.CLAIMED_NOT_VERIFIED
    if not real:
        # Only diagrams, prompts, mockups: the specification exists, the code does not.
        return Status.SPECIFIED_NOT_IMPLEMENTED
    kinds = {a.kind for a in real}
    if {"implementation", "test"} <= kinds:
        return Status.IMPLEMENTED
    return Status.PARTIALLY_IMPLEMENTED


@dataclass(frozen=True)
class Quantity:
    """A number with the six fields that make it auditable — or no number at all.

    There is deliberately no way to store a value without its metric, unit,
    window, source, procedure and owner. A figure missing any of them is not a
    weaker measurement; it is not a measurement.
    """

    metric: str
    unit: str
    window: str
    source: str
    procedure: str
    owner: str
    value: float | None = None
    tag: Tag = Tag.UNKNOWN

    def __post_init__(self) -> None:
        if self.value is not None:
            missing = [
                name
                for name in ("metric", "unit", "window", "source", "procedure", "owner")
                if not str(getattr(self, name)).strip()
            ]
            if missing:
                raise AuditError(
                    f"UNPROVENANCED_NUMBER: {self.metric or '<unnamed>'}={self.value} is "
                    f"missing {missing}; a figure without provenance cannot be audited"
                )
            if self.tag is Tag.UNKNOWN:
                raise AuditError(
                    "UNKNOWN_WITH_A_VALUE: a quantity tagged UNKNOWN may not carry a "
                    "number; that is exactly the conversion this audit forbids"
                )
        elif self.tag not in (Tag.UNKNOWN, Tag.SPECULATIVE):
            raise AuditError(
                f"MISSING_VALUE_STRONG_TAG: {self.metric!r} has no value but claims "
                f"{self.tag.value}; absent inputs are UNKNOWN"
            )

    @property
    def known(self) -> bool:
        return self.value is not None

    def __str__(self) -> str:
        if not self.known:
            return f"{self.metric} = UNKNOWN [{self.unit}, {self.window}] needs: {self.procedure}"
        return f"{self.metric} = {self.value} {self.unit} [{self.window}, {self.source}]"


def unknown(metric: str, unit: str, needs: str, owner: str = "UNASSIGNED") -> Quantity:
    """Shorthand for a variable that must be measured before anything is claimed."""
    return Quantity(
        metric=metric,
        unit=unit,
        window="UNMEASURED",
        source="UNMEASURED",
        procedure=needs,
        owner=owner,
        value=None,
        tag=Tag.UNKNOWN,
    )


def subtract(minuend: Quantity, *subtrahends: Quantity, metric: str, owner: str) -> Quantity:
    """Symbolic-first arithmetic: one UNKNOWN input makes the result UNKNOWN.

    This is the whole financial section in one function. Every temptation to
    'estimate the missing cost' dies here, because there is no code path that
    produces a number from an absent one.
    """
    parts = (minuend,) + subtrahends
    if any(not part.known for part in parts):
        absent = [part.metric for part in parts if not part.known]
        return Quantity(
            metric=metric,
            unit=minuend.unit,
            window="BLOCKED",
            source="BLOCKED",
            procedure=f"measure first: {', '.join(absent)}",
            owner=owner,
            value=None,
            tag=Tag.UNKNOWN,
        )
    total = float(minuend.value or 0.0) - sum(float(p.value or 0.0) for p in subtrahends)
    return Quantity(
        metric=metric,
        unit=minuend.unit,
        window=minuend.window,
        source="derived",
        procedure=f"{minuend.metric} - " + " - ".join(p.metric for p in subtrahends),
        owner=owner,
        value=total,
        tag=Tag.DERIVED,
    )
