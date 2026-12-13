"""Integration tests for Phase 5 RepairGenerator, IndependentVerifier, tools, and CLI."""

import json
from pathlib import Path
from typing import TypeVar

import pytest
from pydantic import BaseModel

from faultline.agent import InvestigationEngine
from faultline.agent.engine import (
    HypothesisBatch,
    NextActionDecision,
    ProposedHypothesisItem,
    RootCauseSynthesis,
)
from faultline.cli import main
from faultline.config import ExecutionBudgetConfig, FaultlineSettings, LLMConfig
from faultline.execution import DockerExecutionSandbox, UntrustedHostFallbackSandbox
from faultline.models import RepairVerdict, StoppingReason
from faultline.repair import (
    IndependentVerifier,
    RepairEditSpec,
    RepairGenerator,
    RepairProposalBatch,
)

TModel = TypeVar("TModel", bound=BaseModel)


def _create_buggy_repo(root: Path) -> Path:
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir(parents=True)
    (root / "src" / "pricing.py").write_text(
        "def apply_discount(total: float, rate: float) -> float:\n"
        "    if rate < 0 or rate > 1:\n"
        "        raise ValueError('invalid rate')\n"
        "    return round(total * (1.0 - rate) * (1.0 - rate), 2)\n",
        encoding="utf-8",
    )
    (root / "tests" / "test_pricing.py").write_text(
        "import pytest\n"
        "from pricing import apply_discount\n\n"
        "def test_single_discount() -> None:\n"
        "    assert apply_discount(100.0, 0.2) == 80.0\n\n"
        "def test_invalid_rate_raises() -> None:\n"
        "    with pytest.raises(ValueError):\n"
        "        apply_discount(100.0, -0.1)\n",
        encoding="utf-8",
    )
    return root


def test_independent_verifier_verifies_fix_and_rejects_bad_patches(tmp_path: Path) -> None:
    repo = _create_buggy_repo(tmp_path)
    original_src = (repo / "src" / "pricing.py").read_text(encoding="utf-8")

    gen = RepairGenerator()
    sb = UntrustedHostFallbackSandbox(allow_fallback=True)
    verifier = IndependentVerifier(sb, timeout_seconds=30)

    # 1. Valid fix passes reproduction + full regression suite.
    good_patch = gen.propose_from_replacement(
        repo,
        file_path="src/pricing.py",
        search_text="    return round(total * (1.0 - rate) * (1.0 - rate), 2)",
        replace_text="    return round(total * (1.0 - rate), 2)",
        description="Apply discount rate once",
    )
    # 2. Broken syntax patch must be rejected.
    syntax_bad = gen.propose_from_replacement(
        repo,
        file_path="src/pricing.py",
        search_text="    return round(total * (1.0 - rate) * (1.0 - rate), 2)",
        replace_text="    return round(total * (1.0 - rate",
        description="Broken syntax",
    )
    # 3. Regression-introducing patch (breaks test_invalid_rate_raises) must be rejected.
    regression_bad = gen.propose_from_replacement(
        repo,
        file_path="src/pricing.py",
        search_text=(
            "    if rate < 0 or rate > 1:\n"
            "        raise ValueError('invalid rate')\n"
            "    return round(total * (1.0 - rate) * (1.0 - rate), 2)"
        ),
        replace_text="    return round(total * (1.0 - rate), 2)",
        description="Fixes discount but removes validation",
    )

    ranked, best = verifier.verify_candidates(
        repo,
        [syntax_bad, regression_bad, good_patch],
    )
    assert best is not None
    assert best.patch_id == good_patch.patch_id
    assert good_patch.verification is not None
    assert good_patch.verification.verdict == RepairVerdict.VERIFIED_REPAIR
    assert syntax_bad.verification is not None
    assert syntax_bad.verification.verdict == RepairVerdict.REJECTED_REPAIR
    assert regression_bad.verification is not None
    assert regression_bad.verification.verdict == RepairVerdict.REJECTED_REPAIR
    assert regression_bad.verification.regression_count >= 1
    assert ranked[0].patch_id == good_patch.patch_id

    # Original repo must stay completely unmodified.
    assert (repo / "src" / "pricing.py").read_text(encoding="utf-8") == original_src


class _FakeRepairLLM:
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
        if response_schema is HypothesisBatch:
            return HypothesisBatch(
                hypotheses=[
                    ProposedHypothesisItem(
                        description="apply_discount multiplies by (1 - rate) twice.",
                        proposed_experiment="Run test_single_discount",
                        initial_confidence=0.6,
                    )
                ]
            )  # type: ignore[return-value]
        if response_schema is NextActionDecision:
            return NextActionDecision(action="conclude", rationale="Ready to repair.")  # type: ignore[return-value]
        if response_schema is RootCauseSynthesis:
            return RootCauseSynthesis(
                root_cause="Discount applied twice in src/pricing.py",
            )  # type: ignore[return-value]
        if response_schema is RepairProposalBatch:
            return RepairProposalBatch(
                candidates=[
                    RepairEditSpec(
                        description="Wrong guess: multiply by rate",
                        file_path="src/pricing.py",
                        search_text="    return round(total * (1.0 - rate) * (1.0 - rate), 2)",
                        replace_text="    return round(total * rate, 2)",
                    ),
                    RepairEditSpec(
                        description="Fix double discount multiplication",
                        file_path="src/pricing.py",
                        search_text="    return round(total * (1.0 - rate) * (1.0 - rate), 2)",
                        replace_text="    return round(total * (1.0 - rate), 2)",
                    ),
                ]
            )  # type: ignore[return-value]
        raise AssertionError(f"Unexpected schema: {response_schema}")


def test_investigation_with_repair_and_cli_verify_patch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: object
) -> None:
    repo = _create_buggy_repo(tmp_path / "repo")
    settings = FaultlineSettings(
        llm=LLMConfig(provider="ollama"),
        budget=ExecutionBudgetConfig(allow_untrusted_host_fallback=True),
    )
    engine = InvestigationEngine(
        settings=settings,
        sandbox=UntrustedHostFallbackSandbox(allow_fallback=True),
        llm=_FakeRepairLLM(),
    )
    state, report = engine.investigate(
        repo,
        "apply_discount gives wrong price",
        attempt_repair=True,
    )
    assert state.stopping_reason == StoppingReason.VERIFIED_REPAIR_FOUND
    assert report.verification_verdict == RepairVerdict.VERIFIED_REPAIR
    assert report.proposed_repair_diff is not None
    assert len(state.candidate_patches) == 2

    # Verify CLI `faultline verify-patch --patch-file ... --json`.
    patch_file = tmp_path / "fix.diff"
    patch_file.write_text(report.proposed_repair_diff, encoding="utf-8")
    monkeypatch.setattr(DockerExecutionSandbox, "is_available", lambda self: False)

    code = main(
        [
            "verify-patch",
            str(repo),
            "--patch-file",
            str(patch_file),
            "--allow-host-fallback",
            "--json",
        ]
    )
    assert code == 0
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    payload = json.loads(captured.out)
    assert payload["verdict"] == "verified_repair"
    assert payload["regression_count"] == 0
