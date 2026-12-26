"""Unit and integration tests for Phase 2 sandboxes, runner, and CLI."""

import json
import subprocess
from pathlib import Path

import pytest

from faultline.cli import main
from faultline.config import ExecutionBudgetConfig
from faultline.execution import (
    DockerExecutionSandbox,
    ExperimentRunner,
    SandboxUnavailableError,
    UntrustedHostFallbackSandbox,
    parse_pytest_summary,
    select_sandbox,
)
from faultline.models import ExecutionEnvironment


def _make_buggy_repo(root: Path) -> Path:
    (root / "src").mkdir()
    (root / "tests").mkdir()
    (root / "src" / "calc.py").write_text(
        "def discount(total: float, rate: float) -> float:\n"
        "    return total * (1 - rate) * (1 - rate)\n",
        encoding="utf-8",
    )
    (root / "tests" / "test_calc.py").write_text(
        "from calc import discount\n\n"
        "def test_single_discount() -> None:\n"
        "    assert discount(100.0, 0.1) == 90.0\n\n"
        "def test_zero_discount() -> None:\n"
        "    assert discount(50.0, 0.0) == 50.0\n",
        encoding="utf-8",
    )
    return root


def test_docker_sandbox_builds_hardened_command(tmp_path: Path) -> None:
    sb = DockerExecutionSandbox(image="python:3.12-slim", memory_mb=512, cpus=0.5, pids_limit=64)
    cmd = sb.build_docker_command("faultline-test", tmp_path, ["tests/test_calc.py"])
    assert "--network=none" in cmd
    assert "--read-only" in cmd
    assert "/tmp:rw,noexec,nosuid,size=64m" in cmd
    assert "--pull=never" in cmd
    assert "--cap-drop=ALL" in cmd
    assert "--security-opt=no-new-privileges:true" in cmd
    assert "--memory=512m" in cmd
    assert "--cpus=0.5" in cmd
    assert "--pids-limit=64" in cmd
    assert "HOME=/tmp" in cmd
    assert cmd[-3:] == ["-p", "no:cacheprovider", "tests/test_calc.py"]


def test_select_sandbox_uses_budget_docker_image(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(DockerExecutionSandbox, "is_available", lambda self: True)
    budget = ExecutionBudgetConfig(docker_image="custom-sandbox:py312")
    sb = select_sandbox(budget)
    assert isinstance(sb, DockerExecutionSandbox)
    assert sb.image == "custom-sandbox:py312"


def test_docker_sandbox_timeout_forces_container_removal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "test_x.py").write_text("def test_x(): pass\n", encoding="utf-8")
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        if cmd[1] == "run":
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=1)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    sb = DockerExecutionSandbox()
    res = sb.run_pytest(tmp_path, targets=["test_x.py"], timeout_seconds=1)
    assert res.timed_out is True
    assert res.exit_code == 124
    assert res.environment == ExecutionEnvironment.DOCKER_ISOLATED
    assert any(c[:3] == ["docker", "rm", "-f"] for c in calls)


def test_host_fallback_requires_explicit_opt_in(tmp_path: Path) -> None:
    sb = UntrustedHostFallbackSandbox(allow_fallback=False)
    assert sb.is_available() is False
    with pytest.raises(SandboxUnavailableError):
        sb.run_pytest(tmp_path)

    budget = ExecutionBudgetConfig(allow_untrusted_host_fallback=False)
    monkey_docker_down = pytest.MonkeyPatch()
    monkey_docker_down.setattr(DockerExecutionSandbox, "is_available", lambda self: False)
    try:
        with pytest.raises(SandboxUnavailableError):
            select_sandbox(budget)
    finally:
        monkey_docker_down.undo()


def test_experiment_runner_baseline_fix_and_comparison(tmp_path: Path) -> None:
    repo = _make_buggy_repo(tmp_path)
    sb = UntrustedHostFallbackSandbox(allow_fallback=True)
    runner = ExperimentRunner(sb, timeout_seconds=30)

    discovered = runner.discover_tests(repo)
    assert len(discovered) == 2

    baseline = runner.run_baseline(repo)
    assert baseline.execution.environment == ExecutionEnvironment.UNTRUSTED_HOST_FALLBACK
    assert baseline.execution.exit_code == 1
    base_summary = parse_pytest_summary(baseline.execution.stdout, baseline.execution.stderr)
    assert base_summary.passed == 1
    assert base_summary.failed == 1
    assert base_summary.failed_node_ids == ["tests/test_calc.py::test_single_discount"]

    # Apply fix in repo and verify comparison identifies fixed_tests with zero regressions.
    (repo / "src" / "calc.py").write_text(
        "def discount(total: float, rate: float) -> float:\n"
        "    return total * (1 - rate)\n",
        encoding="utf-8",
    )
    after = runner.run_pytest_experiment(
        repo,
        objective="Re-run after fixing double discount",
        targets=["tests/test_calc.py"],
    )
    assert after.execution.exit_code == 0

    diff = runner.compare_experiments(baseline.experiment_id, after.experiment_id)
    assert diff.fixed_tests == ["tests/test_calc.py::test_single_discount"]
    assert diff.regressed_tests == []
    assert diff.still_failing_tests == []


def test_cli_test_command_with_host_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: object
) -> None:
    repo = _make_buggy_repo(tmp_path)
    monkeypatch.setattr(DockerExecutionSandbox, "is_available", lambda self: False)

    # Without --allow-host-fallback, must fail safely (exit 2) when Docker is absent.
    code_blocked = main(["test", str(repo)])
    assert code_blocked == 2

    # With --allow-host-fallback --json, runs the suite and reports exit 1 for the failing test.
    code_run = main(["test", str(repo), "--allow-host-fallback", "--json"])
    assert code_run == 1
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    payload = json.loads(captured.out)
    assert payload["execution"]["environment"] == "untrusted_host_fallback"
    assert payload["execution"]["exit_code"] == 1
