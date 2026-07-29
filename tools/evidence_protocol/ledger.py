#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Delta-6: a gate ledger, because "no gate was skipped" needs an artifact.

v1 declared ten gates and shipped a report that mentioned none of them. A claim
about process with no record of the process is exactly the shape of defect this
whole protocol exists to catch (D8). Worse, one runtime played SCANNER,
EXTRACTOR, CRITIC and AUDITOR in sequence, so role separation was a naming
convention (D5).

This ledger makes the sequence *mechanically* checkable:

  * gates must be recorded in order — recording G5 before G3 raises;
  * a gate may be recorded once — a second write raises;
  * :meth:`GateLedger.assert_complete` refuses a report whose ledger has holes,
    so a truncated run cannot render a freeze block;
  * every row carries the digest of the evidence it produced, so the ledger is
    a chain of artifacts rather than a list of adjectives;
  * every row carries the ``role`` that produced it. One runtime playing four
    roles is still one runtime — the ledger states that plainly (D5) instead of
    implying separation that does not exist.

Time comes from an injected clock, so the ledger is deterministic under test
and honest in production.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

GATE_SEQUENCE: tuple[tuple[str, str], ...] = (
    ("G0", "Input contract resolved"),
    ("G1", "Repository manifest built"),
    ("G2", "Local/remote reconciliation"),
    ("G3", "Candidate extraction"),
    ("G4", "Reproduction"),
    ("G5", "Claim boundary assessment"),
    ("G6", "Exclusion filter"),
    ("G7", "Ranking"),
    ("G8", "Freeze"),
    ("G9", "Budget verification"),
)
_GATE_INDEX = {gate: index for index, (gate, _) in enumerate(GATE_SEQUENCE)}
GATE_TITLES = dict(GATE_SEQUENCE)


class GateStatus(Enum):
    PASS = "PASS"
    PASS_WITH_CONFLICTS = "PASS_WITH_CONFLICTS"
    PARTIAL = "PARTIAL"
    FAIL = "FAIL"
    HALT = "HALT"


class Role(Enum):
    SCANNER = "SCANNER"
    EXTRACTOR = "EXTRACTOR"
    CRITIC = "CRITIC"
    AUDITOR = "AUDITOR"


class LedgerError(RuntimeError):
    """Raised when the ledger is asked to lie about the gate sequence."""


@dataclass(frozen=True)
class GateRecord:
    gate: str
    status: GateStatus
    started_at: str
    finished_at: str
    evidence: str
    blocker: str
    role: Role


class GateLedger:
    """Append-only, ordered, gap-intolerant."""

    def __init__(self, clock: Callable[[], str], *, single_runtime: bool = True) -> None:
        self._clock = clock
        self._records: list[GateRecord] = []
        self._single_runtime = single_runtime

    @property
    def records(self) -> tuple[GateRecord, ...]:
        return tuple(self._records)

    def record(
        self,
        gate: str,
        status: GateStatus,
        *,
        evidence: str,
        role: Role,
        blocker: str = "",
        started_at: str | None = None,
    ) -> GateRecord:
        if gate not in _GATE_INDEX:
            raise LedgerError(f"UNKNOWN_GATE: {gate}")
        expected_index = len(self._records)
        if _GATE_INDEX[gate] != expected_index:
            expected_gate = (
                GATE_SEQUENCE[expected_index][0] if expected_index < len(GATE_SEQUENCE) else "<end>"
            )
            raise LedgerError(f"GATE_OUT_OF_ORDER: got {gate}, expected {expected_gate}")
        record = GateRecord(
            gate=gate,
            status=status,
            started_at=started_at or self._clock(),
            finished_at=self._clock(),
            evidence=evidence,
            blocker=blocker,
            role=role,
        )
        self._records.append(record)
        return record

    def halted(self) -> bool:
        return any(record.status is GateStatus.HALT for record in self._records)

    def complete(self) -> bool:
        return len(self._records) == len(GATE_SEQUENCE)

    def missing(self) -> tuple[str, ...]:
        recorded = {record.gate for record in self._records}
        return tuple(gate for gate, _ in GATE_SEQUENCE if gate not in recorded)

    def assert_complete(self) -> None:
        if not self.complete():
            raise LedgerError(f"GATE_LEDGER_INCOMPLETE: missing {','.join(self.missing())}")

    def render_markdown(self) -> str:
        lines = [
            "## GATE LEDGER",
            "",
            "| gate | title | status | started_at | finished_at | role | evidence | blocker |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for record in self._records:
            lines.append(
                f"| {record.gate} | {GATE_TITLES[record.gate]} | {record.status.value} | "
                f"{record.started_at} | {record.finished_at} | {record.role.value} | "
                f"{record.evidence or '—'} | {record.blocker or '—'} |"
            )
        for gate in self.missing():
            lines.append(f"| {gate} | {GATE_TITLES[gate]} | NOT_REACHED | — | — | — | — | — |")
        if self._single_runtime:
            lines += [
                "",
                "> Role separation is **declarative**: one runtime produced every row above.",
                "> This is execution isolation, not independent replication — the residual",
                "> caveat named in the v1 audit and deliberately not papered over.",
            ]
        return "\n".join(lines) + "\n"
