"""Data models for FAULTLINE's reproducible evaluation benchmark."""

from enum import StrEnum

from pydantic import BaseModel, Field

from faultline.models.repair import RepairVerdict


class DefectCategory(StrEnum):
    """Nine defect classes represented in the evaluation dataset."""

    LOGIC_ERROR = "logic_error"
    BOUNDARY_CONDITION = "boundary_condition"
    TYPE_ERROR = "type_error"
    RUNTIME_EXCEPTION = "runtime_exception"
    DATA_TRANSFORMATION = "data_transformation"
    STATE_MANAGEMENT = "state_management"
    INTEGRATION_FAILURE = "integration_failure"
    REGRESSION_DEFECT = "regression_defect"
    CONCURRENCY_ISSUE = "concurrency_issue"


class BenchmarkConfigMode(StrEnum):
    """Baseline vs. full FAULTLINE configurations under comparison."""

    A_LIMITED_PROMPT = "A_limited_prompt"
    B_INDEXED_CONTEXT = "B_indexed_context"
    C_FULL_FAULTLINE = "C_full_faultline"


class DefectMutation(BaseModel):
    """Exact clean-to-buggy replacement defining a reproducible seeded defect."""

    file_path: str
    clean_snippet: str
    buggy_snippet: str


class BenchmarkCase(BaseModel):
    """Single reproducible evaluation benchmark case with oracle and ground truth."""

    case_id: str
    category: DefectCategory
    repo_name: str
    bug_description: str
    expected_failure: str
    expected_root_cause_keywords: list[str]
    expected_repair_file: str
    expected_repair_characteristics: str
    files: dict[str, str]
    mutation: DefectMutation


class CaseRunMetric(BaseModel):
    """Observed evaluation outcome for one benchmark case under one configuration."""

    case_id: str
    category: DefectCategory
    config: BenchmarkConfigMode
    reproduced: bool
    root_cause_matched: bool
    hypothesis_score: float = Field(ge=0.0, le=1.0)
    patch_generated: bool
    patch_applied: bool
    patch_verified: bool
    introduced_regression: bool
    verdict: RepairVerdict
    duration_seconds: float = Field(ge=0.0)
    model_calls: int = Field(ge=0)
    tool_calls: int = Field(ge=0)
    peak_memory_kb: float = Field(ge=0.0)


class ConfigAggregateMetrics(BaseModel):
    """Aggregate benchmark metrics for a single configuration."""

    config: BenchmarkConfigMode
    cases_evaluated: int = Field(ge=0)
    bug_reproduction_rate: float = Field(ge=0.0, le=1.0)
    root_cause_accuracy: float = Field(ge=0.0, le=1.0)
    avg_hypothesis_quality: float = Field(ge=0.0, le=1.0)
    patch_application_rate: float = Field(ge=0.0, le=1.0)
    patch_verification_rate: float = Field(ge=0.0, le=1.0)
    regression_rate: float = Field(ge=0.0, le=1.0)
    avg_duration_seconds: float = Field(ge=0.0)
    avg_model_calls: float = Field(ge=0.0)
    avg_tool_calls: float = Field(ge=0.0)
    avg_peak_memory_kb: float = Field(ge=0.0)


class BenchmarkSuiteReport(BaseModel):
    """Honest, reproducible evaluation results across configurations."""

    dataset_size: int = Field(ge=0)
    evaluated_cases: int = Field(ge=0)
    provider: str
    aggregates: list[ConfigAggregateMetrics] = Field(default_factory=list)
    per_case: list[CaseRunMetric] = Field(default_factory=list)
