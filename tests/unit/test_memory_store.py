"""Unit and integration tests for Phase 6 SQLite persistent investigation memory."""

import json
from pathlib import Path

import pytest

from faultline.agent import InvestigationEngine
from faultline.cli import main
from faultline.config import ExecutionBudgetConfig, FaultlineSettings
from faultline.execution import DockerExecutionSandbox, UntrustedHostFallbackSandbox
from faultline.interfaces import DeterministicFallbackProvider
from faultline.memory import CorruptedMemoryStoreError, SQLiteInvestigationStore
from faultline.models import (
    EngineeringReport,
    InvestigationPhase,
    InvestigationState,
    RepairVerdict,
)


def test_sqlite_store_crud_and_similarity_ranking(tmp_path: Path) -> None:
    db_path = tmp_path / "faultline.db"
    store = SQLiteInvestigationStore(db_path)

    s1 = InvestigationState(
        investigation_id="inv-cart",
        repository_path="/tmp/shop",
        bug_description="Shopping cart discount applied twice with token=secret_123",
        phase=InvestigationPhase.REPORT,
        relevant_files=["src/cart.py"],
    )
    r1 = EngineeringReport(
        investigation_id="inv-cart",
        bug_summary="Shopping cart discount applied twice",
        root_cause="apply_discount multiplies twice",
        confidence=0.9,
        verification_verdict=RepairVerdict.VERIFIED_REPAIR,
    )
    s2 = InvestigationState(
        investigation_id="inv-auth",
        repository_path="/tmp/auth",
        bug_description="JWT login signature failure",
        phase=InvestigationPhase.REPORT,
    )
    r2 = EngineeringReport(
        investigation_id="inv-auth",
        bug_summary="JWT login signature failure",
        root_cause="Clock skew",
        confidence=0.5,
        verification_verdict=RepairVerdict.INVESTIGATION_INCONCLUSIVE,
    )

    store.save_state(s1)
    store.save_report(r1)
    store.save_state(s2)
    store.save_report(r2)

    loaded = store.load_state("inv-cart")
    assert loaded is not None
    assert "secret_123" not in loaded.bug_description
    assert "[REDACTED]" in loaded.bug_description

    loaded_report = store.load_report("inv-cart")
    assert loaded_report is not None
    assert loaded_report.verification_verdict == RepairVerdict.VERIFIED_REPAIR

    similar = store.search_similar("discount applied twice in cart", limit=2)
    assert len(similar) == 1
    assert similar[0].investigation_id == "inv-cart"

    history = store.list_investigations(limit=10)
    assert {item.investigation_id for item in history} == {"inv-cart", "inv-auth"}

    assert store.delete_investigation("inv-auth") is True
    assert store.load_state("inv-auth") is None


def test_investigation_retrieves_prior_case_and_persists_via_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: object
) -> None:
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "src" / "calc.py").write_text(
        "def discount(total: float, rate: float) -> float:\n"
        "    return total * (1.0 - rate) * (1.0 - rate)\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_calc.py").write_text(
        "from calc import discount\n\n"
        "def test_discount() -> None:\n"
        "    assert discount(100.0, 0.1) == 90.0\n",
        encoding="utf-8",
    )

    db_path = tmp_path / "memory.db"
    store = SQLiteInvestigationStore(db_path)
    store.save_report(
        EngineeringReport(
            investigation_id="inv-prior",
            bug_summary="discount rate applied twice in checkout",
            root_cause="Repeated multiplication by (1 - rate)",
            confidence=0.85,
            verification_verdict=RepairVerdict.VERIFIED_REPAIR,
        )
    )

    settings = FaultlineSettings(
        budget=ExecutionBudgetConfig(allow_untrusted_host_fallback=True)
    )
    engine = InvestigationEngine(
        settings=settings,
        sandbox=UntrustedHostFallbackSandbox(allow_fallback=True),
        llm=DeterministicFallbackProvider(),
        memory=store,
    )
    state, report = engine.investigate(repo, "discount rate applied twice")

    # Retrieved prior case as unverified historical hint, still ran its own experiment.
    assert any(
        ev.source_ref == "memory:inv-prior" and "requires independent verification" in ev.summary
        for ev in state.evidence
    )
    assert report.experiments_run == 1
    assert store.load_state(state.investigation_id) is not None

    # Verify CLI `faultline history` and `faultline show`.
    monkeypatch.setattr(DockerExecutionSandbox, "is_available", lambda self: False)
    assert main(["history", "--db-path", str(db_path), "--json"]) == 0
    hist_out = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert any(row["investigation_id"] == state.investigation_id for row in hist_out)

    assert main(["show", state.investigation_id, "--db-path", str(db_path), "--json"]) == 0
    show_out = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert show_out["report"]["investigation_id"] == state.investigation_id


def test_corrupted_sqlite_db_raises_clean_error_and_releases_handle(tmp_path: Path) -> None:
    corrupt_db = tmp_path / "corrupt.db"
    corrupt_db.write_bytes(b"NOT A VALID SQLITE FILE")
    with pytest.raises(CorruptedMemoryStoreError):
        SQLiteInvestigationStore(corrupt_db)
    # On Windows, unlinking immediately verifies the SQLite file handle was closed.
    corrupt_db.unlink()
    assert not corrupt_db.exists()
