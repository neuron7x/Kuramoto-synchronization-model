#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""The action gate: abstention is the default and each escalation is earned.

These tests are the commercial contract in executable form. A buyer's real
question is not "is the model clever" — it is "under what conditions does this
thing shut up". Answered here, with the conditions.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from services.cdi.model import (
    CDIError,
    Confidence,
    Hypothesis,
    Reversibility,
)
from services.cdi.packet import DecisionPacket, Recommendation
from services.cdi.policy import Mode, build_packet, contradictions, decide
from services.cdi.registry import Prediction, Question

T0 = datetime(2026, 7, 29, 12, 0, tzinfo=timezone.utc)


def _hypothesis(
    hid: str,
    claim: str = "blocked on procurement",
    *,
    confidence: Confidence = Confidence.SPECULATIVE,
) -> Hypothesis:
    return Hypothesis(
        id=hid,
        claim=claim,
        latent=(),
        failure_conditions=("an order arrives with no procurement contact",),
        confidence=confidence,
    )


def _prediction(pid: str, hid: str, statement: str) -> Prediction:
    return Prediction(
        id=pid,
        hypothesis_id=hid,
        statement=statement,
        observable="calendar invite attendee list",
        window_closes_at=T0 + timedelta(days=7),
        registered_at=T0,
    )


def _recommendation(
    reversibility: Reversibility = Reversibility.REVERSIBLE,
) -> Recommendation:
    return Recommendation(
        action="send the security questionnaire pre-filled to the procurement contact",
        rationale_hypothesis_ids=("H1",),
        reversibility=reversibility,
        expected_benefit="removes the step the buyer said they were waiting on",
        failure_cost="one wasted email; no commitment implied",
        stop_conditions=("no reply within 5 working days", "buyer asks to pause"),
    )


class TestAbstention:
    def test_everything_refuted_means_abstain(self) -> None:
        h = _hypothesis("H1")
        h.tombstone("the order arrived direct, with no procurement involvement")
        assert decide([h], [], []).mode is Mode.ABSTAIN

    def test_no_actionable_survivor_means_abstain_even_with_predictions(self) -> None:
        a, b = _hypothesis("H1"), _hypothesis("H2", "blocked on budget")
        preds = [
            _prediction("P1", "H1", "the deal slips a quarter"),
            _prediction("P2", "H2", "the deal slips a quarter"),
        ]
        decision = decide([a, b], preds, [])
        assert decision.mode is Mode.ABSTAIN
        assert "predicts anything its rivals do not" in decision.reason

    def test_two_actionable_survivors_with_no_separating_question_is_a_reported_deadlock(
        self,
    ) -> None:
        a, b = _hypothesis("H1"), _hypothesis("H2", "blocked on budget")
        preds = [
            _prediction("P1", "H1", "procurement joins the next call"),
            _prediction("P2", "H2", "finance asks for a discount"),
        ]
        decision = decide([a, b], preds, [])
        assert decision.mode is Mode.ABSTAIN
        assert "deadlock" in decision.reason

    def test_an_actionable_hypothesis_with_no_proposed_action_abstains(self) -> None:
        a = _hypothesis("H1")
        decision = decide([a], [_prediction("P1", "H1", "procurement joins")], [])
        assert decision.mode is Mode.ABSTAIN
        assert "no bounded action was proposed" in decision.reason


class TestAskingBeforeActing:
    def test_a_discriminating_question_is_preferred_over_acting(self) -> None:
        a, b = _hypothesis("H1"), _hypothesis("H2", "blocked on budget")
        preds = [
            _prediction("P1", "H1", "procurement joins the next call"),
            _prediction("P2", "H2", "finance asks for a discount"),
        ]
        q = Question(id="Q1", text="who signs this off?", splits=("H1", "H2"), burden=1)
        decision = decide([a, b], preds, [q], _recommendation())
        assert decision.mode is Mode.ASK
        assert decision.question is q
        assert decision.recommendation is None

    def test_asking_does_not_authorize_execution(self) -> None:
        a, b = _hypothesis("H1"), _hypothesis("H2", "x")
        q = Question(id="Q1", text="who signs?", splits=("H1", "H2"), burden=1)
        assert decide([a, b], [], [q]).execute_allowed is False


class TestRecommending:
    def test_one_actionable_survivor_with_a_bounded_action_is_recommended(self) -> None:
        a = _hypothesis("H1", confidence=Confidence.EXTRAPOLATED)
        decision = decide(
            [a], [_prediction("P1", "H1", "procurement joins")], [], _recommendation()
        )
        assert decision.mode is Mode.RECOMMEND
        assert decision.execute_allowed is True

    def test_an_irreversible_action_is_never_execute_allowed(self) -> None:
        a = _hypothesis("H1", confidence=Confidence.ANCHORED)
        decision = decide(
            [a],
            [_prediction("P1", "H1", "procurement joins")],
            [],
            _recommendation(Reversibility.IRREVERSIBLE),
        )
        assert decision.mode is Mode.RECOMMEND
        assert decision.execute_allowed is False
        assert decision.recommendation is not None
        assert decision.recommendation.requires_approval is True

    def test_an_irreversible_action_on_a_speculative_hypothesis_is_refused_outright(
        self,
    ) -> None:
        a = _hypothesis("H1")  # default confidence is SPECULATIVE
        decision = decide(
            [a],
            [_prediction("P1", "H1", "procurement joins")],
            [],
            _recommendation(Reversibility.IRREVERSIBLE),
        )
        assert decision.mode is Mode.ABSTAIN
        assert "SPECULATIVE" in decision.reason


class TestContradictions:
    def test_the_same_observation_read_two_ways_is_reported_not_resolved(self) -> None:
        a, b = _hypothesis("H1"), _hypothesis("H2", "blocked on budget")
        a.bind(supporting=("O7",), contradicting=())
        b.bind(supporting=(), contradicting=("O7",))
        found = contradictions([a, b])
        assert len(found) == 1
        assert "O7" in found[0]

    def test_a_tombstoned_hypothesis_no_longer_generates_a_contradiction(self) -> None:
        a, b = _hypothesis("H1"), _hypothesis("H2", "blocked on budget")
        a.bind(supporting=("O7",), contradicting=())
        b.bind(supporting=(), contradicting=("O7",))
        b.tombstone("refuted by the signed order")
        assert contradictions([a, b]) == ()


class TestPacket:
    def test_a_recommendation_with_no_registered_prediction_cannot_be_packaged(self) -> None:
        with pytest.raises(CDIError, match="UNFALSIFIABLE_RECOMMENDATION"):
            DecisionPacket(
                decision_id="D1",
                account_id="ACC1",
                generated_at=T0,
                observations=("O1",),
                hypotheses=(_hypothesis("H1"),),
                predictions=(),
                next_question=None,
                recommendation=_recommendation(),
            )

    def test_a_packet_cannot_arrive_pre_approved(self) -> None:
        with pytest.raises(CDIError, match="SELF_APPROVAL"):
            DecisionPacket(
                decision_id="D1",
                account_id="ACC1",
                generated_at=T0,
                observations=(),
                hypotheses=(),
                predictions=(),
                next_question=None,
                recommendation=None,
                approved_by="the system itself",
            )

    def test_the_packet_states_when_no_question_discriminates(self) -> None:
        a, b = _hypothesis("H1"), _hypothesis("H2", "blocked on budget")
        packet, decision = build_packet(
            decision_id="D1",
            account_id="ACC1",
            generated_at=T0,
            observation_ids=("O1", "O2"),
            hypotheses=[a, b],
            predictions=[],
            questions=[],
            vertical="negotiation",
        )
        body = packet.to_dict()
        assert decision.mode is Mode.ABSTAIN
        assert body["no_discriminating_question"] is True
        assert any("new observable" in note for note in body["unknowns"])

    def test_the_packet_serialises_to_json_with_every_field_a_reviewer_needs(self) -> None:
        a = _hypothesis("H1", confidence=Confidence.EXTRAPOLATED)
        a.bind(supporting=("O1",), contradicting=("O3",))
        packet, _ = build_packet(
            decision_id="D1",
            account_id="ACC1",
            generated_at=T0,
            observation_ids=("O1", "O3"),
            hypotheses=[a],
            predictions=[_prediction("P1", "H1", "procurement joins")],
            questions=[],
            vertical="negotiation",
            candidate=_recommendation(),
        )
        body = json.loads(packet.to_json())
        assert body["recommendation"]["requires_approval"] is False
        assert body["hypotheses"][0]["failure_conditions"]
        assert body["hypotheses"][0]["weight"] is None
        assert body["predictions"][0]["observable"]
        assert body["approved"] is False

    def test_a_naive_generation_timestamp_is_refused(self) -> None:
        with pytest.raises(CDIError, match="NAIVE_TIMESTAMP"):
            build_packet(
                decision_id="D1",
                account_id="ACC1",
                generated_at=datetime(2026, 7, 29, 12, 0),
                observation_ids=(),
                hypotheses=[_hypothesis("H1")],
                predictions=[],
                questions=[],
            )

    def test_a_lone_abstention_is_not_labelled_a_deadlock_over_observables(self) -> None:
        """One survivor with nothing proposed is a gap, not an unresolvable split."""
        packet, decision = build_packet(
            decision_id="D1",
            account_id="ACC1",
            generated_at=T0,
            observation_ids=("O1",),
            hypotheses=[_hypothesis("H1")],
            predictions=[_prediction("P1", "H1", "procurement joins")],
            questions=[],
            vertical="negotiation",
        )
        assert decision.mode is Mode.ABSTAIN
        assert packet.to_dict()["unknowns"] == []

    def test_an_abstention_that_still_has_a_question_does_not_claim_the_list_is_dry(
        self,
    ) -> None:
        a, b = _hypothesis("H1"), _hypothesis("H2", "blocked on budget")
        a.bind(supporting=("O1",), contradicting=())
        q = Question(id="Q1", text="who signs?", splits=("H1", "H2"), burden=1)
        packet, decision = build_packet(
            decision_id="D1",
            account_id="ACC1",
            generated_at=T0,
            observation_ids=("O1",),
            hypotheses=[a, b],
            predictions=[],
            questions=[q],
            vertical="negotiation",
        )
        assert decision.mode is Mode.ASK
        assert packet.to_dict()["unknowns"] == []

    def test_a_packet_with_no_recommendation_is_not_blocked_it_is_simply_silent(self) -> None:
        packet, _ = build_packet(
            decision_id="D1",
            account_id="ACC1",
            generated_at=T0,
            observation_ids=(),
            hypotheses=[_hypothesis("H1")],
            predictions=[],
            questions=[],
            vertical="negotiation",
        )
        assert packet.recommendation is None
        assert packet.blocked is False

    def test_a_costly_to_reverse_recommendation_blocks_the_packet(self) -> None:
        a = _hypothesis("H1", confidence=Confidence.ANCHORED)
        packet, decision = build_packet(
            decision_id="D1",
            account_id="ACC1",
            generated_at=T0,
            observation_ids=("O1",),
            hypotheses=[a],
            predictions=[_prediction("P1", "H1", "procurement joins")],
            questions=[],
            vertical="negotiation",
            candidate=_recommendation(Reversibility.COSTLY_TO_REVERSE),
        )
        assert decision.mode is Mode.RECOMMEND
        assert packet.blocked is True
        assert decision.execute_allowed is False

    def test_a_reversible_recommendation_does_not_block_the_packet(self) -> None:
        packet, _ = build_packet(
            decision_id="D1",
            account_id="ACC1",
            generated_at=T0,
            observation_ids=("O1",),
            hypotheses=[_hypothesis("H1", confidence=Confidence.EXTRAPOLATED)],
            predictions=[_prediction("P1", "H1", "procurement joins")],
            questions=[],
            vertical="negotiation",
            candidate=_recommendation(),
        )
        assert packet.blocked is False

class TestDomainScope:
    """The HIGH gap the self-audit named: nothing stopped this being pointed at a
    hiring or lending decision, where a refusal that matches variable NAMES is
    necessary and not sufficient. These tests are the control, not the policy."""

    def _packet(self, vertical: str) -> None:
        build_packet(
            decision_id="D1",
            account_id="ACC1",
            generated_at=T0,
            observation_ids=("O1",),
            hypotheses=[_hypothesis("H1")],
            predictions=[],
            questions=[],
            vertical=vertical,
        )

    def test_a_packet_with_no_named_domain_is_refused(self) -> None:
        with pytest.raises(CDIError, match="UNSCOPED_DECISION"):
            self._packet("")

    def test_an_unknown_domain_is_refused_rather_than_accepted_as_generic(self) -> None:
        with pytest.raises(CDIError, match="NO_SUCH_VERTICAL"):
            self._packet("lending")

    def test_the_blocked_hiring_domain_cannot_produce_a_packet_at_all(self) -> None:
        """Not 'discouraged'. Unreachable."""
        with pytest.raises(CDIError, match="BLOCKED_DOMAIN"):
            self._packet("hiring")

    def test_the_refusal_names_what_would_have_to_close_first(self) -> None:
        with pytest.raises(CDIError) as excinfo:
            self._packet("hiring")
        assert "legal review" in str(excinfo.value)

    def test_every_sellable_domain_can_still_produce_a_packet(self) -> None:
        from services.cdi.verticals import sellable

        for pack in sellable():
            self._packet(pack.key)


class TestPacketTail:
    def test_surviving_excludes_the_dead_but_the_packet_still_carries_them(self) -> None:
        a, b = _hypothesis("H1"), _hypothesis("H2", "blocked on budget")
        b.tombstone("refuted by the signed order")
        packet, _ = build_packet(
            decision_id="D1",
            account_id="ACC1",
            generated_at=T0,
            observation_ids=(),
            hypotheses=[a, b],
            predictions=[],
            questions=[],
            vertical="negotiation",
        )
        assert len(packet.surviving()) == 1
        assert len(packet.to_dict()["hypotheses"]) == 2
