"""Canonical data model for evidence-carrying scientific claims."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import FrozenSet, Tuple


class ClaimState(str, Enum):
    """Lifecycle states of a :class:`Claim` (string-valued enum).

    The subset listed in :data:`PROMOTABLE_STATES` is defined below; transition rules are not
    implemented in this module.
    """

    UNOBSERVED = "UNOBSERVED"
    CONJECTURE = "CONJECTURE"
    TESTABLE = "TESTABLE"
    INSTRUMENTED = "INSTRUMENTED"
    OBSERVED = "OBSERVED"
    REPLICATED = "REPLICATED"
    BOUNDED = "BOUNDED"
    TRANSFER_TESTED = "TRANSFER_TESTED"
    FALSIFIED = "FALSIFIED"
    STALE = "STALE"
    OUT_OF_DOMAIN = "OUT_OF_DOMAIN"
    CONFLICTED = "CONFLICTED"
    INCONCLUSIVE = "INCONCLUSIVE"
    RETIRED = "RETIRED"


PROMOTABLE_STATES: Tuple[ClaimState, ...] = (
    ClaimState.UNOBSERVED,
    ClaimState.CONJECTURE,
    ClaimState.TESTABLE,
    ClaimState.INSTRUMENTED,
    ClaimState.OBSERVED,
    ClaimState.REPLICATED,
    ClaimState.BOUNDED,
    ClaimState.TRANSFER_TESTED,
)


class EvidenceKind(str, Enum):
    """Categories of positive :class:`Evidence` attached to a claim (string-valued enum)."""

    OPERATIONAL_DEFINITION = "OPERATIONAL_DEFINITION"
    FALSIFIER_DEFINED = "FALSIFIER_DEFINED"
    INSTRUMENT = "INSTRUMENT"
    OBSERVATION = "OBSERVATION"
    REPLICATION = "REPLICATION"
    PROVENANCE = "PROVENANCE"
    REPLAY = "REPLAY"
    NULL_COMPARISON = "NULL_COMPARISON"
    BASELINE_COMPARISON = "BASELINE_COMPARISON"
    BOUNDARY = "BOUNDARY"
    TRANSFER_TEST = "TRANSFER_TEST"


class NegativeEvidenceKind(str, Enum):
    """Categories of :class:`NegativeEvidence` recorded against a claim (string-valued)."""

    FAILED_NULL_COMPARISON = "FAILED_NULL_COMPARISON"
    INVALID_INPUT = "INVALID_INPUT"
    CALIBRATION_MISS = "CALIBRATION_MISS"
    REPLAY_MISMATCH = "REPLAY_MISMATCH"
    EXTERNAL_ORACLE_DISAGREEMENT = "EXTERNAL_ORACLE_DISAGREEMENT"
    OOD_FAILURE = "OOD_FAILURE"
    MECHANISM_NONTRANSFER = "MECHANISM_NONTRANSFER"
    DATA_PROVENANCE_FAILURE = "DATA_PROVENANCE_FAILURE"
    VALIDATION_INVALID = "VALIDATION_INVALID"
    REPORTING_INCONSISTENCY = "REPORTING_INCONSISTENCY"
    INDEPENDENT_REPLICATION_FAILURE = "INDEPENDENT_REPLICATION_FAILURE"
    AUTHORSHIP_PROVENANCE_FAILURE = "AUTHORSHIP_PROVENANCE_FAILURE"


class OracleAxis(str, Enum):
    """Oracle independence axes, encoded as single letters ``P``/``C``/``A``/``I``.

    Correspond one-to-one to the boolean fields of :class:`OracleIndependence`.
    """

    PROVENANCE = "P"
    CONTROL = "C"
    ACQUISITION = "A"
    INTERPRETATION = "I"


@dataclass(frozen=True, slots=True)
class OracleIndependence:
    """Per-axis independence flags of an :class:`Oracle`, one bool per :class:`OracleAxis`."""

    provenance: bool
    control: bool
    acquisition: bool
    interpretation: bool

    @property
    def fully_independent(self) -> bool:
        """``True`` iff all four axis flags are ``True``."""
        return all((self.provenance, self.control, self.acquisition, self.interpretation))


@dataclass(frozen=True, slots=True)
class Evidence:
    """Immutable record of positive evidence, bound to a claim by ``claim_id``.

    ``digest`` is an opaque string; no hash format is enforced here. ``valid`` defaults to ``True``.
    ``metadata`` is a tuple of ``(key, value)`` string pairs.
    """

    evidence_id: str
    kind: EvidenceKind
    digest: str
    source: str
    version: str
    claim_id: str
    valid: bool = True
    metadata: Tuple[Tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class NegativeEvidence:
    """Immutable record of negative evidence against a claim, bound by ``claim_id``.

    ``blocking`` and ``resolved`` are plain flags; this class does not act on them.
    """

    evidence_id: str
    kind: NegativeEvidenceKind
    digest: str
    claim_id: str
    blocking: bool
    resolved: bool = False
    note: str = ""


@dataclass(frozen=True, slots=True)
class Oracle:
    """Immutable record of an oracle for a claim, bound by ``claim_id``.

    ``ancestors`` is a frozenset of lineage identifiers; ``admissible`` defaults to ``True``. No
    field is validated here.
    """

    oracle_id: str
    claim_id: str
    digest: str
    independence: OracleIndependence
    ancestors: FrozenSet[str] = frozenset()
    admissible: bool = True


@dataclass(frozen=True, slots=True)
class Claim:
    """Immutable scientific claim with its current :class:`ClaimState`, scope and caveats.

    Defaults: ``state=UNOBSERVED``, ``version="1"``, empty tuples/frozenset otherwise.
    ``invalidation_conditions`` holds falsification conditions as free-text strings;
    ``generator_ancestors`` holds lineage identifiers of whatever produced the claim.
    """

    claim_id: str
    proposition: str
    domain: str
    scope: str
    state: ClaimState = ClaimState.UNOBSERVED
    assumptions: Tuple[str, ...] = ()
    uncertainty: Tuple[str, ...] = ()
    invalidation_conditions: Tuple[str, ...] = ()
    version: str = "1"
    generator_ancestors: FrozenSet[str] = frozenset()


@dataclass(frozen=True, slots=True)
class PromotionCertificate:
    """Immutable record of one claim state transition ``previous_state -> new_state``.

    Binds the transition to digests of proposition, evidence, oracles and negative evidence, and to
    the policy and claim versions. Fields are not validated here.
    """

    claim_id: str
    previous_state: ClaimState
    new_state: ClaimState
    proposition_digest: str
    evidence_digest: str
    oracle_digest: str
    negative_evidence_digest: str
    policy_version: str
    claim_version: str


@dataclass(frozen=True, slots=True)
class ExperimentCandidate:
    """Candidate experiment described by four float scores and free-form ``tags``.

    ``expected_information_gain``, ``falsification_probability``, ``independence_gain`` and ``cost``
    carry no units or range checks in this class.
    """

    experiment_id: str
    expected_information_gain: float
    falsification_probability: float
    independence_gain: float
    cost: float
    tags: Tuple[str, ...] = field(default_factory=tuple)
