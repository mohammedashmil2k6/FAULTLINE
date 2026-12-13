"""End-to-end tests for Phase 4 InvestigationEngine and `faultline investigate` CLI."""

import json
from pathlib import Path
from typing import TypeVar

import pytest
from pydantic import BaseModel

from faultline.agent import InvestigationEngine
from faultline.agent.engine import (
    HypothesisBatch,
    NextActionDecision,
    OutcomeEvaluation,
    ProposedHypothesisItem,
    RootCauseSynthesis,
)
from faultline.cli import main
from faultline.config import ExecutionBudgetConfig, FaultlineSettings, LLMConfig
from faultline.execution import DockerExecutionSandbox, UntrustedHostFallbackSandbox
from faultline.interfaces import DeterministicFallbackProvider
from faultline.models import InvestigationPhase, StoppingReason

TModel = TypeVar("TModel", bound=BaseModel)


class _FakeLocalLLM:
    def __init__(self) -> None:
        self.calls = 0

    @property
    def provider_name(self) -> str:
        return "ollama:fake-3b"

    def is_available(self) -> bool:
        return True

    def generate_structured(
        self,
        prompt: str,
        response_schema: type[TModel],
        *,
        system_prompt: str | None = None,
    ) -> TModel:
        self.calls += 1
        if response_schema is HypothesisBatch:
            return HypothesisBatch(
                hypotheses=[
                    ProposedHypothesisItem(
                        description="Discount rate is applied twice in apply_discount.",
                        proposed_experiment="Inspect src/cart.py and run test_cart.py",
                        initial_confidence=0.5,
                    ),
                    ProposedHypothesisItem(
                        description="Rounding error causes 1-cent mismatch.",
                        proposed_experiment="Check rounding precision.",
                        initial_confidence=0.25,
                    ),
                ]
            )  # type: ignore[return-value]
        if response_schema is NextActionDecision:
            if self.calls == 2:
                return NextActionDecision(
                    action="inspect_file",
                    file_path="src/cart.py",
                    start_line=1,
                    end_line=20,
                    rationale="Verify discount calculation in cart.py",
                )  # type: ignore[return-value]
            return NextActionDecision(
                action="conclude",
                rationale="Root cause verified in src/cart.py",
            )  # type: ignore[return-value]
        if response_schema is OutcomeEvaluation:
            return OutcomeEvaluation(
                supports_hypothesis=True,
                confidence_delta=0.3,
                summary="cart.py multiplies by (1 - rate) twice.",
            )  # type: ignore[return-value]
        if response_schema is RootCauseSynthesis:
            return RootCauseSynthesis(
                root_cause="apply_discount multiplies subtotal by (1 - rate) twice.",
                remaining_uncertainty=[],
            )  # type: ignore[return-value]
        raise AssertionError(f"Unexpected schema: {response_schema}")


def _create_buggy_cart_repo(root: Path, *, passing_tests: bool = False) -> Path:
    (root / "src").mkdir()
    (root / "tests").mkdir()
    (root / "src" / "cart.py").write_text(
        "def apply_discount(total: float, rate: float) -> float:\n"
        "    return total * (1.0 - rate) * (1.0 - rate)\n",
        encoding="utf-8",
    )
    expected = "81.0" if passing_tests else "90.0"
    (root / "tests" / "test_cart.py").write_text(
        "from cart import apply_discount\n\n"
        "def test_apply_discount() -> None:\n"
        f"    assert apply_discount(100.0, 0.1) == {expected}\n",
        encoding="utf-8",
    )
    return root


def test_deterministic_investigation_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: object
) -> None:
    repo = _create_buggy_cart_repo(tmp_path)
    settings = FaultlineSettings(
        budget=ExecutionBudgetConfig(allow_untrusted_host_fallback=True, max_iterations=4)
    )
    engine = InvestigationEngine(
        settings=settings,
        sandbox=UntrustedHostFallbackSandbox(allow_fallback=True),
        llm=DeterministicFallbackProvider(),
    )
    state, report = engine.investigate(
        repo,
        "apply_discount gives wrong total when discount is applied",
        initial_error="AssertionError: 81.0 != 90.0",
    )

    assert state.phase == InvestigationPhase.REPORT
    assert state.stopping_reason == StoppingReason.DETERMINISTIC_COMPLETE
    assert len(state.hypotheses) == 2
    assert "src/cart.py" in state.hypotheses[0].description
    assert len(state.experiments) == 1
    assert state.model_calls_used == 0
    assert report.experiments_run == 1
    assert 0.6 <= report.confidence <= 0.75
    assert any("observed_fact" in item for item in report.evidence_summary)

    # Verify CLI `faultline investigate --json` (isolated DB so real .faultline.db stays clean).
    monkeypatch.setattr(DockerExecutionSandbox, "is_available", lambda self: False)
    exit_code = main(
        [
            "investigate",
            str(repo),
            "--bug",
            "apply_discount gives wrong total",
            "--db-path",
            str(tmp_path / "cli_test.db"),
            "--allow-host-fallback",
            "--json",
        ]
    )
    assert exit_code == 0
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    payload = json.loads(captured.out)
    assert payload["report"]["experiments_run"] == 1
    assert len(payload["state"]["audit_log"]) >= 2


def test_ai_guided_investigation_enforces_bounds_and_synthesizes(tmp_path: Path) -> None:
    repo = _create_buggy_cart_repo(tmp_path)
    settings = FaultlineSettings(
        llm=LLMConfig(provider="ollama"),
        budget=ExecutionBudgetConfig(
            allow_untrusted_host_fallback=True,
            max_iterations=5,
            max_model_calls=10,
        ),
    )
    fake_llm = _FakeLocalLLM()
    engine = InvestigationEngine(
        settings=settings,
        sandbox=UntrustedHostFallbackSandbox(allow_fallback=True),
        llm=fake_llm,
    )
    state, report = engine.investigate(repo, "Discount applied twice in cart")

    assert state.model_calls_used <= settings.budget.max_model_calls
    assert state.iteration <= settings.budget.max_iterations
    assert "multiplies subtotal by (1 - rate) twice" in (report.root_cause or "")
    assert len(state.hypotheses) == 2


def test_insufficient_evidence_reported_when_bug_not_reproduced(tmp_path: Path) -> None:
    repo = _create_buggy_cart_repo(tmp_path, passing_tests=True)
    settings = FaultlineSettings(
        budget=ExecutionBudgetConfig(allow_untrusted_host_fallback=True)
    )
    engine = InvestigationEngine(
        settings=settings,
        sandbox=UntrustedHostFallbackSandbox(allow_fallback=True),
        llm=DeterministicFallbackProvider(),
    )
    state, report = engine.investigate(repo, "Intermittent discount mismatch")
    assert state.stopping_reason == StoppingReason.INSUFFICIENT_EVIDENCE
    assert any("No existing test failed" in item for item in report.remaining_uncertainty)


def test_offline_llm_provider_explicitly_reports_deterministic_fallback(tmp_path: Path) -> None:
    class _OfflineLLM:
        provider_name = "ollama:offline-test"

        def is_available(self) -> bool:
            return False

        def generate_structured(self, *args: object, **kwargs: object) -> object:
            raise AssertionError("Should not call unavailable provider")

    repo = _create_buggy_cart_repo(tmp_path)
    settings = FaultlineSettings(
        budget=ExecutionBudgetConfig(allow_untrusted_host_fallback=True)
    )
    engine = InvestigationEngine(
        settings=settings,
        sandbox=UntrustedHostFallbackSandbox(allow_fallback=True),
        llm=_OfflineLLM(),  # type: ignore[arg-type]
    )
    state, report = engine.investigate(repo, "Discount applied twice")
    assert state.model_calls_used == 0
    assert any(
        "ollama:offline-test" in u and "unavailable" in u
        for u in report.remaining_uncertainty
    )
