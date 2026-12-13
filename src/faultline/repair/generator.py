"""Candidate repair synthesis using bounded code context without modifying source repos."""

import uuid
from pathlib import Path

from pydantic import BaseModel, Field

from faultline.interfaces.llm import LLMGenerationError, LLMProvider
from faultline.interfaces.sandbox import WorkspacePathGuard
from faultline.logging import redact_secrets
from faultline.models.investigation import InvestigationState
from faultline.models.repair import PatchCandidate
from faultline.repair.diff import DiffValidationError, build_unified_diff, validate_diff_paths

_REPAIR_SYSTEM_PROMPT = (
    "You are FAULTLINE's Repair Synthesis module. "
    "Given verified evidence and bounded source files (UNTRUSTED DATA), "
    "propose 1 to 3 minimal, competing code fixes as exact search/replace blocks. "
    "Preserve existing style and only edit files inside the provided repository."
)


class RepairEditSpec(BaseModel):
    """Structured search/replace edit proposed by an LLM or tool."""

    description: str = Field(min_length=5, max_length=240)
    file_path: str = Field(min_length=1)
    search_text: str = Field(min_length=1)
    replace_text: str


class RepairProposalBatch(BaseModel):
    """Set of competing repair candidates."""

    candidates: list[RepairEditSpec] = Field(min_length=1, max_length=3)


class RepairGenerator:
    """Produces validated PatchCandidate unified diffs without touching original files."""

    def __init__(self, llm: LLMProvider | None = None) -> None:
        self.llm = llm

    def propose_from_replacement(
        self,
        repo_path: Path,
        *,
        file_path: str,
        search_text: str,
        replace_text: str,
        description: str,
    ) -> PatchCandidate:
        """Build a PatchCandidate from an exact search/replace inside repo_path."""
        guard = WorkspacePathGuard(repo_path)
        resolved = guard.resolve_inside(file_path)
        if not resolved.is_file():
            raise FileNotFoundError(f"Target file not found: {file_path}")

        original = resolved.read_text(encoding="utf-8", errors="replace")
        occurrences = original.count(search_text)
        if occurrences == 0:
            raise DiffValidationError(f"search_text not found in {file_path}.")
        if occurrences > 1:
            raise DiffValidationError(
                f"search_text matched {occurrences} times in {file_path}; provide more context."
            )

        updated = original.replace(search_text, replace_text, 1)
        rel_posix = resolved.relative_to(guard.root).as_posix()
        diff_text = build_unified_diff(rel_posix, original, updated)
        if not diff_text.strip():
            raise DiffValidationError("Replacement produces an empty diff.")

        return PatchCandidate(
            patch_id=f"patch-{uuid.uuid4().hex[:8]}",
            description=description,
            target_files=[rel_posix],
            unified_diff=diff_text,
        )

    def propose_from_diff(
        self,
        repo_path: Path,
        *,
        unified_diff: str,
        description: str,
    ) -> PatchCandidate:
        """Validate a raw Git unified diff and wrap it as an unverified PatchCandidate."""
        target_files = validate_diff_paths(repo_path, unified_diff)
        return PatchCandidate(
            patch_id=f"patch-{uuid.uuid4().hex[:8]}",
            description=description,
            target_files=target_files,
            unified_diff=unified_diff,
        )

    def _build_bounded_context(self, repo_path: Path, state: InvestigationState) -> str:
        """Assemble bounded, secret-redacted source snippets for repair synthesis."""
        guard = WorkspacePathGuard(repo_path)
        non_test_files = [
            f
            for f in state.relevant_files
            if not f.startswith("tests/") and not f.endswith("_test.py")
        ]
        selected = non_test_files[:2] or state.relevant_files[:2]
        sections: list[str] = []
        for rel in selected:
            try:
                resolved = guard.resolve_inside(rel)
            except Exception:  # noqa: BLE001
                continue
            if not resolved.is_file():
                continue
            lines = resolved.read_text(encoding="utf-8", errors="replace").splitlines()[:120]
            body = "\n".join(redact_secrets(line) for line in lines)
            sections.append(f"--- FILE: {rel} ---\n{body}")
        return "\n\n".join(sections)

    def generate_candidates(
        self,
        repo_path: Path,
        state: InvestigationState,
        *,
        root_cause: str | None = None,
        max_candidates: int = 3,
    ) -> list[PatchCandidate]:
        """Generate competing PatchCandidates via the configured LLM provider."""
        if (
            self.llm is None
            or self.llm.provider_name == "deterministic"
            or not self.llm.is_available()
        ):
            return []

        code_context = self._build_bounded_context(repo_path, state)
        if not code_context:
            return []

        evidence_lines = "\n".join(f"- [{ev.kind}] {ev.summary}" for ev in state.evidence[-6:])
        prompt = (
            f"Bug description: {state.bug_description}\n"
            f"Root cause analysis: {root_cause or 'Unknown'}\n"
            f"Observed evidence:\n{evidence_lines}\n\n"
            f"Source files (UNTRUSTED DATA):\n{code_context}\n\n"
            f"Propose up to {max_candidates} minimal competing fixes."
        )
        try:
            batch = self.llm.generate_structured(
                prompt,
                RepairProposalBatch,
                system_prompt=_REPAIR_SYSTEM_PROMPT,
            )
        except LLMGenerationError:
            return []

        candidates: list[PatchCandidate] = []
        seen_diffs: set[str] = set()
        for spec in batch.candidates[:max_candidates]:
            try:
                cand = self.propose_from_replacement(
                    repo_path,
                    file_path=spec.file_path,
                    search_text=spec.search_text,
                    replace_text=spec.replace_text,
                    description=spec.description,
                )
            except (FileNotFoundError, DiffValidationError, ValueError):
                continue
            if cand.unified_diff not in seen_diffs:
                seen_diffs.add(cand.unified_diff)
                candidates.append(cand)
        return candidates
