"""Unit tests for Phase 2 disposable workspace copies and target validation."""

from pathlib import Path

import pytest

from faultline.execution import InvalidTargetError, disposable_workspace, validate_pytest_targets


def test_validate_pytest_targets_accepts_valid_node_ids(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_math.py").write_text("def test_ok(): pass\n", encoding="utf-8")

    targets = validate_pytest_targets(tmp_path, ["tests/test_math.py::test_ok"])
    assert targets == ["tests/test_math.py::test_ok"]


def test_validate_pytest_targets_blocks_flags_and_traversal(tmp_path: Path) -> None:
    with pytest.raises(InvalidTargetError):
        validate_pytest_targets(tmp_path, ["--rootdir=/etc"])

    with pytest.raises(InvalidTargetError):
        validate_pytest_targets(tmp_path, ["../secret_tests.py"])


def test_disposable_workspace_isolates_and_cleans_up(tmp_path: Path) -> None:
    source = tmp_path / "repo"
    source.mkdir()
    (source / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    (source / ".venv").mkdir()
    (source / ".venv" / "ignored.txt").write_text("skip", encoding="utf-8")

    captured_copy: Path | None = None
    with disposable_workspace(source) as copy_path:
        captured_copy = copy_path
        assert (copy_path / "app.py").read_text(encoding="utf-8") == "VALUE = 1\n"
        assert not (copy_path / ".venv").exists()
        # Mutating the working copy must never touch the original repository.
        (copy_path / "app.py").write_text("VALUE = 999\n", encoding="utf-8")
        (copy_path / "artifact.txt").write_text("temp", encoding="utf-8")

    assert captured_copy is not None
    assert not captured_copy.exists()
    assert (source / "app.py").read_text(encoding="utf-8") == "VALUE = 1\n"
    assert not (source / "artifact.txt").exists()
