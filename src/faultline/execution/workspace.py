"""Disposable workspace copies and safe pytest target validation."""

import os
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from faultline.interfaces.sandbox import PathEscapeError, WorkspacePathGuard
from faultline.repo_intel.scanner import DEFAULT_IGNORED_DIRS


class InvalidTargetError(ValueError):
    """Raised when a test target attempts flag injection or escapes the workspace."""


def validate_pytest_targets(workspace_root: Path, targets: list[str] | None) -> list[str]:
    """Validate pytest node IDs/paths against WorkspacePathGuard and block option injection."""
    if not targets:
        return []
    guard = WorkspacePathGuard(workspace_root)
    validated: list[str] = []
    for raw in targets:
        target = raw.strip()
        if not target:
            continue
        if target.startswith("-"):
            raise InvalidTargetError(f"Pytest option flags are not permitted as targets: {target}")
        file_part, *rest = target.split("::")
        try:
            resolved = guard.resolve_inside(file_part)
        except PathEscapeError as exc:
            raise InvalidTargetError(f"Target escapes workspace: {target}") from exc
        rel_posix = resolved.relative_to(guard.root).as_posix()
        validated.append("::".join([rel_posix, *rest]))
    return validated


def _copy_repo_safely(source_root: Path, dest_root: Path) -> None:
    """Copy source_root to dest_root while skipping ignored dirs and external symlinks."""
    guard = WorkspacePathGuard(source_root)
    root = guard.root
    if not root.is_dir():
        raise FileNotFoundError(f"Repository path does not exist: {source_root}")

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(dirpath)
        rel_dir = current.relative_to(root)
        target_dir = dest_root / rel_dir
        target_dir.mkdir(parents=True, exist_ok=True)

        kept: list[str] = []
        for dirname in dirnames:
            if dirname in DEFAULT_IGNORED_DIRS or dirname.endswith(".egg-info"):
                continue
            try:
                guard.resolve_inside(current / dirname)
            except PathEscapeError:
                continue
            kept.append(dirname)
        dirnames[:] = kept

        for filename in filenames:
            src_file = current / filename
            try:
                resolved = guard.resolve_inside(src_file)
            except PathEscapeError:
                continue
            if resolved.is_file():
                shutil.copy2(resolved, target_dir / filename)


@contextmanager
def disposable_workspace(source_repo: Path) -> Iterator[Path]:
    """Yield an isolated temporary copy of source_repo and remove it on exit."""
    temp_root = Path(tempfile.mkdtemp(prefix="faultline_ws_"))
    work_copy = temp_root / "repo"
    try:
        _copy_repo_safely(source_repo, work_copy)
        yield work_copy
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)
