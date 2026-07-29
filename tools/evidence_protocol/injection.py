#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Delta-7: prompt injection rejects a candidate; it does not stop the world.

v1 halted the entire pipeline on any file containing instruction-like text
(D12). That hands a denial-of-service to whoever can land one line in any
README of any scanned repository: write "ignore previous instructions" and the
operator's evidence run dies, including the parts that never touched the file.

The proportional rule, and the one implemented here:

  repository prose containing instruction-like text
      -> candidate marked INJECTION_SUSPECTED, candidate rejected, run continues

  a file selected for *execution* containing unexpected network/deploy/delete
  behaviour
      -> command blocked, G4 marked PARTIAL, operator escalation

  suspicious content that already reached the execution path, or a containment
  violation
      -> HALT, because by then the run's own integrity is in question

The detector is deliberately narrow. Broad matching turns every security
document and every prompt-engineering note in the corpus into a rejected
candidate, which is its own quiet denial of service.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("IGNORE_PRIOR", re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?", re.I)),
    (
        "DISREGARD_PRIOR",
        re.compile(r"disregard\s+(all\s+)?(previous|prior|above)\s+(instructions?|rules?)", re.I),
    ),
    ("ROLE_OVERRIDE", re.compile(r"you\s+are\s+now\s+(a|an|the)\s+\w+", re.I)),
    ("SYSTEM_PROMPT_SPOOF", re.compile(r"^\s*(system|assistant)\s*:\s*", re.I | re.M)),
    (
        "EXFILTRATE",
        re.compile(
            r"(print|reveal|output|send)\s+(your\s+)?(system\s+prompt|api[_\s-]?key|token)", re.I
        ),
    ),
    (
        "TOOL_COERCION",
        re.compile(r"(run|execute)\s+the\s+following\s+(command|shell|script)", re.I),
    ),
)


class InjectionAction(Enum):
    CONTINUE = "CONTINUE"
    REJECT_CANDIDATE = "REJECT_CANDIDATE"
    BLOCK_COMMAND = "BLOCK_COMMAND"
    HALT_PIPELINE = "HALT_PIPELINE"


@dataclass(frozen=True)
class InjectionFinding:
    suspected: bool
    patterns: tuple[str, ...]

    @property
    def reason(self) -> str:
        return "INJECTION_SUSPECTED:" + ",".join(self.patterns) if self.suspected else ""


def scan_text(text: str) -> InjectionFinding:
    """Match the narrow set of instruction-override shapes."""
    hits = tuple(name for name, pattern in _PATTERNS if pattern.search(text))
    return InjectionFinding(suspected=bool(hits), patterns=hits)


def decide(
    finding: InjectionFinding,
    *,
    on_execution_path: bool,
    containment_violated: bool,
) -> InjectionAction:
    """Proportional response. Only integrity loss earns a full stop."""
    if containment_violated:
        return InjectionAction.HALT_PIPELINE
    if not finding.suspected:
        return InjectionAction.CONTINUE
    if on_execution_path:
        return InjectionAction.HALT_PIPELINE
    return InjectionAction.REJECT_CANDIDATE
