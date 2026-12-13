"""Backend orchestration service managing SQLite state and bounded background runs."""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from faultline.agent import InvestigationEngine, create_llm_provider
from faultline.api.schemas import (
    DashboardOverviewResponse,
    HealthResponse,
    InvestigationDetailResponse,
    RepoFileResponse,
    StartInvestigationRequest,
    StartInvestigationResponse,
    VerifyPatchRequest,
)
from faultline.config import ExecutionBudgetConfig, FaultlineSettings
from faultline.execution import DockerExecutionSandbox, select_sandbox
from faultline.interfaces.sandbox import WorkspacePathGuard
from faultline.logging import redact_secrets
from faultline.memory import InvestigationSummary, SQLiteInvestigationStore
from faultline.models import (
    EngineeringReport,
    InvestigationState,
    RepairVerdict,
    VerificationResult,
)
from faultline.repair import IndependentVerifier, RepairGenerator
from faultline.repo_intel import RepoAnalysisReport, analyze_repository

JobStatus = Literal["queued", "running", "completed", "failed"]


@dataclass
class _JobEntry:
    status: JobStatus
    state: InvestigationState | None = None
    report: EngineeringReport | None = None
    error_message: str | None = None


class InvestigationService:
    """Coordinates synchronous repo inspection and bounded async investigations."""

    def __init__(
        self,
        *,
        settings: FaultlineSettings | None = None,
        db_path: Path | None = None,
    ) -> None:
        self.settings = settings or FaultlineSettings()
        self.store = SQLiteInvestigationStore(
            db_path or (self.settings.data_dir / "faultline.db")
        )
        self._lock = threading.Lock()
        self._jobs: dict[str, _JobEntry] = {}
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="faultline-job")

    def shutdown(self) -> None:
        """Wait briefly and close worker threads."""
        self._executor.shutdown(wait=True)

    def _effective_budget(self, allow_host_fallback: bool) -> ExecutionBudgetConfig:
        return self.settings.budget.model_copy(
            update={
                "allow_untrusted_host_fallback": (
                    allow_host_fallback or self.settings.budget.allow_untrusted_host_fallback
                )
            }
        )

    def health(self) -> HealthResponse:
        return HealthResponse(
            docker_available=DockerExecutionSandbox().is_available(),
            default_provider=self.settings.llm.provider,
            default_model=self.settings.llm.model_name,
        )

    def analyze_repo(self, repo_path: str, query: str | None = None) -> RepoAnalysisReport:
        root = Path(repo_path)
        report, _ = analyze_repository(root, query=query)
        return report

    def read_repo_file(
        self,
        repo_path: str,
        file_path: str,
        *,
        start_line: int = 1,
        end_line: int = 200,
    ) -> RepoFileResponse:
        root = Path(repo_path)
        if not root.is_dir():
            raise FileNotFoundError(f"Repository path not found: {repo_path}")
        guard = WorkspacePathGuard(root)
        resolved = guard.resolve_inside(file_path)
        if not resolved.is_file():
            raise FileNotFoundError(f"File not found: {file_path}")
        lines = resolved.read_text(encoding="utf-8", errors="replace").splitlines()
        total = len(lines)
        start = min(start_line, max(1, total))
        capped_end = min(end_line, start + 249, total)
        content = "\n".join(redact_secrets(lines[i - 1]) for i in range(start, capped_end + 1))
        rel = resolved.relative_to(guard.root).as_posix()
        return RepoFileResponse(
            file_path=rel,
            start_line=start,
            end_line=capped_end,
            total_lines=total,
            content=content,
        )

    def list_investigations(self, *, limit: int = 25) -> list[InvestigationSummary]:
        return self.store.list_investigations(limit=limit)

    def dashboard(self) -> DashboardOverviewResponse:
        recent = self.store.list_investigations(limit=50)
        verified = sum(
            1 for r in recent if r.verification_verdict == RepairVerdict.VERIFIED_REPAIR
        )
        partial = sum(
            1 for r in recent if r.verification_verdict == RepairVerdict.PARTIALLY_VERIFIED_REPAIR
        )
        other = len(recent) - verified - partial
        with self._lock:
            active = sum(1 for j in self._jobs.values() if j.status in {"queued", "running"})
        return DashboardOverviewResponse(
            total_investigations=len(recent),
            verified_repairs=verified,
            partially_verified_repairs=partial,
            inconclusive_or_rejected=other,
            active_jobs=active,
            recent=recent[:20],
        )

    def start_investigation(self, req: StartInvestigationRequest) -> StartInvestigationResponse:
        repo = Path(req.repo_path)
        if not repo.is_dir():
            raise FileNotFoundError(f"Repository path does not exist: {req.repo_path}")

        budget = self._effective_budget(req.allow_host_fallback)
        sandbox = select_sandbox(budget)

        llm_cfg = self.settings.llm.model_copy(
            update={
                k: v
                for k, v in (("provider", req.provider), ("model_name", req.model_name))
                if v is not None
            }
        )
        effective_settings = self.settings.model_copy(update={"budget": budget, "llm": llm_cfg})
        llm = create_llm_provider(llm_cfg)

        job_id = f"inv-{uuid.uuid4().hex[:8]}"
        initial_state = InvestigationState(
            investigation_id=job_id,
            repository_path=str(repo.resolve()),
            bug_description=req.bug_description,
            initial_error=req.initial_error,
        )
        with self._lock:
            self._jobs[job_id] = _JobEntry(status="queued", state=initial_state)

        def _worker() -> None:
            with self._lock:
                self._jobs[job_id].status = "running"
            try:
                engine = InvestigationEngine(
                    settings=effective_settings,
                    sandbox=sandbox,
                    llm=llm,
                    memory=self.store,
                )
                state, report = engine.investigate(
                    repo,
                    req.bug_description,
                    initial_error=req.initial_error,
                    attempt_repair=req.attempt_repair,
                    investigation_id=job_id,
                )
                with self._lock:
                    self._jobs[job_id] = _JobEntry(
                        status="completed",
                        state=state,
                        report=report,
                    )
            except Exception as exc:  # noqa: BLE001
                with self._lock:
                    self._jobs[job_id] = _JobEntry(
                        status="failed",
                        state=initial_state,
                        error_message=f"{type(exc).__name__}: {exc}",
                    )

        self._executor.submit(_worker)
        return StartInvestigationResponse(investigation_id=job_id, status="queued")

    def get_investigation(self, investigation_id: str) -> InvestigationDetailResponse | None:
        with self._lock:
            job = self._jobs.get(investigation_id)
        if job is not None:
            traces = (
                self.store.load_traces(investigation_id)
                if job.status == "completed"
                else {}
            )
            return InvestigationDetailResponse(
                investigation_id=investigation_id,
                status=job.status,
                error_message=job.error_message,
                state=job.state,
                report=job.report,
                traces=traces,
            )

        state = self.store.load_state(investigation_id)
        if state is None:
            return None
        report = self.store.load_report(investigation_id)
        return InvestigationDetailResponse(
            investigation_id=investigation_id,
            status="completed",
            state=state,
            report=report,
            traces=self.store.load_traces(investigation_id),
        )

    def verify_patch(self, req: VerifyPatchRequest) -> VerificationResult:
        repo = Path(req.repo_path)
        if not repo.is_dir():
            raise FileNotFoundError(f"Repository path does not exist: {req.repo_path}")
        budget = self._effective_budget(req.allow_host_fallback)
        sandbox = select_sandbox(budget)
        generator = RepairGenerator()
        candidate = generator.propose_from_diff(
            repo,
            unified_diff=req.unified_diff,
            description=req.description,
        )
        verifier = IndependentVerifier(
            sandbox,
            timeout_seconds=budget.command_timeout_seconds,
        )
        return verifier.verify_patch(
            repo,
            candidate,
            reproduction_targets=req.reproduction_targets,
        )
