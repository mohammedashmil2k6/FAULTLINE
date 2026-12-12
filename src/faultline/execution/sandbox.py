"""Sandboxed pytest execution backends (Docker primary, explicit opt-in fallback)."""

import os
import shutil
import subprocess
import sys
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from faultline.config import ExecutionBudgetConfig
from faultline.execution.workspace import disposable_workspace, validate_pytest_targets
from faultline.interfaces.sandbox import ExecutionSandbox
from faultline.models.experiment import ExecutionEnvironment, ExecutionResult

_SAFE_HOST_ENV_KEYS: tuple[str, ...] = (
    "PATH",
    "SYSTEMROOT",
    "TEMP",
    "TMP",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
    "LANG",
    "LC_ALL",
)


class SandboxUnavailableError(RuntimeError):
    """Raised when no permitted execution sandbox is available."""


def _scrubbed_env(workspace_copy: Path) -> dict[str, str]:
    """Build a minimal host environment without arbitrary user secrets."""
    env: dict[str, str] = {
        key: val for key in _SAFE_HOST_ENV_KEYS if (val := os.environ.get(key)) is not None
    }
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONNOUSERSITE"] = "1"
    src_dir = workspace_copy / "src"
    pythonpath_parts = [str(src_dir)] if src_dir.is_dir() else []
    pythonpath_parts.append(str(workspace_copy))
    env["PYTHONPATH"] = os.pathsep.join(pythonpath_parts)
    return env


def _build_pytest_args(targets: list[str]) -> list[str]:
    """Build deterministic, non-interactive pytest arguments."""
    return ["-o", "addopts=", "-q", "--tb=short", "-p", "no:cacheprovider", *targets]


def _run_bounded_process(
    cmd: list[str],
    *,
    timeout_seconds: int,
    environment: ExecutionEnvironment,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    on_timeout: Callable[[], Any] | None = None,
) -> ExecutionResult:
    """Execute a subprocess with hard timeout and structured ExecutionResult capture."""
    started = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        return ExecutionResult(
            exit_code=proc.returncode,
            stdout=proc.stdout,
            stderr=proc.stderr,
            duration_seconds=round(time.perf_counter() - started, 3),
            timed_out=False,
            environment=environment,
        )
    except subprocess.TimeoutExpired as exc:
        if on_timeout is not None:
            on_timeout()
        return ExecutionResult(
            exit_code=124,
            stdout=(exc.stdout or "") if isinstance(exc.stdout, str) else "",
            stderr=(exc.stderr or "") if isinstance(exc.stderr, str) else "Timed out.",
            duration_seconds=round(time.perf_counter() - started, 3),
            timed_out=True,
            environment=environment,
        )


class DockerExecutionSandbox:
    """Executes untrusted tests inside a disposable, network-disabled Docker container."""

    def __init__(
        self,
        *,
        image: str = "python:3.12-slim",
        memory_mb: int = 1024,
        cpus: float = 1.0,
        pids_limit: int = 128,
    ) -> None:
        self.image = image
        self.memory_mb = memory_mb
        self.cpus = cpus
        self.pids_limit = pids_limit

    @property
    def environment_kind(self) -> ExecutionEnvironment:
        return ExecutionEnvironment.DOCKER_ISOLATED

    def is_available(self) -> bool:
        """Return True if Docker CLI and daemon respond to `docker info`."""
        if shutil.which("docker") is None:
            return False
        try:
            proc = subprocess.run(
                ["docker", "info", "--format", "{{.ServerVersion}}"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            return proc.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def build_docker_command(
        self,
        container_name: str,
        workspace_copy: Path,
        targets: list[str],
    ) -> list[str]:
        """Construct hardened `docker run` arguments."""
        mount_spec = f"{workspace_copy.resolve()}:/workspace:rw"
        pythonpath = (
            "/workspace/src:/workspace" if (workspace_copy / "src").is_dir() else "/workspace"
        )
        return [
            "docker",
            "run",
            "--rm",
            "--name",
            container_name,
            "--network=none",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true",
            f"--memory={self.memory_mb}m",
            f"--cpus={self.cpus}",
            f"--pids-limit={self.pids_limit}",
            "-w",
            "/workspace",
            "-v",
            mount_spec,
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            "-e",
            f"PYTHONPATH={pythonpath}",
            self.image,
            "python",
            "-m",
            "pytest",
            *_build_pytest_args(targets),
        ]

    def run_pytest(
        self,
        workspace_root: Path,
        targets: list[str] | None = None,
        timeout_seconds: int = 60,
    ) -> ExecutionResult:
        """Run pytest inside a fresh disposable workspace copy mounted into Docker."""
        with disposable_workspace(workspace_root) as copy_path:
            validated_targets = validate_pytest_targets(copy_path, targets)
            container_name = f"faultline-{uuid.uuid4().hex[:12]}"
            cmd = self.build_docker_command(container_name, copy_path, validated_targets)
            return _run_bounded_process(
                cmd,
                timeout_seconds=timeout_seconds,
                environment=self.environment_kind,
                on_timeout=lambda: subprocess.run(
                    ["docker", "rm", "-f", container_name],
                    capture_output=True,
                    timeout=5,
                    check=False,
                ),
            )


class UntrustedHostFallbackSandbox:
    """Explicit opt-in host subprocess runner used only when Docker is unavailable.

    WARNING: An ordinary host subprocess is NOT a security sandbox. It shares OS
    privileges, local network access, and filesystem visibility with the user.
    """

    def __init__(
        self, *, allow_fallback: bool = False, python_executable: str | None = None
    ) -> None:
        self.allow_fallback = allow_fallback
        self.python_executable = python_executable or sys.executable

    @property
    def environment_kind(self) -> ExecutionEnvironment:
        return ExecutionEnvironment.UNTRUSTED_HOST_FALLBACK

    def is_available(self) -> bool:
        return self.allow_fallback and Path(self.python_executable).exists()

    def run_pytest(
        self,
        workspace_root: Path,
        targets: list[str] | None = None,
        timeout_seconds: int = 60,
    ) -> ExecutionResult:
        """Execute pytest in a disposable copy on the host if explicitly permitted."""
        if not self.allow_fallback:
            raise SandboxUnavailableError(
                "Docker is unavailable and untrusted host fallback is disabled. "
                "Start Docker or explicitly enable allow_untrusted_host_fallback."
            )

        with disposable_workspace(workspace_root) as copy_path:
            validated_targets = validate_pytest_targets(copy_path, targets)
            cmd = [self.python_executable, "-m", "pytest", *_build_pytest_args(validated_targets)]
            return _run_bounded_process(
                cmd,
                timeout_seconds=timeout_seconds,
                environment=self.environment_kind,
                cwd=copy_path,
                env=_scrubbed_env(copy_path),
            )


def select_sandbox(
    budget: ExecutionBudgetConfig,
    *,
    docker_image: str = "python:3.12-slim",
) -> ExecutionSandbox:
    """Select Docker isolation when available, or fall back only if explicitly opted in."""
    docker_sb = DockerExecutionSandbox(
        image=docker_image,
        memory_mb=budget.sandbox_memory_mb,
        cpus=budget.sandbox_cpus,
    )
    if docker_sb.is_available():
        return docker_sb

    host_sb = UntrustedHostFallbackSandbox(allow_fallback=budget.allow_untrusted_host_fallback)
    if host_sb.is_available():
        return host_sb

    raise SandboxUnavailableError(
        "Docker daemon is not reachable and allow_untrusted_host_fallback=False."
    )
