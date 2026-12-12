"""Hypothesis Management Engine with strict epistemic status rules."""

import uuid

from faultline.models.hypothesis import (
    EpistemicKind,
    EvidenceItem,
    Hypothesis,
    HypothesisStatus,
)
from faultline.models.investigation import InvestigationState

_STATUS_PRIORITY: dict[HypothesisStatus, int] = {
    HypothesisStatus.CONFIRMED: 5,
    HypothesisStatus.SUPPORTED: 4,
    HypothesisStatus.UNTESTED: 3,
    HypothesisStatus.WEAKENED: 2,
    HypothesisStatus.REJECTED: 1,
}


class HypothesisManager:
    """Manages competing bug hypotheses and evidence updates inside InvestigationState."""

    def __init__(self, state: InvestigationState, *, max_hypotheses: int = 6) -> None:
        self.state = state
        self.max_hypotheses = max_hypotheses

    def add_hypothesis(
        self,
        description: str,
        *,
        proposed_experiment: str | None = None,
        initial_confidence: float = 0.35,
    ) -> Hypothesis:
        """Register a competing hypothesis unless a duplicate description already exists."""
        normalized = description.strip()
        for existing in self.state.hypotheses:
            if existing.description.strip().lower() == normalized.lower():
                return existing

        if len(self.state.hypotheses) >= self.max_hypotheses:
            raise ValueError(f"Maximum competing hypotheses ({self.max_hypotheses}) reached.")

        hyp = Hypothesis(
            hypothesis_id=f"hyp-{uuid.uuid4().hex[:6]}",
            description=normalized,
            status=HypothesisStatus.UNTESTED,
            confidence=max(0.0, min(1.0, initial_confidence)),
            proposed_experiment=proposed_experiment,
        )
        self.state.hypotheses.append(hyp)
        return hyp

    def record_evidence(
        self,
        *,
        kind: EpistemicKind,
        summary: str,
        source_ref: str,
    ) -> EvidenceItem:
        """Append an evidence record tagged with its epistemic provenance."""
        item = EvidenceItem(
            evidence_id=f"ev-{uuid.uuid4().hex[:6]}",
            kind=kind,
            summary=summary,
            source_ref=source_ref,
        )
        self.state.evidence.append(item)
        return item

    def apply_outcome(
        self,
        hypothesis_id: str,
        *,
        supports: bool,
        evidence_id: str,
        evidence_kind: EpistemicKind,
        experiment_result: str,
        confidence_delta: float = 0.25,
    ) -> Hypothesis:
        """Update a hypothesis's evidence links, confidence, and lifecycle status."""
        target = next(
            (h for h in self.state.hypotheses if h.hypothesis_id == hypothesis_id),
            None,
        )
        if target is None:
            raise KeyError(f"Unknown hypothesis_id: {hypothesis_id}")

        target.experiment_result = experiment_result
        if supports:
            if evidence_id not in target.supporting_evidence_ids:
                target.supporting_evidence_ids.append(evidence_id)
            target.confidence = round(min(1.0, target.confidence + abs(confidence_delta)), 3)
        else:
            if evidence_id not in target.contradicting_evidence_ids:
                target.contradicting_evidence_ids.append(evidence_id)
            target.confidence = round(max(0.0, target.confidence - abs(confidence_delta)), 3)

        # Only empirical facts/confirmed findings may promote a hypothesis to CONFIRMED.
        empirical = evidence_kind in {
            EpistemicKind.OBSERVED_FACT,
            EpistemicKind.CONFIRMED_FINDING,
        }
        sup_count = len(target.supporting_evidence_ids)
        con_count = len(target.contradicting_evidence_ids)

        if con_count > sup_count and target.confidence <= 0.2:
            target.status = HypothesisStatus.REJECTED
        elif con_count > 0 and not supports:
            target.status = HypothesisStatus.WEAKENED
        elif empirical and sup_count >= 1 and con_count == 0 and target.confidence >= 0.75:
            target.status = HypothesisStatus.CONFIRMED
        elif sup_count > 0:
            target.status = HypothesisStatus.SUPPORTED

        return target

    def ranked(self) -> list[Hypothesis]:
        """Return hypotheses ordered from strongest confirmed/supported to rejected."""
        return sorted(
            self.state.hypotheses,
            key=lambda h: (_STATUS_PRIORITY[h.status], h.confidence),
            reverse=True,
        )
