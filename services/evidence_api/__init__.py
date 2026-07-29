#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""HTTP surface for the evidence protocol.

The protocol was a command-line tool: to get a verdict you had to clone the
repository, install it and know the module path. That is not something you can
hand to someone who wants to check one claim against one artifact.

What this service exposes is deliberately the DETERMINISTIC half of the
protocol: does this artifact actually assert this number, is the claim
decomposed into something falsifiable, and what verdict follows. What it does
NOT expose is reproduction — running a stranger's command on the host over HTTP
is a different product with a different threat model, and pretending otherwise
would be the exact overclaim the protocol exists to refuse.
"""

from __future__ import annotations

__all__ = ["SERVICE_VERSION"]

SERVICE_VERSION = "evidence-api/2026.07.29"
