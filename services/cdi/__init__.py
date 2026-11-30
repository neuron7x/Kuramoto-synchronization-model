#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Cognitive Decision Intelligence — competing models of an actor, kept honest.

Import surface is deliberately small: the state model, the prediction registry,
the action gate, and the packet that leaves the building.
"""

from services.cdi.model import (
    SCHEMA_VERSION,
    CDIError,
    Confidence,
    Hypothesis,
    HypothesisStatus,
    LatentEstimate,
    Observation,
    ObservationKind,
    PosteriorWeight,
    Reversibility,
)
from services.cdi.packet import DecisionPacket, Recommendation
from services.cdi.policy import Decision, Mode, build_packet, contradictions, decide
from services.cdi.registry import (
    Outcome,
    Prediction,
    PredictionRegistry,
    Question,
    classify,
    select_question,
)

__all__ = [
    "SCHEMA_VERSION",
    "CDIError",
    "Confidence",
    "Decision",
    "DecisionPacket",
    "Hypothesis",
    "HypothesisStatus",
    "LatentEstimate",
    "Mode",
    "Observation",
    "ObservationKind",
    "Outcome",
    "PosteriorWeight",
    "Prediction",
    "PredictionRegistry",
    "Question",
    "Recommendation",
    "Reversibility",
    "build_packet",
    "classify",
    "contradictions",
    "decide",
    "select_question",
]
