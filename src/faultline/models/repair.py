"""Patch generation and independent verification models."""

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class RepairVerdict(StrEnum):
    """Independent verification status, strictly separate from LLM confidence."""

    VERIFIED_REPAIR = "verified_repair"
    PARTIALLY_VERIFIED_REPAIR = "partially_verified_repair"
    UNVERIFIED_CANDIDATE = "unverified_candidate"
    REJECTED_REPAIR = "rejected_repair"
    INVESTIGATION_INCONCLUSIVE = "investigation_inconclusive"


class VerificationResult(BaseModel):
    """Objective outcome from running a patch in an isolated working copy."""

    patch_id: str
    applied_cleanly: bool
    reproduction_passed: bool | None = None
    existing_tests_passed: bool | None = None
    regression_count: int = Field(default=0, ge=0)
    syntax_ok: bool = False
    static_checks_ok: bool = False
    verdict: RepairVerdict = RepairVerdict.UNVERIFIED_CANDIDATE
    failure_reasons: list[str] = Field(default_factory=list)


class PatchCandidate(BaseModel):
    """Proposed Git-compatible code repair."""

    patch_id: str
    description: str
    target_files: list[str] = Field(default_factory=list)
    unified_diff: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    verification: VerificationResult | None = None
