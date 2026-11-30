"""Authoritative ECP-AS runtime backed by a verified hash-chain ledger."""
from __future__ import annotations

from dataclasses import replace
from enum import Enum
from pathlib import Path
from typing import Any, Iterable, Tuple

from .admission import AdmissionController, AdmissionDecision
from .ledger import HashChainLedger
from .models import (
    Claim,
    ClaimState,
    Evidence,
    EvidenceKind,
    NegativeEvidence,
    NegativeEvidenceKind,
    Oracle,
    OracleIndependence,
)

DEGRADED_STATES=frozenset({ClaimState.FALSIFIED,ClaimState.STALE,ClaimState.OUT_OF_DOMAIN,ClaimState.CONFLICTED,ClaimState.INCONCLUSIVE,ClaimState.RETIRED})

def _norm(v: Any) -> Any:
    if isinstance(v, Enum):
        return v.value
    if isinstance(v, frozenset):
        return sorted(v)
    if isinstance(v, tuple):
        return [_norm(x) for x in v]
    if hasattr(v, "__dataclass_fields__"):
        return {k: _norm(getattr(v, k)) for k in v.__dataclass_fields__}
    if isinstance(v, dict):
        return {str(k): _norm(x) for k, x in v.items()}
    return v

class EpistemicRuntime:
    """Claim lifecycle runtime whose state is derived only from a ``HashChainLedger``.

    Every mutation appends a ledger event; every read (``claim``, ``evidence``,
    ``negative_evidence``, ``oracles``) replays that claim's events. Promotion decisions are
    delegated to ``controller`` (a default ``AdmissionController`` when None).
    """
    def __init__(self, ledger_path: str | Path, controller: AdmissionController | None=None) -> None:
        self.ledger=HashChainLedger(ledger_path)
        self.controller=controller or AdmissionController()

    def register_claim(self, claim: Claim) -> None:
        """Append a ``CLAIM_REGISTERED`` event for a new claim.

        Raises:
            ValueError: if ``claim.state`` is not ``UNOBSERVED`` or the claim id already has
                ledger events.
        """
        if claim.state is not ClaimState.UNOBSERVED:
            raise ValueError("claims must enter runtime at UNOBSERVED; pre-promoted claims are forbidden")
        if self.ledger.for_claim(claim.claim_id):
            raise ValueError("claim already registered")
        self.ledger.append("CLAIM_REGISTERED",claim.claim_id,_norm(claim))

    def _events(self, claim_id: str):
        events=self.ledger.for_claim(claim_id)
        if not events or events[0].event_type != "CLAIM_REGISTERED":
            raise KeyError(f"unknown claim {claim_id}")
        return events

    def claim(self, claim_id: str) -> Claim:
        """Rebuild the current ``Claim`` by replaying its ledger events.

        The registration payload gives the initial claim; each ``PROMOTION_ALLOWED`` or
        ``CLAIM_DEGRADED`` event replaces ``state`` with its ``new_state``. Other events do not
        change the returned claim.

        Raises:
            KeyError: if the claim was never registered.
        """
        events = self._events(claim_id)
        raw = events[0].payload
        claim=Claim(claim_id=raw["claim_id"],proposition=raw["proposition"],domain=raw["domain"],scope=raw["scope"],state=ClaimState(raw["state"]),assumptions=tuple(raw.get("assumptions",())),uncertainty=tuple(raw.get("uncertainty",())),invalidation_conditions=tuple(raw.get("invalidation_conditions",())),version=raw.get("version","1"),generator_ancestors=frozenset(raw.get("generator_ancestors",())))
        for e in events[1:]:
            if e.event_type == "PROMOTION_ALLOWED":
                claim = replace(claim, state=ClaimState(e.payload["new_state"]))
            elif e.event_type == "CLAIM_DEGRADED":
                claim = replace(claim, state=ClaimState(e.payload["new_state"]))
        return claim

    def evidence(self, claim_id: str) -> Tuple[Evidence,...]:
        """Return every ``EVIDENCE_ADDED`` payload for the claim as ``Evidence``.

        Order is ledger order.

        Raises:
            KeyError: if the claim was never registered.
        """
        out=[]
        for e in self._events(claim_id):
            if e.event_type != "EVIDENCE_ADDED":
                continue
            r = e.payload
            out.append(
                Evidence(
                    r["evidence_id"],
                    EvidenceKind(r["kind"]),
                    r["digest"],
                    r["source"],
                    r["version"],
                    r["claim_id"],
                    bool(r["valid"]),
                    tuple(tuple(x) for x in r.get("metadata", ())),
                )
            )
        return tuple(out)

    def negative_evidence(self, claim_id: str) -> Tuple[NegativeEvidence,...]:
        """Return the claim's negative evidence with resolutions applied.

        Rows are sorted by evidence id. A ``NEGATIVE_EVIDENCE_RESOLVED`` event sets
        ``resolved=True`` and appends ``" | resolved: <justification_ref>"`` to ``note``.

        Raises:
            KeyError: if the claim was never registered.
            ValueError: if a resolution event references an evidence id not added earlier.
        """
        out={}
        for e in self._events(claim_id):
            if e.event_type=="NEGATIVE_EVIDENCE_ADDED":
                r = e.payload
                out[r["evidence_id"]] = NegativeEvidence(
                    r["evidence_id"],
                    NegativeEvidenceKind(r["kind"]),
                    r["digest"],
                    r["claim_id"],
                    bool(r["blocking"]),
                    bool(r["resolved"]),
                    r.get("note", ""),
                )
            elif e.event_type=="NEGATIVE_EVIDENCE_RESOLVED":
                evidence_id=e.payload["evidence_id"]
                if evidence_id not in out:
                    raise ValueError("negative-evidence resolution references unknown evidence")
                prior=out[evidence_id]
                out[evidence_id]=replace(prior,resolved=True,note=prior.note+" | resolved: "+e.payload["justification_ref"])
        return tuple(out[k] for k in sorted(out))

    def oracles(self, claim_id: str) -> Tuple[Oracle,...]:
        """Return every ``ORACLE_ADDED`` payload for the claim as ``Oracle``, in ledger order.

        Missing ``ancestors`` default to an empty frozenset; missing ``admissible`` defaults
        to True.

        Raises:
            KeyError: if the claim was never registered.
        """
        out=[]
        for e in self._events(claim_id):
            if e.event_type != "ORACLE_ADDED":
                continue
            r = e.payload
            i = r["independence"]
            ind = OracleIndependence(
                bool(i["provenance"]),
                bool(i["control"]),
                bool(i["acquisition"]),
                bool(i["interpretation"]),
            )
            out.append(Oracle(r["oracle_id"],r["claim_id"],r["digest"],ind,frozenset(r.get("ancestors",())),bool(r.get("admissible",True))))
        return tuple(out)

    def add_evidence(self, evidence: Evidence) -> None:
        """Append an ``EVIDENCE_ADDED`` event for ``evidence.claim_id``.

        No duplicate-id check is performed.

        Raises:
            KeyError: if the referenced claim was never registered.
        """
        self._events(evidence.claim_id)
        self.ledger.append("EVIDENCE_ADDED", evidence.claim_id, _norm(evidence))

    def add_negative_evidence(self, evidence: NegativeEvidence) -> None:
        """Append a ``NEGATIVE_EVIDENCE_ADDED`` event for ``evidence.claim_id``.

        Raises:
            KeyError: if the referenced claim was never registered.
            ValueError: if negative evidence with the same ``evidence_id`` already exists for the
                claim; resolution must go through ``resolve_negative_evidence``.
        """
        self._events(evidence.claim_id)
        if any(n.evidence_id==evidence.evidence_id for n in self.negative_evidence(evidence.claim_id)):
            raise ValueError("negative evidence id already exists; append a resolution event instead")
        self.ledger.append("NEGATIVE_EVIDENCE_ADDED",evidence.claim_id,_norm(evidence))

    def resolve_negative_evidence(self, claim_id: str, evidence_id: str, justification_ref: str) -> None:
        """Append a ``NEGATIVE_EVIDENCE_RESOLVED`` event for one open row.

        Raises:
            ValueError: if ``justification_ref`` is empty or the row is already resolved.
            KeyError: if the claim or ``evidence_id`` is unknown.
        """
        if not justification_ref:
            raise ValueError("resolution requires justification_ref")
        rows={n.evidence_id:n for n in self.negative_evidence(claim_id)}
        if evidence_id not in rows:
            raise KeyError(f"unknown negative evidence {evidence_id}")
        if rows[evidence_id].resolved:
            raise ValueError("negative evidence already resolved")
        self.ledger.append("NEGATIVE_EVIDENCE_RESOLVED",claim_id,{"evidence_id":evidence_id,"justification_ref":justification_ref})

    def add_oracle(self, oracle: Oracle) -> None:
        """Append an ``ORACLE_ADDED`` event for ``oracle.claim_id``.

        No duplicate-id check is performed.

        Raises:
            KeyError: if the referenced claim was never registered.
        """
        self._events(oracle.claim_id)
        self.ledger.append("ORACLE_ADDED", oracle.claim_id, _norm(oracle))

    def promote(self, claim_id: str, target: ClaimState, *, falsifier_executed: bool=False) -> AdmissionDecision:
        """Evaluate promotion of a claim to ``target`` and record the outcome in the ledger.

        The controller receives the replayed claim, evidence, negative evidence, oracles and
        ``falsifier_executed``. An allowed decision appends ``PROMOTION_ALLOWED`` (with the
        certificate), which changes the replayed state; a blocked decision appends
        ``PROMOTION_BLOCKED`` with its blockers and leaves the state unchanged.

        Returns:
            The controller's ``AdmissionDecision``.

        Raises:
            KeyError: if the claim was never registered.
            ValueError: if the current state is in ``DEGRADED_STATES``.
        """
        claim=self.claim(claim_id)
        if claim.state in DEGRADED_STATES:
            raise ValueError(f"degraded claim cannot be promoted: {claim.state.value}")
        decision=self.controller.evaluate(claim,target,self.evidence(claim_id),self.negative_evidence(claim_id),self.oracles(claim_id),falsifier_executed=falsifier_executed)
        if decision.allowed:
            self.ledger.append("PROMOTION_ALLOWED",claim_id,{"old_state":claim.state.value,"new_state":target.value,"certificate":_norm(decision.certificate)})
        else:
            self.ledger.append("PROMOTION_BLOCKED",claim_id,{"old_state":claim.state.value,"target_state":target.value,"blockers":list(decision.blockers)})
        return decision

    def degrade(self, claim_id: str, target: ClaimState, reason: str, evidence_ref: str) -> None:
        """Append a ``CLAIM_DEGRADED`` event moving the claim to ``target``.

        ``FALSIFIED`` is absorbing: a falsified claim cannot be moved to any other state
        (moving it to e.g. ``STALE`` would launder a refutation into mere staleness).
        Any other current state is replaced.

        Raises:
            ValueError: if ``target`` is not in ``DEGRADED_STATES``, ``reason`` or
                ``evidence_ref`` is empty, or the claim is ``FALSIFIED`` and ``target`` is not.
            KeyError: if the claim was never registered.
        """
        if target not in DEGRADED_STATES:
            raise ValueError("target is not a degradation/terminal state")
        if not reason or not evidence_ref:
            raise ValueError("degradation requires reason and evidence_ref")
        current=self.claim(claim_id)
        if current.state is ClaimState.FALSIFIED and target is not ClaimState.FALSIFIED:
            raise ValueError(f"claim {claim_id!r} is FALSIFIED; FALSIFIED is absorbing")
        self.ledger.append("CLAIM_DEGRADED",claim_id,{"old_state":current.state.value,"new_state":target.value,"reason":reason,"evidence_ref":evidence_ref})

    def invalidate_claims(self, claim_ids: Iterable[str], *, reason: str, evidence_ref: str) -> Tuple[str,...]:
        """Degrade each distinct claim id to ``STALE`` unless already degraded.

        "Already degraded" means the state is in ``DEGRADED_STATES``. Ids are deduplicated and
        processed in sorted order. Atomic: every id and both strings are validated before the
        first event is appended, so a bad id leaves the ledger untouched.

        Returns:
            Sorted tuple of the ids degraded by this call.

        Raises:
            KeyError: for an unregistered claim id.
            ValueError: if ``reason`` or ``evidence_ref`` is empty (raised at the first claim
                that would be degraded).
        """
        if not reason or not evidence_ref:
            raise ValueError("degradation requires reason and evidence_ref")
        ids=sorted(set(claim_ids))
        pending=[cid for cid in ids if self.claim(cid).state not in DEGRADED_STATES]  # KeyError before any write
        for claim_id in pending:
            self.degrade(claim_id,ClaimState.STALE,reason,evidence_ref)
        return tuple(pending)
    def apply_external_adjudication(self, event, *, policy=None):
        """Apply one externally grounded adjudication event exactly once.

        Editorial authority may invalidate an evidence artifact without being treated as
        an omniscient truth oracle.  Stronger states such as FALSIFIED remain policy-gated.
        """
        from .adjudication import (
            AdjudicationAction,
            ExternalAdjudicationPolicy,
        )

        self._events(event.claim_id)
        for row in self.ledger.for_claim(event.claim_id):
            if row.event_type == "EXTERNAL_ADJUDICATION_RECEIVED" and row.payload.get("event_id") == event.event_id:
                raise ValueError("external adjudication event already applied")

        policy = policy or ExternalAdjudicationPolicy()
        decision = policy.evaluate(event)
        self.ledger.append(
            "EXTERNAL_ADJUDICATION_RECEIVED",
            event.claim_id,
            {
                "event_id": event.event_id,
                "kind": event.kind.value,
                "authority": event.authority.value,
                "source_url": event.source_url,
                "source_digest": event.source_digest,
                "decision_action": decision.action.value,
                "decision_target": decision.target_state.value if decision.target_state else None,
            },
        )
        if (
            decision.action is AdjudicationAction.DEGRADE
            and self.claim(event.claim_id).state is ClaimState.FALSIFIED
            and decision.target_state is not ClaimState.FALSIFIED
        ):
            # A refuted claim stays refuted; a weaker external verdict is recorded, not applied.
            self.ledger.append(
                "EXTERNAL_ADJUDICATION_PRESERVED",
                event.claim_id,
                {"event_id": event.event_id, "reason": "claim already FALSIFIED (absorbing)"},
            )
        elif decision.action is AdjudicationAction.DEGRADE:
            evidence = NegativeEvidence(
                evidence_id=f"external:{event.event_id}",
                kind=decision.negative_kind,
                digest=event.source_digest,
                claim_id=event.claim_id,
                blocking=True,
                resolved=False,
                note=decision.reason,
            )
            self.add_negative_evidence(evidence)
            self.degrade(
                event.claim_id,
                decision.target_state,
                reason=decision.reason,
                evidence_ref=event.source_url,
            )
        elif decision.action is AdjudicationAction.REVIEW_REQUIRED:
            self.ledger.append(
                "EXTERNAL_ADJUDICATION_REVIEW_REQUIRED",
                event.claim_id,
                {"event_id": event.event_id, "reason": decision.reason},
            )
        else:
            self.ledger.append(
                "EXTERNAL_ADJUDICATION_PRESERVED",
                event.claim_id,
                {"event_id": event.event_id, "reason": decision.reason},
            )
        return decision
