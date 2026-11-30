#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Making claim completeness a measurement instead of a spelling check.

v2.0 called a claim COMPLETE when three strings were non-empty. Measured
against that rule, ``mechanism="x"``, ``fail_mode="y"``, one metric came back
COMPLETE — the exact shape-over-substance defect this project has already been
told off for once: a check that compares names is not a check.

Completeness now requires two things that can be *resolved*, and therefore can
fail:

  mechanism_ref   a repository path that exists, or a ``python -m <module>`` /
                  ``python <script>`` whose target exists. Prose stays in
                  ``mechanism`` for the reader; the reference is what is
                  checked.
  falsifier       a pytest node id that ``--collect-only`` actually collects.
                  A fail-mode sentence nobody can run is a wish; the repository
                  already enforces this shape for its own claims
                  (``scripts/ci/check_falsifier_nodes.py``,
                  ``geosync/proof/audit.py``), and this reuses it.

Resolution is deliberately COLLECT-only, never run: whether the falsifier
*passes* is an evidence question and belongs to the provenance axis. Whether it
*exists and can fire* is a completeness question and belongs here. Keeping the
two apart is the whole point of Delta-2.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

_COLLECT_TIMEOUT_SECONDS = 180


class Resolution(Enum):
    RESOLVED = "RESOLVED"
    DANGLING = "DANGLING"
    NOT_DECLARED = "NOT_DECLARED"
    UNRESOLVABLE = "UNRESOLVABLE"


@dataclass(frozen=True)
class FalsifierResolution:
    """What resolving a claim's falsifier and mechanism reference established."""

    falsifier_id: str | None
    falsifier: Resolution
    mechanism_ref: str | None
    mechanism: Resolution
    detail: str = ""

    @property
    def complete(self) -> bool:
        return self.falsifier is Resolution.RESOLVED and self.mechanism is Resolution.RESOLVED


def resolve_mechanism(root: Path, ref: str | None) -> tuple[Resolution, str]:
    """A mechanism reference must point at something that exists on disk."""
    if not ref or not ref.strip():
        return Resolution.NOT_DECLARED, "no mechanism_ref declared"
    text = ref.strip()
    if text.startswith("python -m "):
        module = text[len("python -m ") :].split()[0]
        candidate = root / (module.replace(".", "/") + ".py")
        package = root / module.replace(".", "/") / "__init__.py"
        if candidate.is_file() or package.is_file():
            return Resolution.RESOLVED, f"module {module}"
        return Resolution.DANGLING, f"module {module} has no file in the tree"
    if text.startswith("python "):
        script = text[len("python ") :].split()[0]
        if (root / script).is_file():
            return Resolution.RESOLVED, f"script {script}"
        return Resolution.DANGLING, f"script {script} not found"
    target = root / text
    if target.exists():
        return Resolution.RESOLVED, f"path {text}"
    return Resolution.DANGLING, f"path {text} not found"


def resolve_falsifier(root: Path, node_id: str | None) -> tuple[Resolution, str]:
    """Collect the node. Collected means it can fire; it does not mean it passes."""
    if not node_id or not node_id.strip():
        return Resolution.NOT_DECLARED, "no falsifier declared"
    node = node_id.strip()
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        completed = subprocess.run(
            # No extra -q: this repository's pytest.ini already passes one, and a
            # second collapses collection output to a bare count with no node ids.
            # No reliance on the return code either — addopts carries
            # --continue-on-collection-errors, so a missing node still exits 0.
            # Measured on this repo, 2026-07-29; the parse below keys on the
            # node id appearing in the collected output.
            [sys.executable, "-m", "pytest", "--collect-only", "--no-header", node],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=_COLLECT_TIMEOUT_SECONDS,
            check=False,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return Resolution.UNRESOLVABLE, f"collect failed: {type(exc).__name__}"
    blob = completed.stdout + completed.stderr
    if "not found:" in blob or "no match in any of" in blob:
        return Resolution.DANGLING, "pytest could not resolve the node id"
    # Collection output has two shapes depending on the TARGET's own config:
    # quiet mode prints node ids plus "1 test collected in 0.1s"; default mode
    # prints "collected 1 item" and a tree of <Function …>. Both were measured
    # on 2026-07-29 — keying on only one made every real node in the other
    # environment read as DANGLING. The return code is not a signal either:
    # this repository's addopts carry --continue-on-collection-errors, so a
    # missing node still exits 0.
    for pattern in (r"(\d+)\s+tests?\s+collected", r"collected\s+(\d+)\s+items?"):
        match = re.search(pattern, blob)
        if match:
            count = int(match.group(1))
            if count >= 1:
                return Resolution.RESOLVED, f"collected {count} node(s)"
            return Resolution.DANGLING, "collect-only returned no node"
    # No count line at all: pytest did not get far enough to collect anything.
    # (Both output shapes carry a count, so there is no third form to sniff for
    # here — a line-shape fallback would be unreachable code pretending to be a
    # safety net.)
    if completed.returncode not in (0, 5):
        return Resolution.UNRESOLVABLE, f"collector exited {completed.returncode}"
    return Resolution.DANGLING, "collect-only returned no node"


def resolve(
    root: Path, *, falsifier_id: str | None, mechanism_ref: str | None
) -> FalsifierResolution:
    falsifier, falsifier_detail = resolve_falsifier(root, falsifier_id)
    mechanism, mechanism_detail = resolve_mechanism(root, mechanism_ref)
    return FalsifierResolution(
        falsifier_id=falsifier_id,
        falsifier=falsifier,
        mechanism_ref=mechanism_ref,
        mechanism=mechanism,
        detail="; ".join(part for part in (falsifier_detail, mechanism_detail) if part),
    )
