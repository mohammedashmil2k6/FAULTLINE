"""Core investigation state machine and engineering report models."""

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from faultline.models.experiment import ExperimentRecord
from faultline.models.hypothesis import EvidenceItem, Hypothesis
from faultline.models.repair import PatchCandidate, RepairVerdict


class InvestigationPhase(StrEnum):
    """Explicit bounded workflow stages."""

    OBSERVE = "observe"
    HYPOTHESIZE = "hypothesize"
    SELECT_EXPERIMENT = "select_experiment"
    EXECUTE_EXPERIMENT = "execute_experiment"
    COLLECT_EVIDENCE = "collect_evidence"
    UPDATE_HYPOTHESES = "update_hypotheses"
    IDENTIFY_ROOT_CAUSE = "identify_root_cause"
    GENERATE_PATCH = "generate_patch"
    VERIFY_PATCH = "verify_patch"
    REPORT = "report"
    HALTED = "halted"


class StoppingReason(StrEnum):
    """Explicit reason an investigation terminated."""

    VERIFIED_REPAIR_FOUND = "verified_repair_found"
    REASONING_CONCLUDED = "reasoning_concluded"
    DETERMINISTIC_COMPLETE = "deterministic_complete"
    MAX_ITERATIONS_REACHED = "max_iterations_reached"
    MAX_DURATION_REACHED = "max_duration_reached"
    MAX_MODEL_CALLS_REACHED = "max_model_calls_reached"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    ERROR = "error"


class AuditEntry(BaseModel):
    """Auditable event recorded during an investigation."""

    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    phase: InvestigationPhase
    action: str
    detail: str


class InvestigationState(BaseModel):
    """Persistent state of a single debugging investigation."""

    investigation_id: str
    repository_path: str
    bug_description: str
    initial_error: str | None = None
    phase: InvestigationPhase = InvestigationPhase.OBSERVE
    iteration: int = Field(default=0, ge=0)
    model_calls_used: int = Field(default=0, ge=0)
    relevant_files: list[str] = Field(default_factory=list)
    relevant_symbols: list[str] = Field(default_factory=list)
    hypotheses: list[Hypothesis] = Field(default_factory=list)
    experiments: list[ExperimentRecord] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    candidate_patches: list[PatchCandidate] = Field(default_factory=list)
    root_cause_candidates: list[str] = Field(default_factory=list)
    stopping_reason: StoppingReason | None = None
    audit_log: list[AuditEntry] = Field(default_factory=list)
    started_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class EngineeringReport(BaseModel):
    """Final evidence-backed output presented to the developer."""

    investigation_id: str
    bug_summary: str
    root_cause: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    evidence_summary: list[str] = Field(default_factory=list)
    experiments_run: int = Field(default=0, ge=0)
    proposed_repair_diff: str | None = None
    verification_verdict: RepairVerdict = RepairVerdict.INVESTIGATION_INCONCLUSIVE
    remaining_uncertainty: list[str] = Field(default_factory=list)
