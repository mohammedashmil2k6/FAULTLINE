"""Experiment execution runner, pytest output parser, and history comparison."""

import re
import uuid
from pathlib import Path

from pydantic import BaseModel, Field

from faultline.interfaces.sandbox import ExecutionSandbox
from faultline.models.experiment import ExperimentRecord
from faultline.models.repository import TestTarget
from faultline.repo_intel import analyze_repository

_SUMMARY_COUNT_RE = re.compile(r"(\d+)\s+(passed|failed|errors?|skipped)")
_FAILURE_LINE_RE = re.compile(r"^(?:FAILED|ERROR)\s+([^\s]+)")


class PytestSummary(BaseModel):
    """Structured summary parsed deterministically from pytest output."""

    passed: int = Field(default=0, ge=0)
    failed: int = Field(default=0, ge=0)
    errors: int = Field(default=0, ge=0)
    skipped: int = Field(default=0, ge=0)
    failed_node_ids: list[str] = Field(default_factory=list)


class ExperimentComparison(BaseModel):
    """Objective diff between two recorded experiment runs."""

    baseline_id: str
    candidate_id: str
    baseline_exit_code: int
    candidate_exit_code: int
    fixed_tests: list[str] = Field(default_factory=list)
    regressed_tests: list[str] = Field(default_factory=list)
    still_failing_tests: list[str] = Field(default_factory=list)
    duration_delta_seconds: float


def parse_pytest_summary(stdout: str, stderr: str = "") -> PytestSummary:
    """Parse pass/fail counts and failing node IDs from pytest output."""
    combined = "\n".join(part for part in (stdout, stderr) if part)
    failed_nodes: list[str] = []
    seen_nodes: set[str] = set()
    counts = {"passed": 0, "failed": 0, "errors": 0, "skipped": 0}

    for raw_line in combined.splitlines():
        line = raw_line.strip()
        node_match = _FAILURE_LINE_RE.match(line)
        if node_match:
            node_id = node_match.group(1)
            if node_id not in seen_nodes:
                seen_nodes.add(node_id)
                failed_nodes.append(node_id)

    # Check the last lines for pytest's summary line (e.g. "1 failed, 2 passed in 0.12s").
    for raw_line in reversed(combined.splitlines()):
        matches = _SUMMARY_COUNT_RE.findall(raw_line)
        if matches:
            for count_str, label in matches:
                normalized = "errors" if label.startswith("error") else label
                counts[normalized] = int(count_str)
            break

    return PytestSummary(
        passed=counts["passed"],
        failed=counts["failed"],
        errors=counts["errors"],
        skipped=counts["skipped"],
        failed_node_ids=failed_nodes,
    )


def _summarize_conclusion(exit_code: int, timed_out: bool, summary: PytestSummary) -> str:
    """Create a concise factual conclusion from an execution result."""
    if timed_out:
        return "Execution timed out before pytest completed."
    if exit_code == 0:
        return f"Passed ({summary.passed} passed, {summary.skipped} skipped)."
    if exit_code == 5:
        return "No tests collected (exit code 5)."
    if summary.failed_node_ids:
        failing = ", ".join(summary.failed_node_ids[:5])
        return (
            f"Failed (exit code {exit_code}: {summary.failed} failed, "
            f"{summary.errors} errors). Failing: {failing}."
        )
    return f"Command exited with code {exit_code}."


class ExperimentRunner:
    """Coordinates sandboxed test runs and tracks structured ExperimentRecord history."""

    def __init__(self, sandbox: ExecutionSandbox, *, timeout_seconds: int = 60) -> None:
        self.sandbox = sandbox
        self.timeout_seconds = timeout_seconds
        self._history: list[ExperimentRecord] = []

    @property
    def history(self) -> list[ExperimentRecord]:
        """Return recorded experiments in chronological order."""
        return list(self._history)

    def discover_tests(self, repo_path: Path) -> list[TestTarget]:
        """Discover static test targets in repo_path without executing untrusted code."""
        report, _ = analyze_repository(repo_path)
        return report.repo_map.test_targets

    def run_pytest_experiment(
        self,
        repo_path: Path,
        *,
        objective: str,
        targets: list[str] | None = None,
        hypothesis_id: str | None = None,
    ) -> ExperimentRecord:
        """Execute a controlled pytest run in the configured sandbox and store the record."""
        execution = self.sandbox.run_pytest(
            repo_path,
            targets=targets,
            timeout_seconds=self.timeout_seconds,
        )
        summary = parse_pytest_summary(execution.stdout, execution.stderr)
        target_desc = " ".join(targets) if targets else "<full suite>"
        record = ExperimentRecord(
            experiment_id=f"exp-{uuid.uuid4().hex[:8]}",
            objective=objective,
            hypothesis_id=hypothesis_id,
            command_description=f"pytest {target_desc}",
            execution=execution,
            conclusion=_summarize_conclusion(execution.exit_code, execution.timed_out, summary),
        )
        self._history.append(record)
        return record

    def run_baseline(self, repo_path: Path) -> ExperimentRecord:
        """Run the full unmodified repository test suite as a baseline."""
        return self.run_pytest_experiment(
            repo_path,
            objective="Establish unmodified repository baseline test results.",
            targets=None,
        )

    def compare_experiments(self, baseline_id: str, candidate_id: str) -> ExperimentComparison:
        """Compare two stored experiments to identify fixes and regressions."""
        by_id = {rec.experiment_id: rec for rec in self._history}
        if baseline_id not in by_id:
            raise KeyError(f"Unknown baseline experiment ID: {baseline_id}")
        if candidate_id not in by_id:
            raise KeyError(f"Unknown candidate experiment ID: {candidate_id}")

        base = by_id[baseline_id]
        cand = by_id[candidate_id]
        base_failed = set(
            parse_pytest_summary(base.execution.stdout, base.execution.stderr).failed_node_ids
        )
        cand_failed = set(
            parse_pytest_summary(cand.execution.stdout, cand.execution.stderr).failed_node_ids
        )

        return ExperimentComparison(
            baseline_id=baseline_id,
            candidate_id=candidate_id,
            baseline_exit_code=base.execution.exit_code,
            candidate_exit_code=cand.execution.exit_code,
            fixed_tests=sorted(base_failed - cand_failed),
            regressed_tests=sorted(cand_failed - base_failed),
            still_failing_tests=sorted(base_failed & cand_failed),
            duration_delta_seconds=round(
                cand.execution.duration_seconds - base.execution.duration_seconds, 3
            ),
        )
