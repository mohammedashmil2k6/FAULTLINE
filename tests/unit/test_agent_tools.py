"""Unit tests for Phase 4 allowlisted agent tools."""

from pathlib import Path

from faultline.agent import build_investigation_registry
from faultline.execution import ExperimentRunner, UntrustedHostFallbackSandbox
from faultline.models import ToolCallRequest
from faultline.repo_intel import analyze_repository


def _make_repo(root: Path) -> Path:
    (root / "src").mkdir()
    (root / "tests").mkdir()
    (root / "src" / "billing.py").write_text(
        "API_KEY = 'sk_live_secret_999'\n\n"
        "def compute_total(price: float, discount: float) -> float:\n"
        "    return price * (1 - discount) * (1 - discount)\n",
        encoding="utf-8",
    )
    (root / "tests" / "test_billing.py").write_text(
        "from billing import compute_total\n\n"
        "def test_discount_once() -> None:\n"
        "    assert compute_total(100.0, 0.2) == 80.0\n",
        encoding="utf-8",
    )
    return root


def test_agent_tools_execute_safely_and_block_traversal(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    _, index = analyze_repository(repo, query="discount")
    runner = ExperimentRunner(UntrustedHostFallbackSandbox(allow_fallback=True))
    registry = build_investigation_registry(repo, index, runner)

    assert "run_test" in registry.list_tools()

    # Path escape rejected at tool boundary.
    escaped = registry.invoke(
        ToolCallRequest(tool_name="inspect_file", arguments={"file_path": "../../etc/passwd"})
    )
    assert escaped.ok is False

    # inspect_file redacts embedded secrets.
    inspected = registry.invoke(
        ToolCallRequest(
            tool_name="inspect_file",
            arguments={"file_path": "src/billing.py", "start_line": 1, "end_line": 10},
        )
    )
    assert inspected.ok is True
    assert "sk_live_secret_999" not in inspected.data["content"]
    assert "[REDACTED]" in inspected.data["content"]

    # find_symbol + find_related_tests work deterministically.
    sym_res = registry.invoke(
        ToolCallRequest(tool_name="find_symbol", arguments={"query": "compute_total"})
    )
    assert sym_res.ok is True
    assert len(sym_res.data["matches"]) == 1

    # run_test + inspect_trace work end-to-end.
    test_res = registry.invoke(
        ToolCallRequest(
            tool_name="run_test",
            arguments={"objective": "Reproduce billing bug", "targets": ["tests/test_billing.py"]},
        )
    )
    assert test_res.ok is True
    assert test_res.data["exit_code"] == 1
    exp_id = test_res.data["experiment_id"]

    trace_res = registry.invoke(
        ToolCallRequest(tool_name="inspect_trace", arguments={"experiment_id": exp_id})
    )
    assert trace_res.ok is True
    assert trace_res.data["found"] is True
    assert len(trace_res.data["timeline"]) >= 1
