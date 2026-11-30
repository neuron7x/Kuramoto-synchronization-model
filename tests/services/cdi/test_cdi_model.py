#!/usr/bin/env python3
# Copyright (c) 2023-2026 Yaroslav Vasylenko
# SPDX-License-Identifier: MIT
"""The state model must refuse what the product boundary forbids.

Each test here names a way the system could quietly become a horoscope and
shows the constructor stopping it. A passing suite is not evidence that the
inferences are good — it is evidence that the specific dishonest shapes are
unrepresentable.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.cdi.model import (
    CDIError,
    Confidence,
    Hypothesis,
    HypothesisStatus,
    LatentEstimate,
    Observation,
    ObservationKind,
    PosteriorWeight,
    digest,
)

NOW = datetime(2026, 7, 29, 12, 0, tzinfo=timezone.utc)


def _hypothesis(
    hid: str = "H1",
    *,
    claim: str = "the buyer is blocked on procurement, not on price",
    failure_conditions: tuple[str, ...] = (
        "a signed order arrives with no procurement contact involved",
    ),
) -> Hypothesis:
    return Hypothesis(
        id=hid, claim=claim, latent=(), failure_conditions=failure_conditions
    )


class TestObservation:
    def test_source_is_mandatory_because_a_sourceless_record_is_a_rumour(self) -> None:
        with pytest.raises(CDIError, match="NO_PROVENANCE"):
            Observation(
                id="O1",
                actor_id="A1",
                kind=ObservationKind.ACTION,
                body="downloaded the security questionnaire",
                occurred_at=NOW,
                recorded_at=NOW,
                source="",
            )

    def test_naive_timestamps_are_refused_on_both_clocks(self) -> None:
        naive = datetime(2026, 7, 29, 12, 0)
        with pytest.raises(CDIError, match="NAIVE_TIMESTAMP"):
            Observation(
                id="O1",
                actor_id="A1",
                kind=ObservationKind.ACTION,
                body="x",
                occurred_at=naive,
                recorded_at=NOW,
                source="crm",
            )
        with pytest.raises(CDIError, match="NAIVE_TIMESTAMP"):
            Observation(
                id="O1",
                actor_id="A1",
                kind=ObservationKind.ACTION,
                body="x",
                occurred_at=NOW,
                recorded_at=naive,
                source="crm",
            )

    def test_a_statement_is_marked_as_speech_not_as_belief(self) -> None:
        """The whole product boundary sits on this distinction."""
        said = Observation(
            id="O1",
            actor_id="A1",
            kind=ObservationKind.STATEMENT,
            body="we love it, budget is approved",
            occurred_at=NOW,
            recorded_at=NOW,
            source="call-transcript",
        )
        did = Observation(
            id="O2",
            actor_id="A1",
            kind=ObservationKind.ACTION,
            body="did not forward the order form",
            occurred_at=NOW,
            recorded_at=NOW,
            source="crm",
        )
        assert said.is_speech is True
        assert did.is_speech is False

    def test_offsets_are_normalised_so_two_zones_do_not_reorder_history(self) -> None:
        kyiv = timezone(timedelta(hours=3))
        obs = Observation(
            id="O1",
            actor_id="A1",
            kind=ObservationKind.ACTION,
            body="x",
            occurred_at=datetime(2026, 7, 29, 15, 0, tzinfo=kyiv),
            recorded_at=NOW,
            source="crm",
        )
        assert obs.occurred_at == NOW
        assert obs.occurred_at.tzinfo is timezone.utc


class TestLatentEstimate:
    @pytest.mark.parametrize(
        "variable",
        [
            "ethnicity_estimate",
            "religious_affiliation",
            "health_status",
            "political_affiliation_guess",
            "criminal_record_likelihood",
            "sexual_orientation",
            "disability_inference",
            "union_membership",
        ],
    )
    def test_protected_attributes_cannot_be_stored_whatever_the_intent(
        self, variable: str
    ) -> None:
        with pytest.raises(CDIError, match="PROTECTED_ATTRIBUTE_REFUSED"):
            LatentEstimate(
                variable=variable,
                value="unknown",
                basis=("O1",),
                confidence=Confidence.SPECULATIVE,
            )

    def test_business_variables_are_not_caught_by_the_refusal(self) -> None:
        est = LatentEstimate(
            variable="budget_authority",
            value="delegated to procurement",
            basis=("O1",),
            confidence=Confidence.EXTRAPOLATED,
        )
        assert est.confidence is Confidence.EXTRAPOLATED

    def test_a_confident_estimate_with_no_observation_behind_it_is_refused(self) -> None:
        with pytest.raises(CDIError, match="UNGROUNDED_ESTIMATE"):
            LatentEstimate(
                variable="urgency",
                value="high",
                basis=(),
                confidence=Confidence.ANCHORED,
            )

    def test_unknown_may_stand_alone_because_that_is_what_unknown_means(self) -> None:
        est = LatentEstimate(
            variable="urgency", value="?", basis=(), confidence=Confidence.UNKNOWN
        )
        assert est.basis == ()


class TestPosteriorWeight:
    def test_a_number_without_the_engine_that_made_it_cannot_be_stored(self) -> None:
        with pytest.raises(CDIError, match="UNATTRIBUTED_WEIGHT"):
            PosteriorWeight(value=0.7, engine="", model_version="v1")
        with pytest.raises(CDIError, match="UNATTRIBUTED_WEIGHT"):
            PosteriorWeight(value=0.7, engine="bayes-enumerate", model_version="")

    @pytest.mark.parametrize("value", [-0.01, 1.01, 42.0])
    def test_weights_outside_the_unit_interval_are_refused(self, value: float) -> None:
        with pytest.raises(CDIError, match="WEIGHT_OUT_OF_RANGE"):
            PosteriorWeight(value=value, engine="bayes-enumerate", model_version="v1")

    def test_an_attributed_weight_survives_and_carries_its_provenance(self) -> None:
        weight = PosteriorWeight(value=0.62, engine="bayes-enumerate", model_version="2026.07")
        assert (weight.engine, weight.model_version) == ("bayes-enumerate", "2026.07")


class TestHypothesis:
    def test_a_hypothesis_with_no_failure_condition_cannot_be_constructed(self) -> None:
        """This is the single load-bearing refusal of the product."""
        with pytest.raises(CDIError, match="UNFALSIFIABLE"):
            Hypothesis(
                id="H9",
                claim="the buyer is on a journey of transformation",
                latent=(),
                failure_conditions=(),
            )

    def test_binding_evidence_moves_the_status_and_keeps_both_directions(self) -> None:
        h = _hypothesis()
        h.bind(supporting=("O1", "O2"), contradicting=("O7",))
        assert h.status is HypothesisStatus.BOUND
        assert h.contradicting == ("O7",)

    def test_a_rejected_hypothesis_is_kept_with_its_reason_not_deleted(self) -> None:
        h = _hypothesis()
        h.tombstone("procurement contact was never involved; the order arrived direct")
        assert h.status is HypothesisStatus.TOMBSTONED
        assert "procurement" in h.tombstone_reason

    def test_dropping_a_hypothesis_without_a_reason_is_refused(self) -> None:
        h = _hypothesis()
        with pytest.raises(CDIError, match="SILENT_REJECTION"):
            h.tombstone("")
        assert h.status is HypothesisStatus.FORMED

    def test_default_confidence_is_speculative_not_anchored(self) -> None:
        assert _hypothesis().confidence is Confidence.SPECULATIVE


class TestDigest:
    def test_identical_payloads_share_an_identity(self) -> None:
        assert digest({"a": 1, "b": [2, 3]}) == digest({"b": [2, 3], "a": 1})

    def test_any_difference_changes_it(self) -> None:
        assert digest({"a": 1}) != digest({"a": 2})
