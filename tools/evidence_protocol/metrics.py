#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Binding a claimed number to the artifact that is supposed to carry it.

v2.0 searched the artifact for the digits of the claimed value. An adversarial
run against that rule (2026-07-29) showed it accepts every one of these as
evidence for ``tests_run == 257``::

    {"tests_failed": 257, "tests_run": 3}     # the artifact says the opposite
    {"files": 257}                            # a different quantity entirely
    "We ran the suite. It has 257 tests."     # prose, unattributed

A token search proves the digits occur somewhere. It does not prove the
artifact *asserts the claim*, which is the only thing that could anchor it.

What this module does instead:

  structured   the artifact parses as JSON and the metric's name (or explicit
               dotted pointer) resolves to a value equal to the claim
  adjacent     a text artifact carries name and value on the SAME line, with
               the value as a standalone numeric token
  contradicted the name resolves, and the artifact says something else — this
               is stronger than absence: the artifact refutes the claim
  absent       neither resolution succeeds

Numeric tokens embedded in timestamps, hashes and version strings are rejected
by construction: ``2026-07-29T12:57`` never supplies ``57``, ``aa257bb`` never
supplies ``257``. That was the second half of the same false-anchor.

Float comparison uses an explicit relative tolerance rather than ``==``; the
tolerance is a named constant and appears in the reason string, because a
comparison whose tolerance is invisible is a comparison nobody can audit.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from enum import Enum
from typing import Any

REL_TOL = 1e-9

# A numeric token is standalone only if it is not glued to another digit, a
# hex-ish neighbour, or the separators that make up dates, times and versions.
_LEFT_GUARD = r"(?<![0-9A-Za-z.:\-/])"
_RIGHT_GUARD = r"(?![0-9A-Za-z.:\-/])"


class MetricLocation(Enum):
    STRUCTURED = "STRUCTURED"
    ADJACENT = "ADJACENT"
    CONTRADICTED = "CONTRADICTED"
    ABSENT = "ABSENT"


@dataclass(frozen=True)
class MetricFinding:
    name: str
    location: MetricLocation
    observed: float | None = None
    detail: str = ""

    @property
    def supports(self) -> bool:
        return self.location in (MetricLocation.STRUCTURED, MetricLocation.ADJACENT)


def _close(observed: float, claimed: float) -> bool:
    return math.isclose(observed, claimed, rel_tol=REL_TOL, abs_tol=0.0)


def _walk(payload: Any, key: str) -> list[float]:
    """Every numeric value reachable under ``key`` anywhere in the document."""
    found: list[float] = []
    if isinstance(payload, dict):
        for item_key, value in payload.items():
            if item_key == key and isinstance(value, (int, float)) and not isinstance(value, bool):
                found.append(float(value))
            found.extend(_walk(value, key))
    elif isinstance(payload, list):
        for item in payload:
            found.extend(_walk(item, key))
    return found


def _pointer(payload: Any, path: str) -> list[float]:
    """Resolve a dotted pointer such as ``coverage.branch.percent``."""
    current: Any = payload
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return []
    if isinstance(current, (int, float)) and not isinstance(current, bool):
        return [float(current)]
    return []


def locate_in_json(
    text: str, name: str, value: float, *, pointer: str | None = None
) -> MetricFinding | None:
    """Structured resolution. Returns None when the artifact is not JSON."""
    try:
        payload = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return None
    observed = _pointer(payload, pointer) if pointer else _walk(payload, name)
    if not observed:
        return MetricFinding(name, MetricLocation.ABSENT, None, "key not present in document")
    if any(_close(candidate, value) for candidate in observed):
        return MetricFinding(name, MetricLocation.STRUCTURED, value, f"key '{pointer or name}'")
    return MetricFinding(
        name,
        MetricLocation.CONTRADICTED,
        observed[0],
        f"artifact says {observed[0]!r} where the claim says {value!r} (rel_tol={REL_TOL})",
    )


def _numeric_shapes(value: float) -> list[str]:
    shapes = {repr(value)}
    if float(value).is_integer():
        shapes.add(str(int(value)))
    return sorted(shapes)


def locate_in_text(text: str, name: str, value: float) -> MetricFinding:
    """Adjacency: the metric's name and its value on one line, value standalone."""
    # `re.escape` leaves `_` untouched, so build the separator class explicitly:
    # a metric named tests_run must also match "tests run" and "tests-run".
    name_pattern = re.compile(
        r"[_\s\-]+".join(re.escape(part) for part in name.split("_") if part), re.IGNORECASE
    )
    value_patterns = [
        re.compile(_LEFT_GUARD + re.escape(shape) + _RIGHT_GUARD)
        for shape in _numeric_shapes(value)
    ]
    standalone = re.compile(_LEFT_GUARD + r"-?\d+(?:\.\d+)?" + _RIGHT_GUARD)
    contradiction: MetricFinding | None = None
    for line in text.splitlines():
        if not name_pattern.search(line):
            continue
        if any(pattern.search(line) for pattern in value_patterns):
            return MetricFinding(name, MetricLocation.ADJACENT, value, "name and value on one line")
        others = [float(token) for token in standalone.findall(line)]
        if others and contradiction is None:
            # The line names the metric and carries a number that is not the
            # claimed one. Attribution is weaker than JSON, so this is reported
            # as a contradiction only when no supporting line exists anywhere.
            contradiction = MetricFinding(
                name,
                MetricLocation.CONTRADICTED,
                others[0],
                f"line naming '{name}' carries {others[0]!r}, claim says {value!r}",
            )
    if contradiction is not None:
        return contradiction
    return MetricFinding(name, MetricLocation.ABSENT, None, "no line carries both name and value")


def locate(text: str, name: str, value: float, *, pointer: str | None = None) -> MetricFinding:
    """Structured first, adjacency second. Contradiction is never downgraded.

    An explicit ``pointer`` is an instruction about WHERE the number lives. If
    it does not resolve, falling back to a text scan would quietly answer a
    different question than the one that was asked, so it does not.
    """
    structured = locate_in_json(text, name, value, pointer=pointer)
    if structured is not None and structured.location is not MetricLocation.ABSENT:
        return structured
    if structured is not None and pointer is not None:
        return structured
    textual = locate_in_text(text, name, value)
    if textual.supports:
        return textual
    if structured is not None:
        return structured
    return textual
