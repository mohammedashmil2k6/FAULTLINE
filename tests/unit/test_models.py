"""Unit tests for core domain models and epistemic invariants."""

import pytest
from pydantic import ValidationError

from faultline.models import (
    EngineeringReport,
    EpistemicKind,
    EvidenceItem,
    Hypothesis,
    HypothesisStatus,
    InvestigationPhase,
    InvestigationState,
    RepairVerdict,
    VerificationResult,
)


def test_hypothesis_confidence_bounds() -> None:
    hyp = Hypothesis(hypothesis_id="h1", description="Off-by-one in discount loop", confidence=0.5)
    assert hyp.status == HypothesisStatus.UNTESTED

    with pytest.raises(ValidationError):
        Hypothesis(hypothesis_id="h2", description="Invalid confidence", confidence=1.5)


def test_investigation_state_tracks_evidence_epistemic_kind() -> None:
    ev = EvidenceItem(
        evidence_id="e1",
        kind=EpistemicKind.OBSERVED_FACT,
        summary="pytest test_checkout failed with AssertionError",
        source_ref="tests/test_checkout.py:18",
    )
    state = InvestigationState(
        investigation_id="inv-001",
        repository_path="/tmp/repo",
        bug_description="Discount applied twice",
        evidence=[ev],
    )
    assert state.phase == InvestigationPhase.OBSERVE
    assert state.evidence[0].kind == EpistemicKind.OBSERVED_FACT


def test_verification_defaults_to_unverified() -> None:
    result = VerificationResult(patch_id="p1", applied_cleanly=True)
    report = EngineeringReport(investigation_id="inv-001", bug_summary="Double discount")
    assert result.verdict == RepairVerdict.UNVERIFIED_CANDIDATE
    assert report.verification_verdict == RepairVerdict.INVESTIGATION_INCONCLUSIVE
