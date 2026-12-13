"""Pydantic request and response schemas for the FAULTLINE FastAPI backend."""

from typing import Literal

from pydantic import BaseModel, Field

from faultline.memory.sqlite_store import InvestigationSummary
from faultline.models import (
    EngineeringReport,
    InvestigationState,
    RepairVerdict,
    VerificationResult,
)
from faultline.repo_intel import RepoAnalysisReport
from faultline.tracing import ExecutionTrace


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    docker_available: bool
    default_provider: str
    default_model: str


class StartInvestigationRequest(BaseModel):
    repo_path: str = Field(min_length=1)
    bug_description: str = Field(min_length=3)
    initial_error: str | None = None
    provider: Literal["deterministic", "ollama", "llamacpp"] | None = None
    model_name: str | None = None
    attempt_repair: bool = False
    allow_host_fallback: bool = False


class StartInvestigationResponse(BaseModel):
    investigation_id: str
    status: Literal["queued", "running", "completed", "failed"]


class InvestigationDetailResponse(BaseModel):
    investigation_id: str
    status: Literal["queued", "running", "completed", "failed"]
    error_message: str | None = None
    state: InvestigationState | None = None
    report: EngineeringReport | None = None
    traces: dict[str, ExecutionTrace] = Field(default_factory=dict)


class DashboardOverviewResponse(BaseModel):
    total_investigations: int = Field(ge=0)
    verified_repairs: int = Field(ge=0)
    partially_verified_repairs: int = Field(ge=0)
    inconclusive_or_rejected: int = Field(ge=0)
    active_jobs: int = Field(ge=0)
    recent: list[InvestigationSummary] = Field(default_factory=list)


class RepoAnalyzeRequest(BaseModel):
    repo_path: str = Field(min_length=1)
    query: str | None = None


class RepoAnalyzeResponse(BaseModel):
    analysis: RepoAnalysisReport


class RepoFileRequest(BaseModel):
    repo_path: str = Field(min_length=1)
    file_path: str = Field(min_length=1)
    start_line: int = Field(default=1, ge=1)
    end_line: int = Field(default=200, ge=1)


class RepoFileResponse(BaseModel):
    file_path: str
    start_line: int
    end_line: int
    total_lines: int
    content: str


class VerifyPatchRequest(BaseModel):
    repo_path: str = Field(min_length=1)
    unified_diff: str = Field(min_length=1)
    description: str = "Submitted candidate patch"
    reproduction_targets: list[str] | None = None
    allow_host_fallback: bool = False


class VerifyPatchResponse(BaseModel):
    verification: VerificationResult


class HistorySearchResponse(BaseModel):
    results: list[EngineeringReport]
    verdicts_count: dict[RepairVerdict, int] = Field(default_factory=dict)
