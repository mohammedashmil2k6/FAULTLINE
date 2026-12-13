"""Unit tests for Phase 5 unified diff building, parsing, and path safety."""

from pathlib import Path

import pytest

from faultline.repair import (
    DiffValidationError,
    apply_unified_diff,
    build_unified_diff,
    parse_unified_diff,
    validate_diff_paths,
)


def test_build_and_apply_unified_diff_cleanly(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    target = tmp_path / "src" / "calc.py"
    original = "def add(a: int, b: int) -> int:\n    return a - b\n"
    updated = "def add(a: int, b: int) -> int:\n    return a + b\n"
    target.write_text(original, encoding="utf-8")

    diff = build_unified_diff("src/calc.py", original, updated)
    parsed = parse_unified_diff(diff)
    assert parsed[0].relative_path == "src/calc.py"

    modified = apply_unified_diff(tmp_path, diff)
    assert modified == ["src/calc.py"]
    assert target.read_text(encoding="utf-8") == updated


def test_diff_rejects_traversal_and_context_mismatch(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")

    traversal_diff = (
        "--- a/../outside.py\n"
        "+++ b/../outside.py\n"
        "@@ -1,1 +1,1 @@\n"
        "-x = 1\n"
        "+x = 2\n"
    )
    with pytest.raises(DiffValidationError):
        validate_diff_paths(tmp_path, traversal_diff)

    mismatch_diff = (
        "--- a/app.py\n"
        "+++ b/app.py\n"
        "@@ -1,1 +1,1 @@\n"
        "-x = 999\n"
        "+x = 2\n"
    )
    with pytest.raises(DiffValidationError):
        apply_unified_diff(tmp_path, mismatch_diff)
    assert (tmp_path / "app.py").read_text(encoding="utf-8") == "x = 1\n"
