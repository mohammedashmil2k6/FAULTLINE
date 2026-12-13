"""Benchmark runner comparing A (limited prompt), B (indexed), and C (full FAULTLINE)."""

import tempfile
import time
import tracemalloc
from pathlib import Path

from pydantic import BaseModel, Field

from faultline.agent import InvestigationEngine
from faultline.benchmark.dataset import materialize_case
from faultline.benchmark.models import (
    BenchmarkCase,
    BenchmarkConfigMode,
    BenchmarkSuiteReport,
    CaseRunMetric,
    ConfigAggregateMetrics,
)
from faultline.config import FaultlineSettings
from faultline.execution.runner import parse_pytest_summary
from faultline.interfaces.llm import LLMGenerationError, LLMProvider
from faultline.interfaces.sandbox import ExecutionSandbox
from faultline.models.hypothesis import HypothesisStatus
from faultline.models.repair import PatchCandidate, RepairVerdict
from faultline.repair import DiffValidationError, IndependentVerifier, RepairGenerator
from faultline.repo_intel import analyze_repository


class SingleShotDiagnosis(BaseModel):
    """Structured response schema used for baseline Configs A and B."""

    root_cause: str = Field(min_length=3)
    file_path: str = Field(min_length=1)
    search_text: str = Field(default="")
    replace_text: str = Field(default="")


def _matches_root_cause(text: str | None, keywords: list[str]) -> bool:
    if not text or not keywords:
        return False
    lowered = text.lower()
    hits = sum(1 for kw in keywords if kw.lower() in lowered)
    return hits >= min(2, len(keywords))


def _evaluate_patch(
    repo_dir: Path,
    candidate: PatchCandidate | None,
    verifier: IndependentVerifier,
    expected_failure: str,
) -> tuple[bool, bool, bool, bool, RepairVerdict]:
    """Return (generated, applied, verified, regressed, verdict)."""
    if candidate is None:
        return False, False, False, False, RepairVerdict.INVESTIGATION_INCONCLUSIVE
    res = verifier.verify_patch(
        repo_dir,
        candidate,
        reproduction_targets=[expected_failure],
    )
    verified = res.verdict in {
        RepairVerdict.VERIFIED_REPAIR,
        RepairVerdict.PARTIALLY_VERIFIED_REPAIR,
    }
    return True, res.applied_cleanly, verified, res.regression_count > 0, res.verdict


def _run_config_a(
    repo_dir: Path,
    case: BenchmarkCase,
    llm: LLMProvider,
    verifier: IndependentVerifier,
) -> CaseRunMetric:
    """Config A: Basic LLM prompting with limited context (no index, no experiments)."""
    tracemalloc.start()
    started = time.perf_counter()
    py_files = sorted(
        p for p in repo_dir.rglob("*.py") if "tests" not in p.parts and p.name != "__init__.py"
    )
    snippet = ""
    if py_files:
        lines = py_files[0].read_text(encoding="utf-8", errors="replace").splitlines()[:35]
        rel = py_files[0].relative_to(repo_dir).as_posix()
        snippet = f"File {rel}:\n" + "\n".join(lines)

    model_calls = 0
    root_cause: str | None = None
    candidate: PatchCandidate | None = None
    if llm.provider_name != "deterministic" and llm.is_available():
        model_calls = 1
        prompt = f"Bug: {case.bug_description}\nLimited context:\n{snippet}\nDiagnose and fix."
        try:
            diag = llm.generate_structured(prompt, SingleShotDiagnosis)
            root_cause = f"{diag.root_cause} ({diag.file_path})"
            if diag.search_text and diag.replace_text != diag.search_text:
                candidate = RepairGenerator().propose_from_replacement(
                    repo_dir,
                    file_path=diag.file_path,
                    search_text=diag.search_text,
                    replace_text=diag.replace_text,
                    description="Config A single-shot patch",
                )
        except (LLMGenerationError, FileNotFoundError, DiffValidationError, ValueError):
            pass

    gen, app, ver, reg, verdict = _evaluate_patch(
        repo_dir, candidate, verifier, case.expected_failure
    )
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return CaseRunMetric(
        case_id=case.case_id,
        category=case.category,
        config=BenchmarkConfigMode.A_LIMITED_PROMPT,
        reproduced=False,
        root_cause_matched=_matches_root_cause(root_cause, case.expected_root_cause_keywords),
        hypothesis_score=0.0,
        patch_generated=gen,
        patch_applied=app,
        patch_verified=ver,
        introduced_regression=reg,
        verdict=verdict,
        duration_seconds=round(time.perf_counter() - started, 3),
        model_calls=model_calls,
        tool_calls=0,
        peak_memory_kb=round(peak / 1024.0, 2),
    )


def _run_config_b(
    repo_dir: Path,
    case: BenchmarkCase,
    llm: LLMProvider,
    verifier: IndependentVerifier,
) -> CaseRunMetric:
    """Config B: Repository indexing + ranked relevant context, single-shot without loop."""
    tracemalloc.start()
    started = time.perf_counter()
    analysis, _ = analyze_repository(repo_dir, query=case.bug_description)
    top_files = [c.file_path for c in analysis.relevant_candidates if not c.is_test][:2]
    context_parts: list[str] = []
    for rel in top_files:
        text = (repo_dir / rel).read_text(encoding="utf-8", errors="replace").splitlines()[:100]
        context_parts.append(f"--- {rel} ---\n" + "\n".join(text))

    # Deterministic indexed localization summary even when no LLM server is running.
    indexed_summary = (
        f"Indexed files: {', '.join(top_files)}; "
        f"symbols: {', '.join(s for c in analysis.relevant_candidates for s in c.matched_symbols)}"
    )
    model_calls = 0
    root_cause: str | None = indexed_summary
    candidate: PatchCandidate | None = None

    if llm.provider_name != "deterministic" and llm.is_available():
        model_calls = 1
        prompt = (
            f"Bug: {case.bug_description}\n"
            f"Summary: {analysis.repo_map.summary}\n"
            + "\n".join(context_parts)
            + "\nDiagnose root cause and propose minimal fix."
        )
        try:
            diag = llm.generate_structured(prompt, SingleShotDiagnosis)
            root_cause = f"{diag.root_cause} ({diag.file_path}) {indexed_summary}"
            if diag.search_text and diag.replace_text != diag.search_text:
                candidate = RepairGenerator().propose_from_replacement(
                    repo_dir,
                    file_path=diag.file_path,
                    search_text=diag.search_text,
                    replace_text=diag.replace_text,
                    description="Config B indexed single-shot patch",
                )
        except (LLMGenerationError, FileNotFoundError, DiffValidationError, ValueError):
            pass

    gen, app, ver, reg, verdict = _evaluate_patch(
        repo_dir, candidate, verifier, case.expected_failure
    )
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return CaseRunMetric(
        case_id=case.case_id,
        category=case.category,
        config=BenchmarkConfigMode.B_INDEXED_CONTEXT,
        reproduced=False,
        root_cause_matched=_matches_root_cause(root_cause, case.expected_root_cause_keywords),
        hypothesis_score=0.2 if top_files else 0.0,
        patch_generated=gen,
        patch_applied=app,
        patch_verified=ver,
        introduced_regression=reg,
        verdict=verdict,
        duration_seconds=round(time.perf_counter() - started, 3),
        model_calls=model_calls,
        tool_calls=1,
        peak_memory_kb=round(peak / 1024.0, 2),
    )


def _run_config_c(
    repo_dir: Path,
    case: BenchmarkCase,
    llm: LLMProvider,
    sandbox: ExecutionSandbox,
    settings: FaultlineSettings,
) -> CaseRunMetric:
    """Config C: Full FAULTLINE workflow with experiments, tracing, and verification."""
    tracemalloc.start()
    started = time.perf_counter()
    engine = InvestigationEngine(settings=settings, sandbox=sandbox, llm=llm)
    state, report = engine.investigate(
        repo_dir,
        case.bug_description,
        attempt_repair=True,
    )
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    reproduced = False
    for exp in state.experiments:
        summary = parse_pytest_summary(exp.execution.stdout, exp.execution.stderr)
        if exp.execution.exit_code != 0 or case.expected_failure in summary.failed_node_ids:
            reproduced = True
            break

    rc_blob = " ".join(
        filter(
            None,
            [
                report.root_cause,
                *state.relevant_files,
                *state.relevant_symbols,
                *state.root_cause_candidates,
            ],
        )
    )
    hyp_scores = [
        (
            1.0
            if h.status == HypothesisStatus.CONFIRMED
            else 0.7
            if h.status == HypothesisStatus.SUPPORTED
            else 0.3
        )
        for h in state.hypotheses
    ]
    hyp_quality = round(max(hyp_scores) if hyp_scores else 0.0, 3)

    patch_generated = len(state.candidate_patches) > 0
    patch_applied = any(
        p.verification is not None and p.verification.applied_cleanly
        for p in state.candidate_patches
    )
    patch_verified = report.verification_verdict in {
        RepairVerdict.VERIFIED_REPAIR,
        RepairVerdict.PARTIALLY_VERIFIED_REPAIR,
    }
    introduced_reg = any(
        p.verification is not None and p.verification.regression_count > 0
        for p in state.candidate_patches
    )
    tool_calls = len(state.experiments) + sum(
        1 for entry in state.audit_log if entry.action.startswith(("tool:", "analyze_repository"))
    )

    return CaseRunMetric(
        case_id=case.case_id,
        category=case.category,
        config=BenchmarkConfigMode.C_FULL_FAULTLINE,
        reproduced=reproduced,
        root_cause_matched=_matches_root_cause(rc_blob, case.expected_root_cause_keywords),
        hypothesis_score=hyp_quality,
        patch_generated=patch_generated,
        patch_applied=patch_applied,
        patch_verified=patch_verified,
        introduced_regression=introduced_reg,
        verdict=report.verification_verdict,
        duration_seconds=round(time.perf_counter() - started, 3),
        model_calls=state.model_calls_used,
        tool_calls=tool_calls,
        peak_memory_kb=round(peak / 1024.0, 2),
    )


def _aggregate(config: BenchmarkConfigMode, rows: list[CaseRunMetric]) -> ConfigAggregateMetrics:
    n = len(rows)
    if n == 0:
        return ConfigAggregateMetrics(
            config=config,
            cases_evaluated=0,
            bug_reproduction_rate=0.0,
            root_cause_accuracy=0.0,
            avg_hypothesis_quality=0.0,
            patch_application_rate=0.0,
            patch_verification_rate=0.0,
            regression_rate=0.0,
            avg_duration_seconds=0.0,
            avg_model_calls=0.0,
            avg_tool_calls=0.0,
            avg_peak_memory_kb=0.0,
        )
    return ConfigAggregateMetrics(
        config=config,
        cases_evaluated=n,
        bug_reproduction_rate=round(sum(1 for r in rows if r.reproduced) / n, 3),
        root_cause_accuracy=round(sum(1 for r in rows if r.root_cause_matched) / n, 3),
        avg_hypothesis_quality=round(sum(r.hypothesis_score for r in rows) / n, 3),
        patch_application_rate=round(sum(1 for r in rows if r.patch_applied) / n, 3),
        patch_verification_rate=round(sum(1 for r in rows if r.patch_verified) / n, 3),
        regression_rate=round(sum(1 for r in rows if r.introduced_regression) / n, 3),
        avg_duration_seconds=round(sum(r.duration_seconds for r in rows) / n, 3),
        avg_model_calls=round(sum(r.model_calls for r in rows) / n, 3),
        avg_tool_calls=round(sum(r.tool_calls for r in rows) / n, 3),
        avg_peak_memory_kb=round(sum(r.peak_memory_kb for r in rows) / n, 2),
    )


class BenchmarkRunner:
    """Executes benchmark cases across Configs A, B, and C without fabricating numbers."""

    def __init__(
        self,
        *,
        settings: FaultlineSettings,
        sandbox: ExecutionSandbox,
        llm: LLMProvider,
    ) -> None:
        self.settings = settings
        self.sandbox = sandbox
        self.llm = llm
        self.verifier = IndependentVerifier(
            sandbox,
            timeout_seconds=settings.budget.command_timeout_seconds,
        )

    def run_suite(
        self,
        cases: list[BenchmarkCase],
        *,
        configs: list[BenchmarkConfigMode] | None = None,
        total_dataset_size: int | None = None,
    ) -> BenchmarkSuiteReport:
        """Materialize each case into a fresh temp repo and run requested configurations."""
        selected_configs = configs or [
            BenchmarkConfigMode.A_LIMITED_PROMPT,
            BenchmarkConfigMode.B_INDEXED_CONTEXT,
            BenchmarkConfigMode.C_FULL_FAULTLINE,
        ]
        per_case: list[CaseRunMetric] = []

        for case in cases:
            with tempfile.TemporaryDirectory(prefix=f"faultline_{case.case_id}_") as tmp_dir:
                repo_dir = materialize_case(
                    case, Path(tmp_dir) / case.repo_name, inject_defect=True
                )
                for cfg in selected_configs:
                    if cfg == BenchmarkConfigMode.A_LIMITED_PROMPT:
                        per_case.append(_run_config_a(repo_dir, case, self.llm, self.verifier))
                    elif cfg == BenchmarkConfigMode.B_INDEXED_CONTEXT:
                        per_case.append(_run_config_b(repo_dir, case, self.llm, self.verifier))
                    else:
                        per_case.append(
                            _run_config_c(repo_dir, case, self.llm, self.sandbox, self.settings)
                        )

        aggregates = [
            _aggregate(cfg, [r for r in per_case if r.config == cfg])
            for cfg in selected_configs
        ]
        return BenchmarkSuiteReport(
            dataset_size=total_dataset_size or len(cases),
            evaluated_cases=len(cases),
            provider=self.llm.provider_name,
            aggregates=aggregates,
            per_case=per_case,
        )


def format_markdown_report(report: BenchmarkSuiteReport) -> str:
    """Format observed benchmark metrics into a clean Markdown comparison table."""
    lines = [
        "# FAULTLINE Evaluation Benchmark Report",
        "",
        f"- **Dataset size:** {report.dataset_size} seeded Python defects",
        f"- **Cases evaluated:** {report.evaluated_cases}",
        f"- **LLM provider:** `{report.provider}`",
        "",
        "| Configuration | Repro Rate | Root Cause Acc | Hyp Quality | "
        "Patch Apply | Patch Verify | Regression Rate | Avg Sec | Avg LLM Calls | Avg Tools |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for agg in report.aggregates:
        lines.append(
            f"| `{agg.config}` | {agg.bug_reproduction_rate:.1%} | "
            f"{agg.root_cause_accuracy:.1%} | {agg.avg_hypothesis_quality:.2f} | "
            f"{agg.patch_application_rate:.1%} | {agg.patch_verification_rate:.1%} | "
            f"{agg.regression_rate:.1%} | {agg.avg_duration_seconds:.2f}s | "
            f"{agg.avg_model_calls:.1f} | {agg.avg_tool_calls:.1f} |"
        )
    return "\n".join(lines) + "\n"
