"""Unit and integration tests for Phase 3 runtime observability and redaction."""

import json
import os
import runpy
from pathlib import Path

import pytest

from faultline.cli import main
from faultline.execution import (
    DockerExecutionSandbox,
    ExperimentRunner,
    UntrustedHostFallbackSandbox,
)
from faultline.tracing import RuntimeTracer, SensitiveDataFilter, TraceCapturePolicy


def test_sensitive_data_filter_redacts_secrets_dsn_and_environ() -> None:
    policy = TraceCapturePolicy(capture_locals=True, max_locals_per_event=6)
    locals_map: dict[str, object] = {
        "api_token": "tok_live_987654",
        "db_url": "postgresql://admin:supersecret@db.internal:5432/app",
        "env_dump": os.environ,
        "discount": 0.15,
    }
    snap, redacted_count = SensitiveDataFilter.sanitize_locals(locals_map, policy)
    assert snap["api_token"] == "[REDACTED]"
    assert "supersecret" not in snap["db_url"]
    assert snap["env_dump"] == "<REDACTED:environ>"
    assert snap["discount"] == "0.15"
    assert redacted_count >= 3


def test_runtime_tracer_captures_calls_exceptions_and_bounds(tmp_path: Path) -> None:
    script = tmp_path / "app.py"
    script.write_text(
        "def divide(a: int, b: int, secret_key: str) -> float:\n"
        "    return a / b\n\n"
        "def run() -> None:\n"
        "    try:\n"
        "        divide(10, 0, 'sk_test_12345')\n"
        "    except ZeroDivisionError:\n"
        "        pass\n"
        "run()\n",
        encoding="utf-8",
    )

    policy = TraceCapturePolicy(capture_locals=True, max_events=50)
    with RuntimeTracer(tmp_path, policy=policy) as tracer:
        runpy.run_path(str(script), run_name="__main__")

    trace = tracer.build_trace()
    assert trace.summary.captured_calls >= 2
    assert any(ev.exception_type == "ZeroDivisionError" for ev in trace.exceptions())
    divide_calls = trace.calls_for_function("divide")
    assert len(divide_calls) == 1
    assert divide_calls[0].locals_snapshot["secret_key"] == "[REDACTED]"
    assert divide_calls[0].locals_snapshot["a"] == "10"
    timeline = trace.to_compact_timeline(limit=10)
    assert any("divide" in line for line in timeline)


def test_runtime_tracer_respects_max_events_truncation(tmp_path: Path) -> None:
    script = tmp_path / "loop.py"
    script.write_text(
        "def step(i: int) -> int:\n"
        "    return i + 1\n\n"
        "for idx in range(25):\n"
        "    step(idx)\n",
        encoding="utf-8",
    )

    policy = TraceCapturePolicy(max_events=10)
    with RuntimeTracer(tmp_path, policy=policy) as tracer:
        runpy.run_path(str(script), run_name="__main__")

    trace = tracer.build_trace()
    assert len(trace.events) == 10
    assert trace.truncated is True
    assert trace.summary.truncated is True
    assert trace.total_events_seen > 10


def test_traced_experiment_runner_and_cli_leave_repo_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: object
) -> None:
    repo = tmp_path / "sample_repo"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "src" / "auth.py").write_text(
        "def verify_user(username: str, password: str) -> bool:\n"
        "    if username == 'admin' and len(password) > 0:\n"
        "        raise ValueError('unexpected auth state')\n"
        "    return False\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_auth.py").write_text(
        "from auth import verify_user\n\n"
        "def test_admin_login() -> None:\n"
        "    assert verify_user('admin', 'my_secret_pw') is True\n",
        encoding="utf-8",
    )

    sb = UntrustedHostFallbackSandbox(allow_fallback=True)
    runner = ExperimentRunner(sb, timeout_seconds=30)
    record, trace = runner.run_traced_experiment(
        repo,
        objective="Trace failing login test",
        targets=["tests/test_auth.py"],
        policy=TraceCapturePolicy(capture_locals=True),
    )

    assert record.execution.exit_code == 1
    assert record.trace_summary is not None
    assert trace is not None
    assert trace.summary.captured_calls >= 1
    assert any("ValueError" in ex for ex in trace.summary.exceptions)

    verify_calls = trace.calls_for_function("verify_user")
    assert len(verify_calls) == 1
    assert verify_calls[0].locals_snapshot["username"] == "'admin'"
    assert verify_calls[0].locals_snapshot["password"] == "[REDACTED]"

    # Original repository must remain untouched (no injected plugin/output files).
    assert not (repo / "_faultline_trace_plugin.py").exists()
    assert not (repo / "_faultline_trace_output.json").exists()

    # Verify CLI `faultline trace` JSON output as well.
    monkeypatch.setattr(DockerExecutionSandbox, "is_available", lambda self: False)
    code = main(
        [
            "trace",
            str(repo),
            "--target",
            "tests/test_auth.py",
            "--capture-locals",
            "--allow-host-fallback",
            "--json",
        ]
    )
    assert code == 1
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    payload = json.loads(captured.out)
    assert payload["experiment"]["trace_summary"]["captured_calls"] >= 1
    assert payload["trace"]["redacted_keys_count"] >= 1
