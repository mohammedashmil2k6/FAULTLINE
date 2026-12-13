"""Unit and integration tests for Phase 8 reproducible evaluation benchmark."""

import ast
import json
from pathlib import Path
from typing import TypeVar

import pytest
from pydantic import BaseModel

from faultline.benchmark import (
    BenchmarkConfigMode,
    BenchmarkRunner,
    DefectCategory,
    build_benchmark_dataset,
    format_markdown_report,
    materialize_case,
)
from faultline.benchmark.runner import SingleShotDiagnosis
from faultline.cli import main
from faultline.config import ExecutionBudgetConfig, FaultlineSettings, LLMConfig
from faultline.execution import DockerExecutionSandbox, UntrustedHostFallbackSandbox
from faultline.interfaces import DeterministicFallbackProvider

TModel = TypeVar("TModel", bound=BaseModel)


def test_benchmark_dataset_covers_54_cases_and_all_9_categories(tmp_path: Path) -> None:
    dataset = build_benchmark_dataset()
    assert len(dataset) == 54
    assert len({c.case_id for c in dataset}) == 54
    categories = {c.category for c in dataset}
    assert categories == set(DefectCategory)

    # Every single case must materialize cleanly with valid Python AST in both clean & buggy states.
    for case in dataset:
        clean_dir = materialize_case(case, tmp_path / "clean" / case.case_id, inject_defect=False)
        buggy_dir = materialize_case(case, tmp_path / "buggy" / case.case_id, inject_defect=True)
        for root in (clean_dir, buggy_dir):
            for py_file in root.rglob("*.py"):
                ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))


def test_representative_oracles_pass_clean_and_fail_defective(tmp_path: Path) -> None:
    dataset = build_benchmark_dataset()
    # Pick 1 case from each of the 9 categories plus previously weak-oracle cases.
    seen_cats: set[DefectCategory] = set()
    samples = []
    extra_ids = {"bench-009", "bench-012", "bench-017", "bench-034"}
    for case in dataset:
        if case.category not in seen_cats or case.case_id in extra_ids:
            seen_cats.add(case.category)
            samples.append(case)

    sb = UntrustedHostFallbackSandbox(allow_fallback=True)
    for case in samples:
        clean_dir = materialize_case(case, tmp_path / f"{case.case_id}_clean", inject_defect=False)
        buggy_dir = materialize_case(case, tmp_path / f"{case.case_id}_buggy", inject_defect=True)

        clean_res = sb.run_pytest(clean_dir, timeout_seconds=20)
        assert clean_res.exit_code == 0, f"{case.case_id} clean oracle failed"

        buggy_res = sb.run_pytest(
            buggy_dir, targets=[case.expected_failure], timeout_seconds=20
        )
        assert buggy_res.exit_code != 0, f"{case.case_id} defective test unexpectedly passed"


class _BenchFakeLLM:
    @property
    def provider_name(self) -> str:
        return "ollama:fake-bench"

    def is_available(self) -> bool:
        return True

    def generate_structured(
        self,
        prompt: str,
        response_schema: type[TModel],
        *,
        system_prompt: str | None = None,
    ) -> TModel:
        if response_schema is SingleShotDiagnosis:
            # Return a plausible but slightly wrong edit when context is limited.
            if "Limited context" in prompt:
                return SingleShotDiagnosis(
                    root_cause="Unknown issue",
                    file_path="src/commerce/cart.py",
                )  # type: ignore[return-value]
            return SingleShotDiagnosis(
                root_cause="apply_discount in pricing.py applies rate twice",
                file_path="src/commerce/pricing.py",
                search_text="    return round(total * (1.0 - rate) * (1.0 - rate), 2)",
                replace_text="    return round(total * (1.0 - rate), 2)",
            )  # type: ignore[return-value]
        raise AssertionError(f"Unexpected schema {response_schema}")


def test_benchmark_runner_and_cli_compare_configs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: object
) -> None:
    dataset = build_benchmark_dataset()
    subset = dataset[:2]
    settings = FaultlineSettings(
        llm=LLMConfig(provider="deterministic"),
        budget=ExecutionBudgetConfig(allow_untrusted_host_fallback=True),
    )
    runner = BenchmarkRunner(
        settings=settings,
        sandbox=UntrustedHostFallbackSandbox(allow_fallback=True),
        llm=DeterministicFallbackProvider(),
    )
    report = runner.run_suite(
        subset,
        configs=[
            BenchmarkConfigMode.A_LIMITED_PROMPT,
            BenchmarkConfigMode.B_INDEXED_CONTEXT,
            BenchmarkConfigMode.C_FULL_FAULTLINE,
        ],
        total_dataset_size=len(dataset),
    )
    assert report.dataset_size == 54
    assert report.evaluated_cases == 2
    assert len(report.aggregates) == 3

    by_cfg = {a.config: a for a in report.aggregates}
    assert by_cfg[BenchmarkConfigMode.A_LIMITED_PROMPT].bug_reproduction_rate == 0.0
    assert by_cfg[BenchmarkConfigMode.C_FULL_FAULTLINE].bug_reproduction_rate == 1.0
    assert by_cfg[BenchmarkConfigMode.C_FULL_FAULTLINE].avg_tool_calls > 0.0

    md = format_markdown_report(report)
    assert "C_full_faultline" in md

    # Verify CLI `faultline benchmark --limit 1 --json`
    monkeypatch.setattr(DockerExecutionSandbox, "is_available", lambda self: False)
    code = main(
        [
            "benchmark",
            "--limit",
            "1",
            "--category",
            "logic_error",
            "--allow-host-fallback",
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert payload["evaluated_cases"] == 1
    assert payload["dataset_size"] == 54
