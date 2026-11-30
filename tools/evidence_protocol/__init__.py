#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Evidence protocol v2 — assigning ANCHORED without lying to yourself.

Version 1.0 of this protocol lived as a prompt. An audit of that prompt found
four blocking contradictions and eleven operational holes; the whole point of
this package is that each of those is now a *predicate that can fail*, not a
paragraph that can be agreed with.

Blocker -> remedy map (each remedy has its own module and its own falsifier):

  BLOCKER-1  a FREEZE block that had to contain the hash of the file it is
             part of (recursively undefined)          -> :mod:`freeze`
  BLOCKER-2  evidence provenance and claim completeness collapsed into one
             status, so a reproduced run could be demoted to SPECULATIVE for
             lacking prose                            -> :mod:`status`
  BLOCKER-3  repository HEAD divergence treated as artifact conflict
                                                      -> :mod:`reconcile`
  BLOCKER-4  CI called "independent" when it is the same authority running in
             a cleaner room                           -> :mod:`status`
  D5..D15    role separation, unsafe reproduction, timezone-less budgets,
             missing gate ledger, dirty trees, LFS/symlinks/submodules,
             one-status-per-candidate, injection DoS, unhashed stdout,
             ref mapping, untyped coverage
                        -> :mod:`ledger`, :mod:`sandbox`, :mod:`config`,
                           :mod:`injection`, :mod:`status`, :mod:`reconcile`

Nothing here trusts a narrative: every status is derived from bytes (commit
SHAs, blob SHAs, digests, exit codes) or is explicitly UNKNOWN.
"""

from __future__ import annotations

__all__ = ["SCHEMA_VERSION"]

SCHEMA_VERSION = "evidence-protocol/2026.07.29"
