#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Cognitive Decision Intelligence — the state model, with its refusals in code.

The product claim is narrow and must stay narrow: *given what was observed, which
competing explanations of an actor's goals and constraints survive, what do they
predict differently, and which question separates them?* Everything here exists
to stop that claim inflating into mind-reading.

Six separations are structural rather than editorial — each is a distinct type,
so a caller cannot accidentally pass one where another is meant:

    Observation   something recorded as having happened, with provenance
    Statement     something an actor SAID, which is an observation about speech
                  and never an observation about belief
    LatentEstimate  an inferred goal/constraint/belief, always attached to the
                  hypothesis that proposes it
    Prediction    a falsifiable expectation registered BEFORE its window closes
    Recommendation a bounded action proposal, never self-executing
    Outcome       what actually happened, recorded after the fact

Confidence is a tag, not a number. `ANCHORED / EXTRAPOLATED / SPECULATIVE /
UNKNOWN` is the same ladder the evidence protocol uses, for the same reason: a
number invented by a language model reads as a measurement and is not one. A
probability may only appear when an inference engine computed it, and the field
that carries it also carries the model version that produced it — see
`PosteriorWeight`.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any

SCHEMA_VERSION = "cdi/2026.07.29"


class Confidence(Enum):
    """What kind of thing the statement is, not how sure someone feels."""

    ANCHORED = "ANCHORED"
    EXTRAPOLATED = "EXTRAPOLATED"
    SPECULATIVE = "SPECULATIVE"
    UNKNOWN = "UNKNOWN"


class HypothesisStatus(Enum):
    FORMED = "FORMED"
    BOUND = "BOUND"  # evidence attached
    ACTIONABLE = "ACTIONABLE"  # makes a prediction rivals do not
    NON_ACTIONABLE = "NON_ACTIONABLE"
    UNTESTED = "UNTESTED"  # survived only because nothing was tried
    SUPPORTED = "SUPPORTED"
    REFUTED = "REFUTED"
    MERGED = "MERGED"
    SPLIT = "SPLIT"
    TOMBSTONED = "TOMBSTONED"


class ObservationKind(Enum):
    ACTION = "ACTION"  # the actor did something
    STATEMENT = "STATEMENT"  # the actor said something
    ARTIFACT = "ARTIFACT"  # a document, ticket, contract, log line
    SYSTEM_EVENT = "SYSTEM_EVENT"


class Reversibility(Enum):
    REVERSIBLE = "REVERSIBLE"
    COSTLY_TO_REVERSE = "COSTLY_TO_REVERSE"
    IRREVERSIBLE = "IRREVERSIBLE"


class CDIError(ValueError):
    """Raised when the model is asked to record something it must refuse."""


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise CDIError("NAIVE_TIMESTAMP: every record needs an explicit offset")
    return value.astimezone(timezone.utc)


def digest(payload: Any) -> str:
    """Stable identity for a record: two identical records get one id."""
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:20]


# --- protected-attribute refusal -------------------------------------------
# Inferring these is prohibited by the product boundary, so the model refuses to
# STORE them rather than trusting every caller to remember. The list is
# deliberately blunt: a latent variable named "ethnicity_estimate" is refused
# whatever the surrounding intent.
_PROTECTED = re.compile(
    r"\b(race|ethnic|religio|sexual|orientation|gender_identity|disabilit|"
    r"pregnan|health|diagnos|psychiatric|immigration|union_member|political_"
    r"affiliation|criminal_record)\w*",
    re.IGNORECASE,
)


def refuse_protected(name: str, where: str) -> None:
    match = _PROTECTED.search(name)
    if match:
        raise CDIError(
            f"PROTECTED_ATTRIBUTE_REFUSED: {where} names '{match.group(0)}'. "
            "Inferring protected attributes is outside this product's boundary."
        )


@dataclass(frozen=True)
class Observation:
    """Something recorded as having happened. Never an inference."""

    id: str
    actor_id: str
    kind: ObservationKind
    body: str
    occurred_at: datetime
    recorded_at: datetime
    source: str
    sensitivity: str = "business"

    def __post_init__(self) -> None:
        object.__setattr__(self, "occurred_at", _utc(self.occurred_at))
        object.__setattr__(self, "recorded_at", _utc(self.recorded_at))
        if not self.source:
            raise CDIError("NO_PROVENANCE: an observation without a source is a rumour")

    @property
    def is_speech(self) -> bool:
        """A statement is evidence about what was SAID, not about what is believed."""
        return self.kind is ObservationKind.STATEMENT


@dataclass(frozen=True)
class LatentEstimate:
    """An inferred goal, constraint or belief — owned by one hypothesis."""

    variable: str
    value: str
    basis: tuple[str, ...]  # observation ids this rests on
    confidence: Confidence

    def __post_init__(self) -> None:
        refuse_protected(self.variable, "latent variable")
        if self.confidence is not Confidence.UNKNOWN and not self.basis:
            raise CDIError(
                f"UNGROUNDED_ESTIMATE: '{self.variable}' claims {self.confidence.value} "
                "with no observation behind it; that is UNKNOWN with extra steps"
            )


@dataclass(frozen=True)
class PosteriorWeight:
    """A number only exists here when an engine computed it, with its version."""

    value: float
    engine: str
    model_version: str

    def __post_init__(self) -> None:
        if not 0.0 <= self.value <= 1.0:
            raise CDIError(f"WEIGHT_OUT_OF_RANGE: {self.value}")
        if not self.engine or not self.model_version:
            raise CDIError(
                "UNATTRIBUTED_WEIGHT: a probability without the engine and version "
                "that produced it cannot be audited, so it cannot be stored"
            )


@dataclass
class Hypothesis:
    """One competing explanation, and the conditions under which it dies."""

    id: str
    claim: str
    latent: tuple[LatentEstimate, ...]
    supporting: tuple[str, ...] = ()
    contradicting: tuple[str, ...] = ()
    assumptions: tuple[str, ...] = ()
    failure_conditions: tuple[str, ...] = ()
    status: HypothesisStatus = HypothesisStatus.FORMED
    confidence: Confidence = Confidence.SPECULATIVE
    weight: PosteriorWeight | None = None
    model_version: str = SCHEMA_VERSION
    tombstone_reason: str = ""

    def __post_init__(self) -> None:
        if not self.failure_conditions:
            raise CDIError(
                f"UNFALSIFIABLE: hypothesis '{self.id}' states no condition under "
                "which it would be wrong, so no evidence could ever remove it"
            )

    def bind(self, supporting: tuple[str, ...], contradicting: tuple[str, ...]) -> None:
        self.supporting = supporting
        self.contradicting = contradicting
        self.status = HypothesisStatus.BOUND

    def tombstone(self, reason: str) -> None:
        """Rejected hypotheses are kept. Deleting them erases the disagreement."""
        if not reason:
            raise CDIError("SILENT_REJECTION: a hypothesis may not be dropped without a reason")
        self.status = HypothesisStatus.TOMBSTONED
        self.tombstone_reason = reason
