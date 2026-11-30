#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""Seven verticals over one core — the domain packs, as data that can be wrong.

The temptation with a list like this is to ship seven products. The core here is
already the whole loop — observation ledger, hypothesis registry, prediction
registry, discriminative selector, action gate, outcome capture — so a vertical
is not a system. It is a *binding*: which entities exist, which channels feed
them, which actions are permitted and how reversible each one is, which decision
metric moves, and what evidence is still missing.

Each pack therefore carries the three things that let it be refused:

* **`readiness`** — PASS only where the evidence bridge, the data and the pilot
  path all exist. Everything with an unresolved dependency is PASS_WITH_CAVEATS,
  and the dependency is named rather than hedged.
* **`prohibited_inferences`** — variables this domain may not infer at all. The
  hiring pack refuses more than the negotiation pack, and the refusal is
  enforced by the same `refuse_protected` used everywhere else.
* **`falsifier`** — the prospective test that would show the vertical does not
  work, stated before any pilot rather than after a disappointing one.

A pack whose actions are all irreversible cannot be shipped: the action gate
would have nothing it is allowed to recommend, and a vertical that can only
propose things a human must approve is a report, not a decision system. That is
checked at construction.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from services.cdi.model import CDIError, ObservationKind, Reversibility, refuse_protected


class Readiness(Enum):
    """What may be sold today, and what may only be scoped."""

    PASS = "PASS"
    PASS_WITH_CAVEATS = "PASS_WITH_CAVEATS"
    BLOCKED = "BLOCKED"


@dataclass(frozen=True)
class Action:
    """A permitted move in this domain, with how hard it is to undo."""

    name: str
    reversibility: Reversibility
    cost_note: str

    @property
    def self_serviceable(self) -> bool:
        return self.reversibility is Reversibility.REVERSIBLE


@dataclass(frozen=True)
class Vertical:
    """One domain binding over the shared core."""

    key: str
    title: str
    decision: str  # the single decision this vertical changes
    entities: tuple[str, ...]
    channels: tuple[ObservationKind, ...]
    latent_variables: tuple[str, ...]
    prohibited_inferences: tuple[str, ...]
    actions: tuple[Action, ...]
    decision_metric: str
    falsifier: str
    baseline: str
    readiness: Readiness
    unresolved: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.falsifier.strip():
            raise CDIError(
                f"UNFALSIFIABLE_VERTICAL: {self.key} states no test that would show it "
                "does not work; a vertical nobody can refute is a brochure"
            )
        if not self.baseline.strip():
            raise CDIError(
                f"NO_BASELINE: {self.key} names no simpler alternative to beat; without "
                "one, any result is unattributable to the architecture"
            )
        if not self.actions:
            raise CDIError(f"NO_ACTIONS: {self.key} can change nothing")
        if not any(a.self_serviceable for a in self.actions):
            raise CDIError(
                f"ALL_ACTIONS_IRREVERSIBLE: {self.key} has no reversible move, so the "
                "action gate could never recommend anything — that is a report, not a "
                "decision system"
            )
        if self.readiness is not Readiness.PASS and not self.unresolved:
            raise CDIError(
                f"CAVEAT_WITHOUT_CAUSE: {self.key} is not PASS but names no unresolved "
                "dependency; a caveat nobody can close is a mood"
            )
        if self.readiness is Readiness.PASS and self.unresolved:
            raise CDIError(
                f"PASS_WITH_OPEN_DEPENDENCIES: {self.key} claims PASS while naming "
                f"{len(self.unresolved)} unresolved dependencies"
            )
        # The domain's own latent vocabulary is checked against the same refusal
        # the runtime applies, so a pack cannot smuggle in a protected variable.
        for variable in self.latent_variables:
            refuse_protected(variable, f"vertical {self.key}")

    @property
    def sellable_today(self) -> bool:
        return self.readiness is not Readiness.BLOCKED


NEGOTIATION = Vertical(
    key="negotiation",
    title="Negotiation and next-best-question",
    decision="which single question or micro-move to make now",
    entities=("counterparty", "offer", "objection", "concession"),
    channels=(ObservationKind.STATEMENT, ObservationKind.ACTION, ObservationKind.ARTIFACT),
    latent_variables=(
        "reservation_value",
        "authority_scope",
        "time_pressure",
        "alternative_option",
    ),
    prohibited_inferences=("emotional_state", "personality_type", "honesty"),
    actions=(
        Action("ask the discriminating question", Reversibility.REVERSIBLE, "one turn"),
        Action("share a reference artifact", Reversibility.REVERSIBLE, "minutes"),
        Action("make a concession", Reversibility.COSTLY_TO_REVERSE, "anchors the range"),
        Action("walk away", Reversibility.IRREVERSIBLE, "ends the relationship"),
    ),
    decision_metric=(
        "share of turns after which at least one hypothesis is eliminated or strengthened, "
        "rather than all surviving unchanged"
    ),
    falsifier=(
        "the selected question eliminates a hypothesis no more often than the rep's own "
        "next question, over 20 prospectively logged turns"
    ),
    baseline="the rep's unaided next question, logged before the packet is opened",
    readiness=Readiness.PASS_WITH_CAVEATS,
    unresolved=(
        "transcript quality and recording policy",
        "an outcome ledger linking turns to deal states",
        "a blind reviewer for whether an answer actually discriminated",
    ),
)

DISCOVERY = Vertical(
    key="discovery",
    title="B2B discovery and qualification",
    decision="whether to spend the next expensive step on this opportunity",
    entities=("account", "stakeholder", "declared_pain", "next_step"),
    channels=(ObservationKind.STATEMENT, ObservationKind.ACTION, ObservationKind.SYSTEM_EVENT),
    latent_variables=("pain_reality", "urgency", "authority_structure", "procurement_constraint"),
    prohibited_inferences=("personality_type", "trustworthiness"),
    actions=(
        Action("ask the qualifying question", Reversibility.REVERSIBLE, "one turn"),
        Action("send a scoping document", Reversibility.REVERSIBLE, "an hour"),
        Action("book a technical workshop", Reversibility.COSTLY_TO_REVERSE, "days of two teams"),
        Action("disqualify the opportunity", Reversibility.COSTLY_TO_REVERSE, "hard to reopen"),
    ),
    decision_metric=(
        "share of opportunities advanced past discovery without a discriminated hypothesis "
        "among {real pain, polite interest, research-only, no authority, procurement-blocked}"
    ),
    falsifier=(
        "packets do not separate qualified from pseudo-qualified opportunities better than "
        "the team's existing notes, on a time-split of 40 past opportunities"
    ),
    baseline="LLM call summary plus the rep's stage judgement",
    readiness=Readiness.PASS_WITH_CAVEATS,
    unresolved=(
        "historical pipeline with recorded outcomes",
        "CRM stage names must never be used as ground truth",
        "discovery transcripts",
    ),
)

RETENTION = Vertical(
    key="retention",
    title="Retention and de-escalation",
    decision="which smallest reversible intervention to run now",
    entities=("account", "ticket", "incident", "renewal"),
    channels=(ObservationKind.STATEMENT, ObservationKind.SYSTEM_EVENT, ObservationKind.ARTIFACT),
    latent_variables=(
        "product_fit_gap",
        "stakeholder_turnover",
        "budget_freeze",
        "procurement_block",
    ),
    prohibited_inferences=("sentiment_score", "frustration_level", "personality_type"),
    actions=(
        Action("ask the diagnostic question", Reversibility.REVERSIBLE, "one message"),
        Action("schedule a technical review", Reversibility.REVERSIBLE, "an hour"),
        Action("escalate to an executive", Reversibility.COSTLY_TO_REVERSE, "spends credibility"),
        Action("offer a credit or discount", Reversibility.IRREVERSIBLE, "resets the price anchor"),
    ),
    decision_metric=(
        "share of escalations run without having discriminated between the competing "
        "risk explanations first"
    ),
    falsifier=(
        "the packet's risk explanation is right no more often than the CS playbook, "
        "measured against renewal outcomes on a time-split"
    ),
    baseline="the existing CS health-score playbook",
    readiness=Readiness.PASS_WITH_CAVEATS,
    unresolved=(
        "renewal outcomes are delayed by a quarter or more, so the feedback loop is slow",
        "usage telemetry linkage",
        "attribution between an intervention and a renewal is not identifiable without a "
        "hold-out that the customer will probably refuse",
    ),
)

COORDINATION = Vertical(
    key="coordination",
    title="Delegation and team coordination",
    decision="to whom, when and in what form to hand off a task",
    entities=("task", "actor", "dependency", "handoff"),
    channels=(ObservationKind.SYSTEM_EVENT, ObservationKind.STATEMENT, ObservationKind.ARTIFACT),
    latent_variables=("hidden_constraint", "assumed_ownership", "knowledge_gap", "load"),
    prohibited_inferences=("competence_rating", "motivation", "personality_type"),
    actions=(
        Action("ask the clarifying question", Reversibility.REVERSIBLE, "one message"),
        Action("attach an explicit acceptance criterion", Reversibility.REVERSIBLE, "minutes"),
        Action("reassign the task", Reversibility.COSTLY_TO_REVERSE, "signals distrust"),
        Action("change the plan", Reversibility.COSTLY_TO_REVERSE, "re-plans the sprint"),
    ),
    decision_metric="share of handoffs followed by rework, a blocker, or a reopen",
    falsifier=(
        "predicted handoff risk is no better than the manager's own call, over 30 "
        "prospectively logged handoffs"
    ),
    baseline="the manager's unaided judgement, logged before the packet",
    readiness=Readiness.PASS_WITH_CAVEATS,
    unresolved=(
        "much coordination happens verbally and never enters any system",
        "task outcome history with reopen and blocker counts",
        "authority rules for who may reassign",
    ),
)

COMMITTEE = Vertical(
    key="committee",
    title="Procurement and buying committee",
    decision="which artifact or question to put in front of which stakeholder now",
    entities=("account", "stakeholder", "review_gate", "objection"),
    channels=(ObservationKind.STATEMENT, ObservationKind.ARTIFACT, ObservationKind.SYSTEM_EVENT),
    latent_variables=("blocking_function", "internal_mandate", "risk_appetite", "review_sequence"),
    prohibited_inferences=("personality_type", "political_motive", "loyalty"),
    actions=(
        Action("ask who else must sign", Reversibility.REVERSIBLE, "one message"),
        Action("send the security questionnaire early", Reversibility.REVERSIBLE, "an hour"),
        Action("request an executive meeting", Reversibility.COSTLY_TO_REVERSE, "spends access"),
        Action("commit to a contractual term", Reversibility.IRREVERSIBLE, "binds the deal"),
    ),
    decision_metric=(
        "share of late losses attributable to an objection that was latent and visible "
        "earlier in the record"
    ),
    falsifier=(
        "the packet identifies the blocking function no earlier than the account plan, "
        "on a replay of 20 closed opportunities"
    ),
    baseline="the existing account plan and stakeholder map",
    readiness=Readiness.PASS_WITH_CAVEATS,
    unresolved=(
        "stakeholder evidence is sparse and most review traffic never reaches the seller",
        "role resolution across email and document systems",
        "enough closed committee cases to replay",
    ),
)

HIRING = Vertical(
    key="hiring",
    title="Structured interviewing and hiring debrief",
    decision="which evidence gap to close next, not whether to hire",
    entities=("candidate", "interview", "scorecard_item", "work_sample"),
    channels=(ObservationKind.STATEMENT, ObservationKind.ARTIFACT),
    latent_variables=("scope_fit", "evidence_sufficiency", "constraint_fit"),
    prohibited_inferences=(
        "any protected attribute",
        "personality_type",
        "culture_fit",
        "likability",
    ),
    actions=(
        Action("ask the clarifying question", Reversibility.REVERSIBLE, "one turn"),
        Action("assign a work sample", Reversibility.REVERSIBLE, "candidate's hours"),
        Action("advance to the next stage", Reversibility.COSTLY_TO_REVERSE, "panel time"),
        Action("reject the candidate", Reversibility.IRREVERSIBLE, "cannot be undone"),
    ),
    decision_metric=(
        "share of debriefs that distinguish 'insufficient evidence' from 'negative evidence'"
    ),
    falsifier=(
        "panels using the packet collapse to one narrative as often as panels without it, "
        "measured by whether a second explanation is recorded before the decision"
    ),
    baseline="the existing structured scorecard",
    readiness=Readiness.BLOCKED,
    unresolved=(
        "no legal review of protected-attribute handling for employment decisions (D7)",
        "the protected-attribute refusal matches variable NAMES, not meanings — insufficient "
        "where the decision is about a person's livelihood",
        "retention and deletion policy for candidate inferences",
        "no technical control prevents the packet being read as a ranking",
    ),
)

OPERATIONS = Vertical(
    key="operations",
    title="GTM and operations experimental design",
    decision="which single experiment to run next",
    entities=("workflow", "policy", "theory", "experiment"),
    channels=(ObservationKind.SYSTEM_EVENT, ObservationKind.ARTIFACT),
    latent_variables=("failure_mechanism", "policy_effect", "population_shift"),
    prohibited_inferences=("individual_performance", "personality_type"),
    actions=(
        Action("run the cheapest discriminating test", Reversibility.REVERSIBLE, "one cycle"),
        Action(
            "instrument an additional observable", Reversibility.REVERSIBLE, "engineering hours"
        ),
        Action("change the policy for a cohort", Reversibility.COSTLY_TO_REVERSE, "affects users"),
        Action("roll the change out fully", Reversibility.IRREVERSIBLE, "hard to unwind"),
    ),
    decision_metric=(
        "share of experiments that eliminate or support a named theory, versus those that "
        "return a number nobody's theory predicted differently"
    ),
    falsifier=(
        "selected experiments eliminate theories no more often than the PM's own choice, "
        "over 15 prospectively registered experiments"
    ),
    baseline="the PM's chosen next experiment, registered before the packet",
    readiness=Readiness.PASS,
    unresolved=(),
)

REGISTRY: tuple[Vertical, ...] = (
    NEGOTIATION,
    DISCOVERY,
    RETENTION,
    COORDINATION,
    COMMITTEE,
    HIRING,
    OPERATIONS,
)


def by_key(key: str) -> Vertical:
    for vertical in REGISTRY:
        if vertical.key == key:
            return vertical
    raise CDIError(f"NO_SUCH_VERTICAL: {key}")


def sellable() -> tuple[Vertical, ...]:
    """What may be offered today. Hiring is not on this list, deliberately."""
    return tuple(v for v in REGISTRY if v.sellable_today)


def launch_order() -> tuple[Vertical, ...]:
    """Fewest unresolved dependencies first; blocked verticals never lead.

    Ordering by ambition is how a roadmap starts with the vertical that cannot
    be evaluated. Ordering by open dependencies puts the falsifiable ones first,
    which is also the order in which they can be paid for.
    """
    return tuple(
        sorted(
            (v for v in REGISTRY if v.sellable_today),
            key=lambda v: (len(v.unresolved), v.key),
        )
    )


def shared_core() -> tuple[str, ...]:
    """The components every vertical reuses. Seven products would rebuild these."""
    return (
        "observation ledger (services/cdi/model.py::Observation)",
        "hypothesis registry (services/cdi/model.py::Hypothesis)",
        "prediction registry (services/cdi/registry.py::PredictionRegistry)",
        "discriminative selector (services/cdi/registry.py::select_question)",
        "action gate (services/cdi/policy.py::decide)",
        "outcome capture (services/cdi/registry.py::Outcome)",
        "calibration (services/cdi/registry.py::PredictionRegistry.scoreboard)",
        "decision packet and audit surface (services/cdi/packet.py::DecisionPacket)",
    )
