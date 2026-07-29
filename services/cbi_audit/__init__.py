#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Cognitive Business Intelligence Gap Auditor — the audit as executable code.

An auditor delivered as a prompt is a style. Delivered as this package it is a
computation: verdicts are properties derived from records, UNKNOWN never becomes
an estimate, and an audit that examined nothing FAILs instead of passing quietly.
"""

from services.cbi_audit.evidence import (
    Artifact,
    AuditError,
    Quantity,
    Status,
    Tag,
    classify_function,
    subtract,
    unknown,
    weakest,
)
from services.cbi_audit.financial import (
    Contradiction,
    ContradictionClass,
    Holds,
    InvariantResult,
    Money,
    MoneyKind,
    attribution_invariant,
    capacity_invariant,
    pricing_invariant,
    runway_invariant,
)
from services.cbi_audit.ledger import (
    REQUIRED_RIVAL_CLASSES,
    Audit,
    ClaimRecord,
    EvalGate,
    GapClass,
    GapRecord,
    Rival,
    Severity,
    Tombstone,
    Verdict,
    merge_verdicts,
)
from services.cbi_audit.report import SECTIONS, render

__all__ = [
    "REQUIRED_RIVAL_CLASSES",
    "SECTIONS",
    "Artifact",
    "Audit",
    "AuditError",
    "ClaimRecord",
    "Contradiction",
    "ContradictionClass",
    "EvalGate",
    "GapClass",
    "GapRecord",
    "Holds",
    "InvariantResult",
    "Money",
    "MoneyKind",
    "Quantity",
    "Rival",
    "Severity",
    "Status",
    "Tag",
    "Tombstone",
    "Verdict",
    "attribution_invariant",
    "capacity_invariant",
    "classify_function",
    "merge_verdicts",
    "pricing_invariant",
    "render",
    "runway_invariant",
    "subtract",
    "unknown",
    "weakest",
]
