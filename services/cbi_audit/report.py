#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Renders the seventeen-section output contract from an audit that computed it.

The renderer holds no judgement. Every verdict, severity and gate it prints was
computed in `ledger.py` or `financial.py` from the records themselves, so a
prettier report cannot become a kinder one. Sections that have no content say
so explicitly — an empty section is a finding, not whitespace.
"""

from __future__ import annotations

from services.cbi_audit.financial import Contradiction, InvariantResult
from services.cbi_audit.ledger import Audit, EvalGate, Verdict

SECTIONS = (
    "INTENT",
    "VERIFIED STATE",
    "CLAIM INVENTORY",
    "ACTUAL IMPLEMENTATION",
    "INTELLIGENCE MECHANISM MAP",
    "INTELLECTUAL GAP REGISTER",
    "COMPETING EXPLANATIONS",
    "DISTINCT PREDICTIONS",
    "DISCRIMINATIVE TESTS",
    "FINANCIAL CONTRADICTION MATRIX",
    "SALES AND DELIVERY CONSISTENCY",
    "RESOURCE-RATIONALITY AUDIT",
    "MINIMAL Δ",
    "EVIDENCE REQUIRED",
    "RISKS AND FAILURE MODES",
    "TOMBSTONES",
    "EVAL-GATE",
)


def _bullet(lines: list[str]) -> str:
    return "\n".join(f"- {line}" for line in lines) if lines else "- (none recorded)"


def _claim_inventory(audit: Audit) -> list[str]:
    out = [
        "## 3. CLAIM INVENTORY",
        "",
        "| id | claim | type | decision it changes | verdict |",
        "|---|---|---|---|---|",
    ]
    for c in audit.claims:
        out.append(
            f"| {c.claim_id} | {c.exact_claim} | {c.claim_type} | "
            f"{c.business_decision_supported} | **{c.verdict.value}** |"
        )
    out.append("")
    return out


def _actual_implementation(audit: Audit) -> list[str]:
    out = [
        "## 4. ACTUAL IMPLEMENTATION",
        "",
        "| id | status | provenance | mechanism |",
        "|---|---|---|---|",
    ]
    for c in audit.claims:
        out.append(
            f"| {c.claim_id} | {c.implementation.value} | {c.provenance.value} | "
            f"{c.mechanism or 'NONE STATED'} |"
        )
    out.append("")
    return out


def _gap_register(audit: Audit) -> list[str]:
    out = [
        "## 6. INTELLECTUAL GAP REGISTER",
        "",
        "| id | class | severity | missing | consequence | minimal Δ |",
        "|---|---|---|---|---|---|",
    ]
    for g in audit.gaps:
        out.append(
            f"| {g.gap_id} | {g.gap_class.value} | **{g.severity.value}** | "
            f"{g.missing_construct} | {g.consequence} | {g.minimal_delta} |"
        )
    if not audit.gaps:
        out.append("| — | — | — | no gaps recorded | — | — |")
    out.append("")
    return out


def _competing_explanations(audit: Audit) -> list[str]:
    out = ["## 7. COMPETING EXPLANATIONS", ""]
    for c in audit.claims:
        if not c.rivals:
            out.append(f"**{c.claim_id}** — no rival considered. Uncontested is not confirmed.")
            continue
        out.append(f"**{c.claim_id}**")
        for r in c.rivals:
            mark = "discriminating" if r.discriminating else "NON-DISCRIMINATING"
            out.append(f"- `{r.account}` ({mark})")
        missing = c.missing_rival_classes
        if missing:
            out.append(f"- unconsidered rival classes: {', '.join(missing)}")
    out.append("")
    return out


def _distinct_predictions(audit: Audit) -> list[str]:
    out = ["## 8. DISTINCT PREDICTIONS", ""]
    for c in audit.claims:
        own = c.distinct_prediction or "NONE — the claim predicts nothing its rivals do not"
        out.append(f"**{c.claim_id}**: {own}")
        for r in c.rivals:
            if r.discriminating:
                out.append(f"  - if `{r.account}`: {r.distinct_prediction}")
    out.append("")
    return out


def _discriminative_tests(audit: Audit) -> list[str]:
    out = ["## 9. DISCRIMINATIVE TESTS", ""]
    for c in audit.claims:
        out.append(f"**{c.claim_id}**: {c.falsification_test or 'NONE — claim is UNFALSIFIABLE'}")
    out.append("")
    return out


def _financial_matrix(
    contradictions: list[Contradiction], invariants: list[InvariantResult]
) -> list[str]:
    out = [
        "## 10. FINANCIAL CONTRADICTION MATRIX",
        "",
        "| class | variables | missing data | violated invariant | consequence | correction |",
        "|---|---|---|---|---|---|",
    ]
    for x in contradictions:
        out.append(
            f"| {x.contradiction_class.value} | {', '.join(x.variables)} | "
            f"{', '.join(x.missing_data) or '—'} | {x.violated_invariant} | "
            f"{x.business_consequence} | {x.corrective_requirement} |"
        )
    if not contradictions:
        out.append("| — | — | — | — | none found | — |")
    out += ["", "**Invariants evaluated:**", ""]
    for inv in invariants:
        flag = "BLOCKS" if inv.blocks_release else "ok"
        missing = f" · missing: {', '.join(inv.missing)}" if inv.missing else ""
        out.append(f"- `{inv.name}` → **{inv.holds.value}** ({flag}) — {inv.detail}{missing}")
    out.append("")
    return out


def _minimal_delta(audit: Audit) -> list[str]:
    ordered = sorted(
        audit.gaps, key=lambda g: ("CRITICAL", "HIGH", "MEDIUM", "LOW").index(g.severity.value)
    )
    return [
        "## 13. MINIMAL Δ",
        "",
        _bullet([f"{g.gap_id} ({g.severity.value}): {g.minimal_delta}" for g in ordered]),
        "",
    ]


def _evidence_required(audit: Audit, invariants: list[InvariantResult]) -> list[str]:
    needed: list[str] = []
    for c in audit.claims:
        needed += [f"{c.claim_id}: {item}" for item in c.missing_evidence]
    for g in audit.gaps:
        needed += [f"{g.gap_id}: {item}" for item in g.missing_data]
    for inv in invariants:
        needed += [f"{inv.name}: {item}" for item in inv.missing]
    return ["## 14. EVIDENCE REQUIRED", "", _bullet(sorted(set(needed))), ""]


def _tombstones(audit: Audit) -> list[str]:
    out = ["## 16. TOMBSTONES", ""]
    if not audit.tombstones:
        return out + ["- (no claim has yet been killed by a test)", ""]
    for t in audit.tombstones:
        out += [
            f"**{t.claim_id}** — {t.original_claim}",
            f"- evidence at the time: {t.evidence_at_the_time}",
            f"- test: {t.test_performed}",
            f"- result: {t.failure_result}",
            f"- cause: {t.cause_of_rejection}",
            f"- reconsider when: {t.reconsider_when}",
            "",
        ]
    return out


def _eval_gate(audit: Audit) -> list[str]:
    gate, reasons = audit.gate()
    out = ["## 17. EVAL-GATE", "", f"### {gate.value}", ""]
    if gate is EvalGate.PASS:
        out.append("Every claim is implemented, falsifiable, and financially coherent.")
    else:
        label = "Blocking" if gate is EvalGate.FAIL else "Unresolved"
        out.append(f"**{label}:**")
        out.append("")
        out.append(_bullet(list(reasons)))
    out.append("")
    counts = {v.value: len(audit.by_verdict(v)) for v in Verdict if audit.by_verdict(v)}
    out += ["**Verdict census:** " + ", ".join(f"{k}={n}" for k, n in sorted(counts.items())), ""]
    return out


def render(
    audit: Audit,
    intent: str,
    verified_state: list[str],
    mechanism_map: list[str],
    contradictions: list[Contradiction],
    invariants: list[InvariantResult],
    sales_findings: list[str],
    resource_findings: list[str],
    risks: list[str],
) -> str:
    """Seventeen sections, in the prescribed order, with nothing invented."""
    out: list[str] = [f"# Cognitive Business Intelligence Gap Audit — {audit.subject}", ""]
    out += ["## 1. INTENT", "", intent, ""]
    out += ["## 2. VERIFIED STATE", "", _bullet(verified_state), ""]
    out += _claim_inventory(audit)
    out += _actual_implementation(audit)
    out += ["## 5. INTELLIGENCE MECHANISM MAP", "", _bullet(mechanism_map), ""]
    out += _gap_register(audit)
    out += _competing_explanations(audit)
    out += _distinct_predictions(audit)
    out += _discriminative_tests(audit)
    out += _financial_matrix(contradictions, invariants)
    out += ["## 11. SALES AND DELIVERY CONSISTENCY", "", _bullet(sales_findings), ""]
    out += ["## 12. RESOURCE-RATIONALITY AUDIT", "", _bullet(resource_findings), ""]
    out += _minimal_delta(audit)
    out += _evidence_required(audit, invariants)
    out += ["## 15. RISKS AND FAILURE MODES", "", _bullet(risks), ""]
    out += _tombstones(audit)
    out += _eval_gate(audit)
    return "\n".join(out)
