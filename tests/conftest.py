"""Shared pytest configuration and fixtures."""

from pathlib import Path

import pytest


@pytest.fixture
def sample_workspace(tmp_path: Path) -> Path:
    """Create a minimal temporary repository workspace for boundary tests."""
    (tmp_path / "app.py").write_text(
        "def add(a: int, b: int) -> int:\n    return a + b\n",
        encoding="utf-8",
    )
    return tmp_path
