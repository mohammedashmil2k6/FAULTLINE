"""Hypothesis and epistemic provenance models."""

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class EpistemicKind(StrEnum):
    """Distinguishes verified facts from model-generated guesses."""

    OBSERVED_FACT = "observed_fact"
    INFERENCE = "inference"
    MODEL_HYPOTHESIS = "model_hypothesis"
    CONFIRMED_FINDING = "confirmed_finding"


class HypothesisStatus(StrEnum):
    """Lifecycle status of a competing bug hypothesis."""

    UNTESTED = "untested"
    SUPPORTED = "supported"
    WEAKENED = "weakened"
    REJECTED = "rejected"
    CONFIRMED = "confirmed"


class EvidenceItem(BaseModel):
    """A single recorded piece of investigation evidence."""

    evidence_id: str
    kind: EpistemicKind
    summary: str
    source_ref: str
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Hypothesis(BaseModel):
    """A competing explanation for the reported defect."""

    hypothesis_id: str
    description: str
    status: HypothesisStatus = HypothesisStatus.UNTESTED
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    contradicting_evidence_ids: list[str] = Field(default_factory=list)
    proposed_experiment: str | None = None
    experiment_result: str | None = None
