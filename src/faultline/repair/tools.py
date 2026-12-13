"""Typed repair tools (propose_patch, validate_patch, verify_patch) for ToolRegistry."""

from pathlib import Path

from pydantic import BaseModel, Field

from faultline.interfaces.tools import ToolRegistry
from faultline.models.repair import PatchCandidate, VerificationResult
from faultline.repair.diff import DiffValidationError, validate_diff_paths
from faultline.repair.generator import RepairGenerator
from faultline.repair.verifier import IndependentVerifier


class ProposePatchIn(BaseModel):
    file_path: str = Field(min_length=1)
    search_text: str = Field(min_length=1)
    replace_text: str
    description: str = Field(min_length=5)


class ProposePatchOut(BaseModel):
    candidate: PatchCandidate


class ProposePatchTool:
    name = "propose_patch"
    description = "Create a Git-compatible PatchCandidate from an exact replacement."
    input_schema = ProposePatchIn
    output_schema = ProposePatchOut

    def __init__(self, repo_path: Path, generator: RepairGenerator) -> None:
        self._repo_path = repo_path
        self._generator = generator

    def execute(self, args: ProposePatchIn) -> ProposePatchOut:
        candidate = self._generator.propose_from_replacement(
            self._repo_path,
            file_path=args.file_path,
            search_text=args.search_text,
            replace_text=args.replace_text,
            description=args.description,
        )
        return ProposePatchOut(candidate=candidate)


class ValidatePatchIn(BaseModel):
    unified_diff: str = Field(min_length=1)


class ValidatePatchOut(BaseModel):
    valid: bool
    target_files: list[str] = Field(default_factory=list)
    error: str | None = None


class ValidatePatchTool:
    name = "validate_patch"
    description = "Validate unified diff syntax and repository path confinement."
    input_schema = ValidatePatchIn
    output_schema = ValidatePatchOut

    def __init__(self, repo_path: Path) -> None:
        self._repo_path = repo_path

    def execute(self, args: ValidatePatchIn) -> ValidatePatchOut:
        try:
            targets = validate_diff_paths(self._repo_path, args.unified_diff)
            return ValidatePatchOut(valid=True, target_files=targets)
        except DiffValidationError as exc:
            return ValidatePatchOut(valid=False, error=str(exc))


class VerifyPatchIn(BaseModel):
    candidate: PatchCandidate
    reproduction_targets: list[str] | None = None


class VerifyPatchOut(BaseModel):
    verification: VerificationResult


class VerifyPatchTool:
    name = "verify_patch"
    description = "Independently verify a PatchCandidate inside a disposable workspace copy."
    input_schema = VerifyPatchIn
    output_schema = VerifyPatchOut

    def __init__(self, repo_path: Path, verifier: IndependentVerifier) -> None:
        self._repo_path = repo_path
        self._verifier = verifier

    def execute(self, args: VerifyPatchIn) -> VerifyPatchOut:
        result = self._verifier.verify_patch(
            self._repo_path,
            args.candidate,
            reproduction_targets=args.reproduction_targets,
        )
        return VerifyPatchOut(verification=result)


def register_repair_tools(
    registry: ToolRegistry,
    repo_path: Path,
    generator: RepairGenerator,
    verifier: IndependentVerifier,
) -> None:
    """Register Phase 5 repair and verification tools on an existing ToolRegistry."""
    for tool in (
        ProposePatchTool(repo_path, generator),
        ValidatePatchTool(repo_path),
        VerifyPatchTool(repo_path, verifier),
    ):
        registry.register(tool)
