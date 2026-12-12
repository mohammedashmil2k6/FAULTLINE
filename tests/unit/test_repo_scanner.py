"""Unit tests for Phase 1 repository scanner and ignore rules."""

from pathlib import Path

import pytest

from faultline.repo_intel import is_test_file, scan_repository


def test_is_test_file_conventions() -> None:
    assert is_test_file("tests/test_cart.py") is True
    assert is_test_file("pkg/cart_test.py") is True
    assert is_test_file("tests/helpers.py") is True
    assert is_test_file("tests/__init__.py") is False
    assert is_test_file("src/cart.py") is False


def test_scanner_respects_default_and_gitignore_rules(tmp_path: Path) -> None:
    (tmp_path / ".gitignore").write_text("ignored_dir/\nsecret_*.py\n", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "ignored_dir").mkdir()
    (tmp_path / "ignored_dir" / "skip.py").write_text("y = 2\n", encoding="utf-8")
    (tmp_path / "secret_keys.py").write_text("k = 'abc'\n", encoding="utf-8")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "app.cpython-312.pyc").write_bytes(b"pyc")

    scan = scan_repository(tmp_path)
    paths = [f.relative_path for f in scan.python_files]
    assert paths == ["src/app.py"]


def test_scanner_raises_for_missing_directory(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        scan_repository(tmp_path / "missing")
