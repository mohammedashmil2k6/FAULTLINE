"""Phase 8: Reproducible Evaluation Benchmark and Configuration Comparison."""

from faultline.benchmark.dataset import build_benchmark_dataset, materialize_case
from faultline.benchmark.models import (
    BenchmarkCase,
    BenchmarkConfigMode,
    BenchmarkSuiteReport,
    CaseRunMetric,
    ConfigAggregateMetrics,
    DefectCategory,
    DefectMutation,
)
from faultline.benchmark.runner import BenchmarkRunner, format_markdown_report

__all__ = [
    "BenchmarkCase",
    "BenchmarkConfigMode",
    "BenchmarkRunner",
    "BenchmarkSuiteReport",
    "CaseRunMetric",
    "ConfigAggregateMetrics",
    "DefectCategory",
    "DefectMutation",
    "build_benchmark_dataset",
    "format_markdown_report",
    "materialize_case",
]
