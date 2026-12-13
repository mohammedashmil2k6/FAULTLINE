"""Git-compatible unified diff building, validation, and path-safe application."""

import difflib
import re
from dataclasses import dataclass
from pathlib import Path

from faultline.interfaces.sandbox import PathEscapeError, WorkspacePathGuard

_HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


class DiffValidationError(ValueError):
    """Raised when a unified diff is malformed, unsafe, or cannot apply cleanly."""


@dataclass(frozen=True)
class DiffHunk:
    """Single unified diff hunk."""

    old_start: int
    old_count: int
    new_start: int
    new_count: int
    lines: list[str]


@dataclass(frozen=True)
class ParsedFilePatch:
    """Parsed per-file unified diff."""

    relative_path: str
    hunks: list[DiffHunk]


def _normalize_diff_path(raw_header: str) -> str:
    """Normalize a --- a/... or +++ b/... diff header path."""
    path_token = raw_header.split("\t", 1)[0].strip()
    if path_token in {"/dev/null", "dev/null"}:
        return "/dev/null"
    if path_token.startswith(("a/", "b/")):
        return path_token[2:]
    return path_token


def build_unified_diff(relative_path: str, original_text: str, updated_text: str) -> str:
    """Create a Git-compatible unified diff between original_text and updated_text."""
    norm_path = relative_path.replace("\\", "/").lstrip("/")
    orig_lines = original_text.splitlines(keepends=True)
    new_lines = updated_text.splitlines(keepends=True)
    # Ensure trailing newline consistency so difflib emits clean hunks.
    if orig_lines and not orig_lines[-1].endswith("\n"):
        orig_lines[-1] += "\n"
    if new_lines and not new_lines[-1].endswith("\n"):
        new_lines[-1] += "\n"
    diff_lines = list(
        difflib.unified_diff(
            orig_lines,
            new_lines,
            fromfile=f"a/{norm_path}",
            tofile=f"b/{norm_path}",
            n=3,
        )
    )
    return "".join(diff_lines)


def parse_unified_diff(diff_text: str) -> list[ParsedFilePatch]:
    """Parse and validate unified diff text into per-file hunks."""
    if not diff_text.strip():
        raise DiffValidationError("Patch diff is empty.")

    lines = diff_text.splitlines()
    patches: list[ParsedFilePatch] = []
    idx = 0

    while idx < len(lines):
        line = lines[idx]
        if line.startswith(("diff --git ", "index ", "new file ", "deleted file ")):
            idx += 1
            continue
        if not line.startswith("--- "):
            if not line.strip():
                idx += 1
                continue
            raise DiffValidationError(f"Unexpected diff line at line {idx + 1}: {line}")

        old_path = _normalize_diff_path(line[4:])
        idx += 1
        if idx >= len(lines) or not lines[idx].startswith("+++ "):
            raise DiffValidationError("Missing '+++' header after '---'.")
        new_path = _normalize_diff_path(lines[idx][4:])
        idx += 1

        target_path = new_path if new_path != "/dev/null" else old_path
        if target_path in {"", "/dev/null"}:
            raise DiffValidationError("Patch header does not specify a valid target file.")

        hunks: list[DiffHunk] = []
        while idx < len(lines):
            cur = lines[idx]
            if cur.startswith(("--- ", "diff --git ")):
                break
            if not cur.startswith("@@ "):
                if cur.startswith("\\ No newline"):
                    idx += 1
                    continue
                raise DiffValidationError(f"Expected '@@' hunk header at line {idx + 1}: {cur}")

            match = _HUNK_HEADER_RE.match(cur)
            if not match:
                raise DiffValidationError(f"Malformed hunk header: {cur}")
            old_start = int(match.group(1))
            old_count = int(match.group(2) or "1")
            new_start = int(match.group(3))
            new_count = int(match.group(4) or "1")
            idx += 1

            hunk_lines: list[str] = []
            seen_old = 0
            seen_new = 0
            while idx < len(lines):
                hline = lines[idx]
                if hline.startswith(("@@ ", "--- ", "diff --git ")):
                    break
                if hline.startswith("\\ No newline"):
                    idx += 1
                    continue
                if not hline.startswith((" ", "+", "-")):
                    raise DiffValidationError(
                        f"Invalid hunk body prefix at line {idx + 1}: {hline}"
                    )
                if hline.startswith(" "):
                    seen_old += 1
                    seen_new += 1
                elif hline.startswith("-"):
                    seen_old += 1
                else:
                    seen_new += 1
                hunk_lines.append(hline)
                idx += 1

            if seen_old != old_count or seen_new != new_count:
                raise DiffValidationError(
                    f"Hunk line count mismatch in {target_path}: "
                    f"expected (-{old_count}, +{new_count}), got (-{seen_old}, +{seen_new})."
                )
            hunks.append(
                DiffHunk(
                    old_start=old_start,
                    old_count=old_count,
                    new_start=new_start,
                    new_count=new_count,
                    lines=hunk_lines,
                )
            )

        if not hunks:
            raise DiffValidationError(f"File patch for {target_path} contains no hunks.")
        patches.append(ParsedFilePatch(relative_path=target_path, hunks=hunks))

    if not patches:
        raise DiffValidationError("No file patches found in unified diff.")
    return patches


def validate_diff_paths(workspace_root: Path, diff_text: str) -> list[str]:
    """Validate diff syntax and verify all target paths stay inside workspace_root."""
    guard = WorkspacePathGuard(workspace_root)
    parsed = parse_unified_diff(diff_text)
    target_files: list[str] = []
    for file_patch in parsed:
        try:
            resolved = guard.resolve_inside(file_patch.relative_path)
        except PathEscapeError as exc:
            raise DiffValidationError(
                f"Patch target escapes workspace: {file_patch.relative_path}"
            ) from exc
        rel = resolved.relative_to(guard.root).as_posix()
        target_files.append(rel)
    return target_files


def _apply_hunks_to_lines(
    orig_lines: list[str], hunks: list[DiffHunk], file_path: str
) -> list[str]:
    """Apply validated hunks sequentially to file lines."""
    result: list[str] = []
    cursor = 0

    for hunk in hunks:
        hunk_idx = max(0, hunk.old_start - 1)
        if hunk_idx < cursor or hunk_idx > len(orig_lines):
            raise DiffValidationError(
                f"Hunk start line {hunk.old_start} out of range for {file_path}."
            )
        result.extend(orig_lines[cursor:hunk_idx])
        pos = hunk_idx

        for hline in hunk.lines:
            tag = hline[0]
            content = hline[1:]
            if tag == " ":
                if pos >= len(orig_lines) or orig_lines[pos] != content:
                    raise DiffValidationError(
                        f"Context mismatch in {file_path} at line {pos + 1}."
                    )
                result.append(orig_lines[pos])
                pos += 1
            elif tag == "-":
                if pos >= len(orig_lines) or orig_lines[pos] != content:
                    raise DiffValidationError(
                        f"Removal mismatch in {file_path} at line {pos + 1}."
                    )
                pos += 1
            elif tag == "+":
                result.append(content)

        cursor = pos

    result.extend(orig_lines[cursor:])
    return result


def apply_unified_diff(workspace_copy: Path, diff_text: str) -> list[str]:
    """Apply a unified diff strictly inside workspace_copy, returning modified files."""
    guard = WorkspacePathGuard(workspace_copy)
    parsed = parse_unified_diff(diff_text)
    staged_writes: list[tuple[Path, str, str]] = []

    for file_patch in parsed:
        try:
            resolved = guard.resolve_inside(file_patch.relative_path)
        except PathEscapeError as exc:
            raise DiffValidationError(
                f"Patch target escapes workspace: {file_patch.relative_path}"
            ) from exc
        if not resolved.is_file():
            raise DiffValidationError(
                f"Patch target file does not exist: {file_patch.relative_path}"
            )

        raw_text = resolved.read_text(encoding="utf-8", errors="replace")
        had_trailing_nl = raw_text.endswith("\n")
        orig_lines = raw_text.splitlines()
        updated_lines = _apply_hunks_to_lines(
            orig_lines, file_patch.hunks, file_patch.relative_path
        )
        new_text = "\n".join(updated_lines) + ("\n" if had_trailing_nl or updated_lines else "")
        rel = resolved.relative_to(guard.root).as_posix()
        staged_writes.append((resolved, new_text, rel))

    modified: list[str] = []
    for target_path, content, rel in staged_writes:
        target_path.write_text(content, encoding="utf-8")
        modified.append(rel)
    return modified
