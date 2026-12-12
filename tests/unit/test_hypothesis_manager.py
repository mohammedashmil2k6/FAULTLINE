"""Unit tests for HypothesisManager epistemic invariants and ranking."""

import pytest

from faultline.agent import HypothesisManager
from faultline.models import EpistemicKind, HypothesisStatus, InvestigationState


def test_hypothesis_cannot_be_confirmed_by_model_guess_alone() -> None:
    state = InvestigationState(
        investigation_id="inv-1",
        repository_path="/tmp/repo",
        bug_description="Cart total wrong",
    )
    mgr = HypothesisManager(state)
    h1 = mgr.add_hypothesis("Discount applied twice", initial_confidence=0.6)
    guess_ev = mgr.record_evidence(
        kind=EpistemicKind.MODEL_HYPOTHESIS,
        summary="LLM thinks discount is applied twice",
        source_ref="ollama",
    )
    mgr.apply_outcome(
        h1.hypothesis_id,
        supports=True,
        evidence_id=guess_ev.evidence_id,
        evidence_kind=EpistemicKind.MODEL_HYPOTHESIS,
        experiment_result="No test run yet",
        confidence_delta=0.3,
    )
    assert h1.status == HypothesisStatus.SUPPORTED
    assert h1.status != HypothesisStatus.CONFIRMED

    fact_ev = mgr.record_evidence(
        kind=EpistemicKind.OBSERVED_FACT,
        summary="pytest showed 64.0 != 80.0",
        source_ref="exp-1",
    )
    mgr.apply_outcome(
        h1.hypothesis_id,
        supports=True,
        evidence_id=fact_ev.evidence_id,
        evidence_kind=EpistemicKind.OBSERVED_FACT,
        experiment_result="Failing assertion confirmed double discount",
        confidence_delta=0.1,
    )
    assert h1.status == HypothesisStatus.CONFIRMED


def test_hypothesis_weakening_rejection_and_ranking() -> None:
    state = InvestigationState(
        investigation_id="inv-2",
        repository_path="/tmp/repo",
        bug_description="Cache stale",
    )
    mgr = HypothesisManager(state)
    h_bad = mgr.add_hypothesis("Stale Redis cache", initial_confidence=0.45)
    h_good = mgr.add_hypothesis("Boundary off-by-one", initial_confidence=0.4)

    # Deduplication returns existing hypothesis.
    assert mgr.add_hypothesis("  stale redis cache ") is h_bad

    c1 = mgr.record_evidence(
        kind=EpistemicKind.OBSERVED_FACT, summary="No Redis in repo", source_ref="scan"
    )
    c2 = mgr.record_evidence(
        kind=EpistemicKind.OBSERVED_FACT, summary="Stateless function", source_ref="inspect"
    )
    mgr.apply_outcome(
        h_bad.hypothesis_id,
        supports=False,
        evidence_id=c1.evidence_id,
        evidence_kind=EpistemicKind.OBSERVED_FACT,
        experiment_result="Contradicted",
        confidence_delta=0.15,
    )
    assert h_bad.status == HypothesisStatus.WEAKENED

    mgr.apply_outcome(
        h_bad.hypothesis_id,
        supports=False,
        evidence_id=c2.evidence_id,
        evidence_kind=EpistemicKind.OBSERVED_FACT,
        experiment_result="Rejected",
        confidence_delta=0.15,
    )
    assert h_bad.status == HypothesisStatus.REJECTED

    s1 = mgr.record_evidence(
        kind=EpistemicKind.OBSERVED_FACT, summary="Boundary failed", source_ref="pytest"
    )
    mgr.apply_outcome(
        h_good.hypothesis_id,
        supports=True,
        evidence_id=s1.evidence_id,
        evidence_kind=EpistemicKind.OBSERVED_FACT,
        experiment_result="Confirmed",
        confidence_delta=0.4,
    )
    ranked = mgr.ranked()
    assert ranked[0].hypothesis_id == h_good.hypothesis_id
    assert ranked[-1].hypothesis_id == h_bad.hypothesis_id

    with pytest.raises(KeyError):
        mgr.apply_outcome(
            "missing",
            supports=True,
            evidence_id="e",
            evidence_kind=EpistemicKind.OBSERVED_FACT,
            experiment_result="x",
        )
