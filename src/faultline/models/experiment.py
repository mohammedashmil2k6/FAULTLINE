"""Experiment execution and runtime observability models."""

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class ExecutionEnvironment(StrEnum):
    """Identifies the isolation guarantee of an execution run."""

    DOCKER_ISOLATED = "docker_isolated"
    UNTRUSTED_HOST_FALLBACK = "untrusted_host_fallback"


class ExecutionResult(BaseModel):
    """Raw outcome of a controlled command or pytest execution."""

    exit_code: int
    stdout: str = ""
    stderr: str = ""
    duration_seconds: float = Field(ge=0.0)
    timed_out: bool = False
    environment: ExecutionEnvironment


class TraceSummary(BaseModel):
    """Bounded summary of runtime trace observations."""

    captured_calls: int = Field(default=0, ge=0)
    exceptions: list[str] = Field(default_factory=list)
    redacted_keys_count: int = Field(default=0, ge=0)
    truncated: bool = False


class ExperimentRecord(BaseModel):
    """Structured record of one controlled experiment."""

    experiment_id: str
    objective: str
    hypothesis_id: str | None = None
    command_description: str
    execution: ExecutionResult
    trace_summary: TraceSummary | None = None
    conclusion: str = ""
    executed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
