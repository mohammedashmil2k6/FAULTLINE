"""Execution isolation boundary and workspace path confinement."""

from pathlib import Path
from typing import Protocol, runtime_checkable

from faultline.models.experiment import ExecutionEnvironment, ExecutionResult


class PathEscapeError(ValueError):
    """Raised when a path attempts to escape the allowed repository root."""


class WorkspacePathGuard:
    """Enforces workspace confinement and prevents symlink/traversal escapes."""

    def __init__(self, workspace_root: Path) -> None:
        self.root = workspace_root.resolve(strict=False)

    def resolve_inside(self, candidate: str | Path) -> Path:
        """Resolve candidate relative to workspace root and reject escapes."""
        raw = Path(candidate)
        target = raw if raw.is_absolute() else self.root / raw
        resolved = target.resolve(strict=False)
        try:
            resolved.relative_to(self.root)
        except ValueError as exc:
            raise PathEscapeError(
                f"Path '{candidate}' resolves to '{resolved}', outside workspace '{self.root}'."
            ) from exc
        return resolved


@runtime_checkable
class ExecutionSandbox(Protocol):
    """Interface for running untrusted repository code in a controlled boundary."""

    @property
    def environment_kind(self) -> ExecutionEnvironment:
        """Report whether execution runs inside Docker or host fallback."""
        ...

    def is_available(self) -> bool:
        """Return True if the sandbox runtime is operational."""
        ...

    def run_pytest(
        self,
        workspace_root: Path,
        targets: list[str] | None = None,
        timeout_seconds: int = 60,
    ) -> ExecutionResult:
        """Execute pytest against an isolated copy of workspace_root."""
        ...
