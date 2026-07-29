#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""The action gate: what the system is permitted to do with what it believes.

This is the layer that decides between *recommend*, *ask*, and *abstain*. The
default is abstain, and each escalation away from it has to be earned:

* **abstain** — no hypothesis is actionable, or two survive with incompatible
  implications and no question separates them. The packet still ships; it
  carries the deadlock and what would break it.
* **ask** — a question discriminates. Asking is preferred over recommending
  whenever a cheap probe would change the answer, because the cost of one
  question is almost always below the cost of acting on the wrong model.
* **recommend** — one hypothesis is actionable and either dominates or the
  proposed action is safe under every survivor.

Nothing here executes. `Decision.execute_allowed` is False for anything that is
not reversible, and the field exists so a caller integrating this into an
automation runtime has to look straight at it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Iterable, Sequence

from services.cdi.model import (
    CDIError,
    Confidence,
    Hypothesis,
    HypothesisStatus,
    Reversibility,
)
from services.cdi.packet import DecisionPacket, Recommendation
from services.cdi.registry import Prediction, Question, classify, select_question
from services.cdi.verticals import Readiness, by_key


class Mode(Enum):
    ABSTAIN = "ABSTAIN"
    ASK = "ASK"
    RECOMMEND = "RECOMMEND"


@dataclass(frozen=True)
class Decision:
    mode: Mode
    reason: str
    question: Question | None = None
    recommendation: Recommendation | None = None

    @property
    def execute_allowed(self) -> bool:
        """Only a reversible recommendation may ever be automated, and even then
        the runtime decides. This property is a floor, not a permission."""
        return (
            self.mode is Mode.RECOMMEND
            and self.recommendation is not None
            and self.recommendation.reversibility is Reversibility.REVERSIBLE
        )


def _alive(hypotheses: Iterable[Hypothesis]) -> list[Hypothesis]:
    return [
        h
        for h in hypotheses
        if h.status not in (HypothesisStatus.TOMBSTONED, HypothesisStatus.REFUTED)
    ]


def contradictions(hypotheses: Sequence[Hypothesis]) -> tuple[str, ...]:
    """Surviving hypotheses that cite the same observation for opposite readings.

    An observation appearing as `supporting` for one survivor and `contradicting`
    for another is the honest signal that the evidence is being read two ways.
    The packet reports it instead of resolving it silently.
    """
    alive = _alive(hypotheses)
    found: list[str] = []
    for i, a in enumerate(alive):
        for b in alive[i + 1 :]:
            shared = (set(a.supporting) & set(b.contradicting)) | (
                set(a.contradicting) & set(b.supporting)
            )
            for obs in sorted(shared):
                found.append(
                    f"observation {obs} supports {a.id} and counts against {b.id}: "
                    "the same evidence is being read two ways"
                )
    return tuple(found)


def decide(
    hypotheses: Sequence[Hypothesis],
    predictions: Sequence[Prediction],
    questions: Sequence[Question],
    candidate: Recommendation | None = None,
) -> Decision:
    """Abstain unless something has been earned. Ask before acting."""
    alive = _alive(hypotheses)
    if not alive:
        return Decision(Mode.ABSTAIN, "every hypothesis has been refuted or tombstoned")

    statuses = {h.id: classify(h, alive, predictions) for h in alive}
    actionable = [h for h in alive if statuses[h.id] is HypothesisStatus.ACTIONABLE]

    question = select_question(questions, alive)

    if len(alive) > 1 and question is not None:
        return Decision(
            Mode.ASK,
            f"{len(alive)} explanations survive and question {question.id} separates "
            f"{len(question.splits)} of them; asking costs less than acting on the wrong one",
            question=question,
        )

    if not actionable:
        return Decision(
            Mode.ABSTAIN,
            "no surviving hypothesis predicts anything its rivals do not, so no "
            "action follows from the distinction between them",
        )

    if len(actionable) > 1:
        return Decision(
            Mode.ABSTAIN,
            f"{len(actionable)} hypotheses are actionable and no available question "
            "separates them; the deadlock is reported rather than broken by preference",
        )

    if candidate is None:
        return Decision(
            Mode.ABSTAIN,
            f"hypothesis {actionable[0].id} is actionable but no bounded action was "
            "proposed for it",
        )

    if actionable[0].confidence is Confidence.SPECULATIVE and candidate.requires_approval:
        return Decision(
            Mode.ABSTAIN,
            f"a {candidate.reversibility.value} action rests on a SPECULATIVE "
            "hypothesis; the asymmetry between the two forbids recommending it",
        )

    return Decision(
        Mode.RECOMMEND,
        f"hypothesis {actionable[0].id} is the only actionable survivor and the "
        f"proposed action is bounded with {len(candidate.stop_conditions)} stop conditions",
        recommendation=candidate,
    )


def build_packet(
    decision_id: str,
    account_id: str,
    generated_at: datetime,
    observation_ids: Sequence[str],
    hypotheses: Sequence[Hypothesis],
    predictions: Sequence[Prediction],
    questions: Sequence[Question],
    candidate: Recommendation | None = None,
    unknowns: Sequence[str] = (),
    vertical: str = "",
) -> tuple[DecisionPacket, Decision]:
    """Assemble the deliverable. The decision drives the packet, not the reverse.

    `vertical` names the decision domain and is mandatory. The self-audit recorded
    it as a HIGH gap that nothing stopped a customer pointing this at candidates
    or borrowers, where the protected-attribute refusal — which matches variable
    NAMES, not meanings — is necessary and not sufficient. A domain field that a
    caller may omit is a policy; one the constructor demands, and refuses when the
    domain is BLOCKED, is a control.

    It does not make the product safe for hiring. It makes hiring impossible to
    reach by accident, which is the part that can be enforced here.
    """
    if generated_at.tzinfo is None:
        raise CDIError("NAIVE_TIMESTAMP: a packet needs an explicit offset")

    if not vertical.strip():
        raise CDIError(
            "UNSCOPED_DECISION: every packet must name its decision domain. An "
            "unscoped packet is one nobody can refuse on domain grounds"
        )
    pack = by_key(vertical)  # raises NO_SUCH_VERTICAL on an unknown domain
    if pack.readiness is Readiness.BLOCKED:
        raise CDIError(
            f"BLOCKED_DOMAIN: '{vertical}' is not deliverable — " + "; ".join(pack.unresolved)
        )

    decision = decide(hypotheses, predictions, questions, candidate)
    alive = _alive(hypotheses)

    notes = list(unknowns)
    if (
        decision.mode is Mode.ABSTAIN
        and select_question(questions, alive) is None
        and len(alive) > 1
    ):
        notes.append(
            "no question on the list separates the surviving explanations; a new "
            "observable would have to be introduced before this can be resolved"
        )

    packet = DecisionPacket(
        decision_id=decision_id,
        account_id=account_id,
        generated_at=generated_at,
        observations=tuple(observation_ids),
        hypotheses=tuple(hypotheses),
        predictions=tuple(predictions),
        next_question=decision.question,
        recommendation=decision.recommendation,
        contradictions=contradictions(hypotheses),
        unknowns=tuple(notes),
    )
    return packet, decision
