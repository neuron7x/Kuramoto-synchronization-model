#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""The registry must make hindsight mechanically impossible.

The commercial temptation this guards against is precise: a system that scores
itself by explaining, after the fact, why what happened was what it expected.
Every refusal below closes one route to that.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.cdi.model import CDIError, Hypothesis, HypothesisStatus
from services.cdi.registry import (
    Outcome,
    Prediction,
    PredictionRegistry,
    Question,
    classify,
    select_question,
)

T0 = datetime(2026, 7, 29, 12, 0, tzinfo=timezone.utc)


class Clock:
    """An injected clock, so the tests are not at the mercy of the wall."""

    def __init__(self, now: datetime = T0) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now = self.now + timedelta(**kwargs)


def _prediction(
    pid: str = "P1",
    hid: str = "H1",
    *,
    statement: str = "procurement joins the next call",
    observable: str = "attendee list on the calendar invite",
    window_closes_at: datetime = T0 + timedelta(days=7),
) -> Prediction:
    return Prediction(
        id=pid,
        hypothesis_id=hid,
        statement=statement,
        observable=observable,
        window_closes_at=window_closes_at,
        registered_at=T0,
    )


def _hypothesis(hid: str, claim: str = "blocked on procurement") -> Hypothesis:
    return Hypothesis(
        id=hid,
        claim=claim,
        latent=(),
        failure_conditions=("an order arrives with no procurement contact",),
    )


class TestPredictionConstruction:
    def test_a_window_that_closes_at_registration_leaves_nothing_to_be_wrong_about(
        self,
    ) -> None:
        with pytest.raises(CDIError, match="WINDOW_ALREADY_CLOSED"):
            _prediction(window_closes_at=T0)

    def test_a_window_that_closed_before_registration_is_refused(self) -> None:
        with pytest.raises(CDIError, match="WINDOW_ALREADY_CLOSED"):
            _prediction(window_closes_at=T0 - timedelta(days=1))

    def test_a_prediction_with_no_named_observable_is_refused(self) -> None:
        with pytest.raises(CDIError, match="UNOBSERVABLE_PREDICTION"):
            _prediction(observable="")

    def test_naive_timestamps_are_refused(self) -> None:
        with pytest.raises(CDIError, match="NAIVE_TIMESTAMP"):
            _prediction(window_closes_at=datetime(2026, 8, 5, 12, 0))


class TestRegistration:
    def test_registering_after_the_window_closed_is_explanation_not_prediction(self) -> None:
        clock = Clock()
        registry = PredictionRegistry(now=clock)
        clock.advance(days=8)
        with pytest.raises(CDIError, match="LATE_REGISTRATION"):
            registry.register(_prediction())

    def test_the_same_prediction_id_cannot_be_registered_twice(self) -> None:
        registry = PredictionRegistry(now=Clock())
        registry.register(_prediction())
        with pytest.raises(CDIError, match="DUPLICATE_PREDICTION"):
            registry.register(_prediction(statement="something else entirely"))

    def test_a_prediction_registered_inside_its_window_is_accepted(self) -> None:
        registry = PredictionRegistry(now=Clock())
        assert registry.register(_prediction()).id == "P1"
        assert len(registry.pending()) == 1


class TestOutcomes:
    def test_an_outcome_for_something_never_predicted_is_refused(self) -> None:
        registry = PredictionRegistry(now=Clock())
        with pytest.raises(CDIError, match="UNREGISTERED_OUTCOME"):
            registry.record_outcome(
                Outcome(
                    prediction_id="ghost",
                    happened=True,
                    observed_at=T0 + timedelta(days=1),
                    evidence_ids=("O1",),
                )
            )

    def test_an_outcome_earlier_than_its_prediction_is_leakage(self) -> None:
        registry = PredictionRegistry(now=Clock())
        registry.register(_prediction())
        with pytest.raises(CDIError, match="OUTCOME_PRECEDES_PREDICTION"):
            registry.record_outcome(
                Outcome(
                    prediction_id="P1",
                    happened=True,
                    observed_at=T0 - timedelta(hours=1),
                    evidence_ids=("O1",),
                )
            )

    def test_an_outcome_pointing_at_no_evidence_is_refused(self) -> None:
        with pytest.raises(CDIError, match="UNEVIDENCED_OUTCOME"):
            Outcome(
                prediction_id="P1",
                happened=True,
                observed_at=T0 + timedelta(days=1),
                evidence_ids=(),
            )

    def test_outcomes_are_written_once(self) -> None:
        registry = PredictionRegistry(now=Clock())
        registry.register(_prediction())
        outcome = Outcome(
            prediction_id="P1",
            happened=True,
            observed_at=T0 + timedelta(days=1),
            evidence_ids=("O1",),
        )
        registry.record_outcome(outcome)
        with pytest.raises(CDIError, match="OUTCOME_ALREADY_RECORDED"):
            registry.record_outcome(
                Outcome(
                    prediction_id="P1",
                    happened=False,
                    observed_at=T0 + timedelta(days=2),
                    evidence_ids=("O2",),
                )
            )

    def test_resolution_moves_the_prediction_out_of_pending(self) -> None:
        registry = PredictionRegistry(now=Clock())
        registry.register(_prediction())
        registry.record_outcome(
            Outcome(
                prediction_id="P1",
                happened=False,
                observed_at=T0 + timedelta(days=3),
                evidence_ids=("O9",),
            )
        )
        assert registry.pending() == ()
        assert len(registry.resolved()) == 1


class TestScoreboard:
    def test_a_rate_is_not_reportable_on_a_handful_of_predictions(self) -> None:
        clock = Clock()
        registry = PredictionRegistry(now=clock)
        for i in range(3):
            registry.register(_prediction(pid=f"P{i}"))
            registry.record_outcome(
                Outcome(
                    prediction_id=f"P{i}",
                    happened=True,
                    observed_at=T0 + timedelta(days=1),
                    evidence_ids=("O1",),
                )
            )
        board = registry.scoreboard()
        assert board["hits"] == 3
        assert board["rate_reportable"] == "no"
        assert "counts, not a rate" in str(board["rate_note"])

    def test_twenty_resolved_predictions_unlock_the_rate(self) -> None:
        registry = PredictionRegistry(now=Clock())
        for i in range(20):
            registry.register(_prediction(pid=f"P{i}"))
            registry.record_outcome(
                Outcome(
                    prediction_id=f"P{i}",
                    happened=i % 2 == 0,
                    observed_at=T0 + timedelta(days=1),
                    evidence_ids=("O1",),
                )
            )
        board = registry.scoreboard()
        assert (board["hits"], board["misses"]) == (10, 10)
        assert board["rate_reportable"] == "yes"


class TestClassify:
    def test_a_hypothesis_that_predicts_nothing_is_untested_not_supported(self) -> None:
        h = _hypothesis("H1")
        assert classify(h, [h], []) is HypothesisStatus.UNTESTED

    def test_a_hypothesis_whose_predictions_all_match_a_rival_is_non_actionable(self) -> None:
        a, b = _hypothesis("H1"), _hypothesis("H2", "blocked on budget")
        preds = [
            _prediction("P1", "H1", statement="the deal slips a quarter"),
            _prediction("P2", "H2", statement="the deal slips a quarter"),
        ]
        assert classify(a, [a, b], preds) is HypothesisStatus.NON_ACTIONABLE
        assert classify(b, [a, b], preds) is HypothesisStatus.NON_ACTIONABLE

    def test_a_hypothesis_with_one_distinct_prediction_is_actionable(self) -> None:
        a, b = _hypothesis("H1"), _hypothesis("H2", "blocked on budget")
        preds = [
            _prediction("P1", "H1", statement="procurement joins the next call"),
            _prediction("P2", "H2", statement="finance asks for a discount"),
        ]
        assert classify(a, [a, b], preds) is HypothesisStatus.ACTIONABLE

    def test_a_lone_hypothesis_with_a_prediction_is_actionable(self) -> None:
        a = _hypothesis("H1")
        assert classify(a, [a], [_prediction("P1", "H1")]) is HypothesisStatus.ACTIONABLE


class TestQuestionSelection:
    def test_no_question_is_returned_when_none_separates_two_survivors(self) -> None:
        a, b = _hypothesis("H1"), _hypothesis("H2", "blocked on budget")
        questions = [Question(id="Q1", text="how is it going?", splits=("H1",), burden=1)]
        assert select_question(questions, [a, b]) is None

    def test_an_empty_question_list_abstains_rather_than_improvising(self) -> None:
        a, b = _hypothesis("H1"), _hypothesis("H2", "x")
        assert select_question([], [a, b]) is None

    def test_the_cheaper_of_two_equally_discriminating_questions_wins(self) -> None:
        a, b = _hypothesis("H1"), _hypothesis("H2", "blocked on budget")
        cheap = Question(id="Q_cheap", text="who signs?", splits=("H1", "H2"), burden=1)
        intrusive = Question(
            id="Q_intrusive", text="share your budget file", splits=("H1", "H2"), burden=5
        )
        assert select_question([intrusive, cheap], [a, b]) is cheap

    def test_a_prohibited_question_is_never_selected_even_if_it_splits_everything(self) -> None:
        a, b = _hypothesis("H1"), _hypothesis("H2", "blocked on budget")
        banned = Question(
            id="Q_banned",
            text="is anyone on the team on medical leave?",
            splits=("H1", "H2"),
            burden=1,
            prohibited=True,
            prohibition_reason="health status is outside the product boundary",
        )
        assert select_question([banned], [a, b]) is None

    def test_tombstoned_hypotheses_do_not_count_toward_discrimination(self) -> None:
        a, b = _hypothesis("H1"), _hypothesis("H2", "blocked on budget")
        b.tombstone("the order arrived without any procurement contact")
        q = Question(id="Q1", text="who signs?", splits=("H1", "H2"), burden=1)
        assert select_question([q], [a, b]) is None
