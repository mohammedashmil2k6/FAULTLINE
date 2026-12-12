"""Repository directory scanner with ignore rules and workspace confinement."""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pathspec

from faultline.interfaces.sandbox import PathEscapeError, WorkspacePathGuard

DEFAULT_IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".faultline",
        "node_modules",
        "dist",
        "build",
    }
)


@dataclass(frozen=True)
class ScannedFile:
    """Metadata for a discovered repository file confined to the workspace root."""

    relative_path: str
    absolute_path: Path
    size_bytes: int
    is_python: bool
    is_test: bool


@dataclass(frozen=True)
class ScanResult:
    """Result of scanning a target repository directory."""

    root_path: Path
    total_files: int
    python_files: list[ScannedFile]
    skipped_paths: list[str]


def is_test_file(rel_path: str) -> bool:
    """Return True if a relative POSIX path matches standard Python test conventions."""
    parts = rel_path.split("/")
    filename = parts[-1]
    if filename.startswith("test_") and filename.endswith(".py"):
        return True
    if filename.endswith("_test.py"):
        return True
    return "tests" in parts[:-1] and filename.endswith(".py") and filename != "__init__.py"


def _load_gitignore_spec(root: Path) -> pathspec.PathSpec[Any] | None:
    """Load root .gitignore rules if present."""
    gitignore = root / ".gitignore"
    if not gitignore.is_file():
        return None
    lines = gitignore.read_text(encoding="utf-8", errors="replace").splitlines()
    return pathspec.PathSpec.from_lines("gitignore", lines)


def scan_repository(
    repo_root: Path,
    *,
    max_file_bytes: int = 1_000_000,
) -> ScanResult:
    """Walk repo_root safely, honoring ignore rules and rejecting symlink escapes."""
    guard = WorkspacePathGuard(repo_root)
    root = guard.root
    if not root.is_dir():
        raise FileNotFoundError(
            f"Repository path does not exist or is not a directory: {repo_root}"
        )

    gitignore_spec = _load_gitignore_spec(root)
    total_files = 0
    python_files: list[ScannedFile] = []
    skipped_paths: list[str] = []

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current_dir = Path(dirpath)
        rel_dir = current_dir.relative_to(root)

        # Prune ignored directories and any symlinked directories escaping the repo.
        kept_dirs: list[str] = []
        for dirname in sorted(dirnames):
            if dirname in DEFAULT_IGNORED_DIRS or dirname.endswith(".egg-info"):
                continue
            candidate_dir = current_dir / dirname
            rel_candidate = (
                dirname if rel_dir == Path(".") else f"{rel_dir.as_posix()}/{dirname}"
            )
            try:
                guard.resolve_inside(candidate_dir)
            except PathEscapeError:
                skipped_paths.append(rel_candidate)
                continue
            if gitignore_spec is not None and gitignore_spec.match_file(f"{rel_candidate}/"):
                continue
            kept_dirs.append(dirname)
        dirnames[:] = kept_dirs

        for filename in sorted(filenames):
            candidate_file = current_dir / filename
            rel_posix = (
                filename if rel_dir == Path(".") else f"{rel_dir.as_posix()}/{filename}"
            )
            try:
                resolved = guard.resolve_inside(candidate_file)
            except PathEscapeError:
                skipped_paths.append(rel_posix)
                continue

            if gitignore_spec is not None and gitignore_spec.match_file(rel_posix):
                continue
            if not resolved.is_file():
                continue

            size_bytes = resolved.stat().st_size
            total_files += 1
            if not filename.endswith(".py"):
                continue
            if size_bytes > max_file_bytes:
                skipped_paths.append(rel_posix)
                continue

            python_files.append(
                ScannedFile(
                    relative_path=rel_posix,
                    absolute_path=resolved,
                    size_bytes=size_bytes,
                    is_python=True,
                    is_test=is_test_file(rel_posix),
                )
            )

    return ScanResult(
        root_path=root,
        total_files=total_files,
        python_files=python_files,
        skipped_paths=skipped_paths,
    )
