"""Phase 5: Repair Generation and Independent Verification Engine."""

from faultline.repair.diff import (
    DiffValidationError,
    apply_unified_diff,
    build_unified_diff,
    parse_unified_diff,
    validate_diff_paths,
)
from faultline.repair.generator import RepairEditSpec, RepairGenerator, RepairProposalBatch
from faultline.repair.tools import register_repair_tools
from faultline.repair.verifier import IndependentVerifier

__all__ = [
    "DiffValidationError",
    "IndependentVerifier",
    "RepairEditSpec",
    "RepairGenerator",
    "RepairProposalBatch",
    "apply_unified_diff",
    "build_unified_diff",
    "parse_unified_diff",
    "register_repair_tools",
    "validate_diff_paths",
]
