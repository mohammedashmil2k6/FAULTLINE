"""FastAPI application exposing FAULTLINE's debugging and verification APIs."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from faultline import __version__
from faultline.api.schemas import (
    DashboardOverviewResponse,
    HealthResponse,
    HistorySearchResponse,
    InvestigationDetailResponse,
    RepoAnalyzeRequest,
    RepoAnalyzeResponse,
    RepoFileRequest,
    RepoFileResponse,
    StartInvestigationRequest,
    StartInvestigationResponse,
    VerifyPatchRequest,
    VerifyPatchResponse,
)
from faultline.api.service import InvestigationService
from faultline.config import FaultlineSettings
from faultline.execution import InvalidTargetError, SandboxUnavailableError
from faultline.interfaces.sandbox import PathEscapeError
from faultline.memory import InvestigationSummary
from faultline.models import RepairVerdict
from faultline.repair import DiffValidationError


def create_app(
    *,
    settings: FaultlineSettings | None = None,
    db_path: Path | None = None,
    frontend_dist_dir: Path | None = None,
) -> FastAPI:
    """Create and configure the FAULTLINE FastAPI application."""
    service = InvestigationService(settings=settings, db_path=db_path)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            service.shutdown()

    app = FastAPI(
        title="FAULTLINE API",
        version=__version__,
        description="Evidence-driven autonomous debugging, tracing, and repair API.",
        lifespan=lifespan,
    )
    app.state.service = service

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health", response_model=HealthResponse)
    def get_health() -> HealthResponse:
        return service.health()

    @app.get("/api/dashboard", response_model=DashboardOverviewResponse)
    def get_dashboard() -> DashboardOverviewResponse:
        return service.dashboard()

    @app.get("/api/investigations", response_model=list[InvestigationSummary])
    def list_investigations(limit: int = 25) -> list[InvestigationSummary]:
        return service.list_investigations(limit=max(1, min(limit, 100)))

    @app.post("/api/investigations", response_model=StartInvestigationResponse, status_code=202)
    def start_investigation(req: StartInvestigationRequest) -> StartInvestigationResponse:
        try:
            return service.start_investigation(req)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except SandboxUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/investigations/{investigation_id}", response_model=InvestigationDetailResponse)
    def get_investigation(investigation_id: str) -> InvestigationDetailResponse:
        detail = service.get_investigation(investigation_id)
        if detail is None:
            raise HTTPException(
                status_code=404,
                detail=f"Unknown investigation: {investigation_id}",
            )
        return detail

    @app.get("/api/history/search", response_model=HistorySearchResponse)
    def search_history(query: str, limit: int = 10) -> HistorySearchResponse:
        reports = service.store.search_similar(query, limit=max(1, min(limit, 50)))
        counts: dict[RepairVerdict, int] = {}
        for r in reports:
            counts[r.verification_verdict] = counts.get(r.verification_verdict, 0) + 1
        return HistorySearchResponse(results=reports, verdicts_count=counts)

    @app.post("/api/repo/analyze", response_model=RepoAnalyzeResponse)
    def analyze_repo(req: RepoAnalyzeRequest) -> RepoAnalyzeResponse:
        try:
            return RepoAnalyzeResponse(analysis=service.analyze_repo(req.repo_path, req.query))
        except FileNotFoundError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/repo/file", response_model=RepoFileResponse)
    def read_repo_file(req: RepoFileRequest) -> RepoFileResponse:
        try:
            return service.read_repo_file(
                req.repo_path,
                req.file_path,
                start_line=req.start_line,
                end_line=req.end_line,
            )
        except PathEscapeError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/patches/verify", response_model=VerifyPatchResponse)
    def verify_patch(req: VerifyPatchRequest) -> VerifyPatchResponse:
        try:
            res = service.verify_patch(req)
            return VerifyPatchResponse(verification=res)
        except (FileNotFoundError, DiffValidationError, InvalidTargetError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except SandboxUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    if frontend_dist_dir is not None and frontend_dist_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(frontend_dist_dir), html=True), name="frontend")

    return app
