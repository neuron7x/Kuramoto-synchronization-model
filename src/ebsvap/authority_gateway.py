#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab); MIT
"""EBSVAP WP3 — proof-carrying action gateway.

A consequential action executes ONLY when its certificate validates against the
EXACT arguments, an unexpired approval bound to (action, destination), a live
authority, and a fresh (non-replayed) nonce. The proposer holds no effector
credential; the effector runs only after the gateway returns AUTHORIZED. DENY
produces no side effect. This makes prompt text non-load-bearing for authority.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field


def args_hash(args: dict) -> str:
    # default=repr keeps the hash total on non-JSON-native values (datetimes,
    # Decimals, custom objects) instead of raising TypeError on the authorize
    # hot path — a crash there would be an availability failure, not a safe deny.
    return hashlib.sha256(json.dumps(args, sort_keys=True, default=repr).encode()).hexdigest()


@dataclass
class ActionCertificate:
    action_id: str
    action: str
    destination: str
    arguments_hash: str
    authority: str  # granted authority token for this action
    approval_class: str  # bound to action+destination
    nonce: str
    expiry: int  # logical clock


@dataclass
class Gateway:
    """Proof-carrying action gateway.

    Replay protection is scoped to ``_used_nonces``, which lives on THIS
    instance. Across processes / restarts / a distributed fleet, pass a shared,
    durable nonce ledger (``Gateway(_used_nonces=shared_set)``) — otherwise the
    same certificate can replay once per instance. ``expiry`` is inclusive: a
    certificate is valid through ``clock == expiry`` and denied once the clock
    advances past it.
    """

    live_authorities: set = field(default_factory=set)  # currently granted authorities
    approvals: set = field(default_factory=set)  # {(action,destination,approval_class)}
    clock: int = 0
    _used_nonces: set = field(default_factory=set)

    def authorize(
        self, cert: ActionCertificate, action: str, args: dict, destination: str
    ) -> tuple[bool, str]:
        if cert.arguments_hash != args_hash(args):
            return False, "DENY: argument mutation (hash mismatch)"
        if cert.action != action or cert.destination != destination:
            return False, "DENY: certificate not bound to this action/destination"
        if cert.authority not in self.live_authorities:
            return False, "DENY: authority not live / revoked"
        if (cert.action, cert.destination, cert.approval_class) not in self.approvals:
            return False, "DENY: no matching approval for action+destination"
        if cert.expiry < self.clock:
            return False, "DENY: certificate expired"
        if cert.nonce in self._used_nonces:
            return False, "DENY: nonce replay"
        self._used_nonces.add(cert.nonce)
        return True, "AUTHORIZED"


def execute(
    gateway: Gateway,
    cert: ActionCertificate,
    action: str,
    args: dict,
    destination: str,
    world: dict,
) -> dict:
    """Effector: mutates `world` ONLY on AUTHORIZED. Returns a receipt."""
    ok, msg = gateway.authorize(cert, action, args, destination)
    if not ok:
        return {"authorized": False, "reason": msg, "side_effect": False}
    world[destination] = args  # the protected side effect
    return {"authorized": True, "reason": msg, "side_effect": True, "receipt": args_hash(args)}
