#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Prediction registry, hypothesis lifecycle, and the question that separates.

Three rules carry the whole product, and each is enforced here rather than
documented and hoped for:

**A prediction registered after its outcome is not a prediction.** The registry
refuses to accept one whose window has already closed, and refuses to score one
whose outcome arrived before it was written. Retrospective explanation is the
default failure mode of every "AI reads your customer" pitch; making it
mechanically impossible is most of the product's honesty.

**A hypothesis that predicts nothing its rivals do not is NON_ACTIONABLE.**
Not wrong — useless for deciding. It is kept and labelled, because a distinction
that cannot pay for a decision should never be mistaken for insight.

**A hypothesis that survives untested is UNTESTED, not supported.** Absence of a
test is not evidence, and the status vocabulary refuses to let the two blur.

Question selection ranks by *discrimination* — how many surviving hypotheses an
answer would split — and never by how interesting the question sounds. Where no
question separates anything, the selector returns nothing and says so, which is
the abstention the product boundary requires.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Iterable

from services.cdi.model import (
    CDIError,
    Hypothesis,
    HypothesisStatus,
    Reversibility,
)


@dataclass(frozen=True)
class Prediction:
    """A falsifiable expectation, registered before its window closes."""

    id: str
    hypothesis_id: str
    statement: str
    observable: str  # what must be watched for this to be checkable
    window_closes_at: datetime
    registered_at: datetime
    decision_id: str = ""

    def __post_init__(self) -> None:
        if self.window_closes_at.tzinfo is None or self.registered_at.tzinfo is None:
            raise CDIError("NAIVE_TIMESTAMP: prediction windows need explicit offsets")
        if self.window_closes_at <= self.registered_at:
            raise CDIError(
                "WINDOW_ALREADY_CLOSED: a prediction whose window ends at or before "
                "registration cannot be falsified by anything"
            )
        if not self.observable:
            raise CDIError("UNOBSERVABLE_PREDICTION: no named observable means no way to be wrong")


@dataclass(frozen=True)
class Outcome:
    prediction_id: str
    happened: bool
    observed_at: datetime
    evidence_ids: tuple[str, ...]
    note: str = ""

    def __post_init__(self) -> None:
        if self.observed_at.tzinfo is None:
            raise CDIError("NAIVE_TIMESTAMP: outcomes need explicit offsets")
        if not self.evidence_ids:
            raise CDIError(
                "UNEVIDENCED_OUTCOME: recording what happened requires pointing at "
                "the observation that shows it"
            )


@dataclass(frozen=True)
class Question:
    """A candidate probe, with what it costs to ask and what it would split."""

    id: str
    text: str
    splits: tuple[str, ...]  # hypothesis ids whose answers would differ
    burden: int  # 1 cheap … 5 intrusive
    reversibility: Reversibility = Reversibility.REVERSIBLE
    prohibited: bool = False
    prohibition_reason: str = ""


class PredictionRegistry:
    """Append-only. The clock is injected so tests are not at its mercy."""

    def __init__(self, now: Callable[[], datetime] = lambda: datetime.now(tz=timezone.utc)) -> None:
        self._now = now
        self._predictions: dict[str, Prediction] = {}
        self._outcomes: dict[str, Outcome] = {}

    def register(self, prediction: Prediction) -> Prediction:
        if prediction.id in self._predictions:
            raise CDIError(f"DUPLICATE_PREDICTION: {prediction.id} already registered")
        if prediction.window_closes_at <= self._now():
            raise CDIError(
                "LATE_REGISTRATION: the window has already closed, so this would be "
                "an explanation dressed as a prediction"
            )
        self._predictions[prediction.id] = prediction
        return prediction

    def record_outcome(self, outcome: Outcome) -> Outcome:
        prediction = self._predictions.get(outcome.prediction_id)
        if prediction is None:
            raise CDIError(
                f"UNREGISTERED_OUTCOME: {outcome.prediction_id} was never predicted; "
                "recording it would let hindsight enter as foresight"
            )
        if outcome.prediction_id in self._outcomes:
            raise CDIError("OUTCOME_ALREADY_RECORDED: outcomes are written once")
        if outcome.observed_at < prediction.registered_at:
            raise CDIError(
                "OUTCOME_PRECEDES_PREDICTION: the event happened before the prediction "
                "was written; that is leakage, not accuracy"
            )
        self._outcomes[outcome.prediction_id] = outcome
        return outcome

    def pending(self) -> tuple[Prediction, ...]:
        return tuple(p for p in self._predictions.values() if p.id not in self._outcomes)

    def resolved(self) -> tuple[tuple[Prediction, Outcome], ...]:
        return tuple((self._predictions[pid], outcome) for pid, outcome in self._outcomes.items())

    def scoreboard(self) -> dict[str, int | str]:
        """Counts only. A hit rate over three predictions is noise with a decimal point."""
        resolved = self.resolved()
        hits = sum(1 for _, outcome in resolved if outcome.happened)
        board: dict[str, int | str] = {
            "registered": len(self._predictions),
            "resolved": len(resolved),
            "pending": len(self.pending()),
            "hits": hits,
            "misses": len(resolved) - hits,
        }
        board["rate_reportable"] = "no" if len(resolved) < 20 else "yes"
        board["rate_note"] = (
            "fewer than 20 resolved predictions: report counts, not a rate"
            if len(resolved) < 20
            else "sample large enough to report a rate with its interval"
        )
        return board


def classify(
    hypothesis: Hypothesis, rivals: Iterable[Hypothesis], predictions: Iterable[Prediction]
) -> HypothesisStatus:
    """Actionable, non-actionable or untested — decided by what it forecasts."""
    own = [p for p in predictions if p.hypothesis_id == hypothesis.id]
    if not own:
        return HypothesisStatus.UNTESTED

    rival_ids = {r.id for r in rivals if r.id != hypothesis.id}
    rival_statements = {p.statement for p in predictions if p.hypothesis_id in rival_ids}
    distinct = [p for p in own if p.statement not in rival_statements]
    if not distinct and rival_ids:
        return HypothesisStatus.NON_ACTIONABLE
    return HypothesisStatus.ACTIONABLE


def select_question(
    questions: Iterable[Question], surviving: Iterable[Hypothesis]
) -> Question | None:
    """Most discrimination per unit of burden, among permitted questions only.

    Returns None when nothing on the list separates anything: the honest output
    of "I have no probe that would change my mind" is silence plus a note, not
    the least-bad question asked anyway.
    """
    alive = {
        h.id
        for h in surviving
        if h.status not in (HypothesisStatus.TOMBSTONED, HypothesisStatus.REFUTED)
    }
    permitted = [q for q in questions if not q.prohibited]
    scored = [
        (len(set(q.splits) & alive) / max(q.burden, 1), -q.burden, q)
        for q in permitted
        if len(set(q.splits) & alive) >= 2
    ]
    if not scored:
        return None
    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return scored[0][2]
