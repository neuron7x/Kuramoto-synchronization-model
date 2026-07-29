#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""The decision packet — the only artifact the product actually delivers.

Everything else in this package exists so that this document can be produced
without lying. Its shape is fixed because the failure it prevents is a specific
one: a confident recommendation whose supporting reasoning cannot be separated
from its guesses after the fact.

Refusals encoded here:

* a packet that recommends an action with no registered prediction is refused —
  advice nobody can be wrong about is not decision support;
* an irreversible or above-threshold action carries `requires_approval` and the
  packet cannot mark itself approved;
* contradictions are a field, not an omission. When surviving hypotheses
  disagree, the packet says so instead of picking the pleasant one;
* when no question discriminates, `next_question` is null and the packet says
  what would have to become observable for the deadlock to break.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from services.cdi.model import CDIError, Hypothesis, HypothesisStatus, Reversibility
from services.cdi.registry import Prediction, Question


@dataclass(frozen=True)
class Recommendation:
    action: str
    rationale_hypothesis_ids: tuple[str, ...]
    reversibility: Reversibility
    expected_benefit: str
    failure_cost: str
    stop_conditions: tuple[str, ...]

    @property
    def requires_approval(self) -> bool:
        """Irreversible or costly-to-reverse actions never self-authorize."""
        return self.reversibility is not Reversibility.REVERSIBLE


@dataclass
class DecisionPacket:
    decision_id: str
    account_id: str
    generated_at: datetime
    observations: tuple[str, ...]
    hypotheses: tuple[Hypothesis, ...]
    predictions: tuple[Prediction, ...]
    next_question: Question | None
    recommendation: Recommendation | None
    contradictions: tuple[str, ...] = ()
    unknowns: tuple[str, ...] = ()
    approved_by: str = ""

    def __post_init__(self) -> None:
        if self.recommendation is not None and not self.predictions:
            raise CDIError(
                "UNFALSIFIABLE_RECOMMENDATION: an action is proposed with no registered "
                "prediction, so nothing about it could later be shown wrong"
            )
        if self.approved_by:
            raise CDIError(
                "SELF_APPROVAL: a packet cannot be generated pre-approved; approval is "
                "recorded by the gateway after a human acts on it"
            )

    @property
    def blocked(self) -> bool:
        return self.recommendation is not None and self.recommendation.requires_approval

    def surviving(self) -> tuple[Hypothesis, ...]:
        return tuple(
            h
            for h in self.hypotheses
            if h.status not in (HypothesisStatus.TOMBSTONED, HypothesisStatus.REFUTED)
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision_id": self.decision_id,
            "account_id": self.account_id,
            "generated_at": self.generated_at.isoformat(),
            "observations": list(self.observations),
            "hypotheses": [
                {
                    "id": h.id,
                    "claim": h.claim,
                    "status": h.status.value,
                    "confidence": h.confidence.value,
                    "supporting": list(h.supporting),
                    "contradicting": list(h.contradicting),
                    "failure_conditions": list(h.failure_conditions),
                    "weight": (
                        {
                            "value": h.weight.value,
                            "engine": h.weight.engine,
                            "model_version": h.weight.model_version,
                        }
                        if h.weight
                        else None
                    ),
                }
                for h in self.hypotheses
            ],
            "predictions": [
                {
                    "id": p.id,
                    "hypothesis_id": p.hypothesis_id,
                    "statement": p.statement,
                    "observable": p.observable,
                    "window_closes_at": p.window_closes_at.isoformat(),
                }
                for p in self.predictions
            ],
            "next_question": (
                {
                    "id": self.next_question.id,
                    "text": self.next_question.text,
                    "splits": list(self.next_question.splits),
                }
                if self.next_question
                else None
            ),
            "no_discriminating_question": self.next_question is None,
            "recommendation": (
                {
                    "action": self.recommendation.action,
                    "reversibility": self.recommendation.reversibility.value,
                    "expected_benefit": self.recommendation.expected_benefit,
                    "failure_cost": self.recommendation.failure_cost,
                    "stop_conditions": list(self.recommendation.stop_conditions),
                    "requires_approval": self.recommendation.requires_approval,
                }
                if self.recommendation
                else None
            ),
            "contradictions": list(self.contradictions),
            "unknowns": list(self.unknowns),
            "approved": bool(self.approved_by),
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2, sort_keys=True)
