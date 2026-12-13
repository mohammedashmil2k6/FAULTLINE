"""SQLite-backed persistent investigation memory and similarity retrieval."""

import contextlib
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from faultline.logging import redact_secrets
from faultline.models.investigation import (
    EngineeringReport,
    InvestigationPhase,
    InvestigationState,
    StoppingReason,
)
from faultline.models.repair import RepairVerdict
from faultline.repo_intel.index import tokenize_query
from faultline.tracing.models import ExecutionTrace


class InvestigationSummary(BaseModel):
    """Lightweight summary row for dashboards and CLI history listings."""

    investigation_id: str
    repository_path: str
    bug_description: str
    phase: InvestigationPhase
    stopping_reason: StoppingReason | None = None
    verification_verdict: RepairVerdict = RepairVerdict.INVESTIGATION_INCONCLUSIVE
    experiments_count: int = Field(default=0, ge=0)
    started_at: datetime


def _redact_json_value(value: Any) -> Any:
    """Recursively redact secret patterns in serialized JSON structures without breaking syntax."""
    if isinstance(value, str):
        return redact_secrets(value)
    if isinstance(value, list):
        return [_redact_json_value(item) for item in value]
    if isinstance(value, dict):
        return {k: _redact_json_value(v) for k, v in value.items()}
    return value


class CorruptedMemoryStoreError(RuntimeError):
    """Raised when the SQLite investigation database cannot be opened or parsed."""


class SQLiteInvestigationStore:
    """Persistent SQLite storage for investigation states, reports, and case retrieval."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        try:
            with contextlib.closing(sqlite3.connect(str(self.db_path), timeout=10.0)) as conn:
                conn.row_factory = sqlite3.Row
                with conn:
                    yield conn
        except sqlite3.DatabaseError as exc:
            raise CorruptedMemoryStoreError(
                f"SQLite memory store '{self.db_path}' is corrupted or unreadable: {exc}"
            ) from exc

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS investigations (
                    investigation_id TEXT PRIMARY KEY,
                    repository_path TEXT NOT NULL,
                    bug_description TEXT NOT NULL,
                    phase TEXT NOT NULL,
                    stopping_reason TEXT,
                    experiments_count INTEGER NOT NULL DEFAULT 0,
                    started_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    search_tokens TEXT NOT NULL DEFAULT '',
                    state_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS engineering_reports (
                    investigation_id TEXT PRIMARY KEY,
                    bug_summary TEXT NOT NULL,
                    root_cause TEXT,
                    confidence REAL NOT NULL DEFAULT 0.0,
                    verification_verdict TEXT NOT NULL,
                    search_tokens TEXT NOT NULL DEFAULT '',
                    report_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                );

                CREATE TABLE IF NOT EXISTS experiment_traces (
                    experiment_id TEXT PRIMARY KEY,
                    investigation_id TEXT NOT NULL,
                    trace_json TEXT NOT NULL
                );
                """
            )

    def save_state(self, state: InvestigationState) -> None:
        """Persist or update an InvestigationState record."""
        tokens = " ".join(
            tokenize_query(
                f"{state.bug_description} {state.initial_error or ''} "
                f"{' '.join(state.relevant_files)} {' '.join(state.root_cause_candidates)}"
            )
        )
        sanitized_json = json.dumps(_redact_json_value(state.model_dump(mode="json")))
        now_iso = datetime.now().isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO investigations (
                    investigation_id, repository_path, bug_description, phase,
                    stopping_reason, experiments_count, started_at, updated_at,
                    search_tokens, state_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(investigation_id) DO UPDATE SET
                    phase = excluded.phase,
                    stopping_reason = excluded.stopping_reason,
                    experiments_count = excluded.experiments_count,
                    updated_at = excluded.updated_at,
                    search_tokens = excluded.search_tokens,
                    state_json = excluded.state_json
                """,
                (
                    state.investigation_id,
                    state.repository_path,
                    redact_secrets(state.bug_description),
                    str(state.phase),
                    str(state.stopping_reason) if state.stopping_reason else None,
                    len(state.experiments),
                    state.started_at.isoformat(),
                    now_iso,
                    tokens,
                    sanitized_json,
                ),
            )

    def load_state(self, investigation_id: str) -> InvestigationState | None:
        """Load an InvestigationState by ID, or return None if absent."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT state_json FROM investigations WHERE investigation_id = ?",
                (investigation_id,),
            ).fetchone()
        if row is None:
            return None
        return InvestigationState.model_validate_json(str(row["state_json"]))

    def save_report(self, report: EngineeringReport) -> None:
        """Persist or update the final EngineeringReport."""
        tokens = " ".join(
            tokenize_query(f"{report.bug_summary} {report.root_cause or ''}")
        )
        sanitized_json = json.dumps(_redact_json_value(report.model_dump(mode="json")))
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO engineering_reports (
                    investigation_id, bug_summary, root_cause, confidence,
                    verification_verdict, search_tokens, report_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(investigation_id) DO UPDATE SET
                    bug_summary = excluded.bug_summary,
                    root_cause = excluded.root_cause,
                    confidence = excluded.confidence,
                    verification_verdict = excluded.verification_verdict,
                    search_tokens = excluded.search_tokens,
                    report_json = excluded.report_json
                """,
                (
                    report.investigation_id,
                    redact_secrets(report.bug_summary),
                    redact_secrets(report.root_cause) if report.root_cause else None,
                    report.confidence,
                    str(report.verification_verdict),
                    tokens,
                    sanitized_json,
                ),
            )

    def load_report(self, investigation_id: str) -> EngineeringReport | None:
        """Load an EngineeringReport by investigation_id, or return None if absent."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT report_json FROM engineering_reports WHERE investigation_id = ?",
                (investigation_id,),
            ).fetchone()
        if row is None:
            return None
        return EngineeringReport.model_validate_json(str(row["report_json"]))

    def list_investigations(self, *, limit: int = 20) -> list[InvestigationSummary]:
        """Return recent investigations ordered newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT i.investigation_id, i.repository_path, i.bug_description,
                       i.phase, i.stopping_reason, i.experiments_count, i.started_at,
                       r.verification_verdict
                FROM investigations i
                LEFT JOIN engineering_reports r
                  ON i.investigation_id = r.investigation_id
                ORDER BY i.started_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        summaries: list[InvestigationSummary] = []
        for row in rows:
            verdict_raw = row["verification_verdict"]
            verdict = (
                RepairVerdict(verdict_raw)
                if verdict_raw
                else RepairVerdict.INVESTIGATION_INCONCLUSIVE
            )
            stopping_raw = row["stopping_reason"]
            summaries.append(
                InvestigationSummary(
                    investigation_id=str(row["investigation_id"]),
                    repository_path=str(row["repository_path"]),
                    bug_description=str(row["bug_description"]),
                    phase=InvestigationPhase(str(row["phase"])),
                    stopping_reason=StoppingReason(stopping_raw) if stopping_raw else None,
                    verification_verdict=verdict,
                    experiments_count=int(row["experiments_count"]),
                    started_at=datetime.fromisoformat(str(row["started_at"])),
                )
            )
        return summaries

    def search_similar(self, bug_description: str, limit: int = 5) -> list[EngineeringReport]:
        """Retrieve relevant historical reports ranked by token overlap and verification status."""
        query_tokens = set(tokenize_query(bug_description))
        if not query_tokens:
            return []

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT search_tokens, verification_verdict, confidence, report_json
                FROM engineering_reports
                ORDER BY created_at DESC
                LIMIT 200
                """
            ).fetchall()

        scored: list[tuple[float, EngineeringReport]] = []
        for row in rows:
            row_tokens = set(str(row["search_tokens"]).split())
            overlap = query_tokens & row_tokens
            if not overlap:
                continue
            jaccard = len(overlap) / len(query_tokens | row_tokens)
            score = len(overlap) * 2.0 + jaccard
            if row["verification_verdict"] == RepairVerdict.VERIFIED_REPAIR:
                score += 0.5
            score += float(row["confidence"]) * 0.25
            report = EngineeringReport.model_validate_json(str(row["report_json"]))
            scored.append((score, report))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [report for _, report in scored[:limit]]

    def save_trace(self, investigation_id: str, experiment_id: str, trace: ExecutionTrace) -> None:
        """Persist a redacted ExecutionTrace linked to an experiment and investigation."""
        sanitized_json = json.dumps(_redact_json_value(trace.model_dump(mode="json")))
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO experiment_traces (experiment_id, investigation_id, trace_json)
                VALUES (?, ?, ?)
                ON CONFLICT(experiment_id) DO UPDATE SET
                    investigation_id = excluded.investigation_id,
                    trace_json = excluded.trace_json
                """,
                (experiment_id, investigation_id, sanitized_json),
            )

    def load_traces(self, investigation_id: str) -> dict[str, ExecutionTrace]:
        """Load all persisted ExecutionTrace records for an investigation keyed by experiment_id."""
        with self._connect() as conn:
            rows = conn.execute(
                (
                    "SELECT experiment_id, trace_json FROM experiment_traces "
                    "WHERE investigation_id = ?"
                ),
                (investigation_id,),
            ).fetchall()
        return {
            str(row["experiment_id"]): ExecutionTrace.model_validate_json(str(row["trace_json"]))
            for row in rows
        }

    def delete_investigation(self, investigation_id: str) -> bool:
        """Delete an investigation and its report. Return True if a row was removed."""
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM experiment_traces WHERE investigation_id = ?",
                (investigation_id,),
            )
            conn.execute(
                "DELETE FROM engineering_reports WHERE investigation_id = ?",
                (investigation_id,),
            )
            cur = conn.execute(
                "DELETE FROM investigations WHERE investigation_id = ?",
                (investigation_id,),
            )
            return cur.rowcount > 0
