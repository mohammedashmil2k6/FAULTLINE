"""Structured runtime trace event and query models."""

from enum import StrEnum

from pydantic import BaseModel, Field

from faultline.models.experiment import TraceSummary


class TraceEventKind(StrEnum):
    """Supported Python trace event categories."""

    CALL = "call"
    RETURN = "return"
    EXCEPTION = "exception"


class TraceEvent(BaseModel):
    """Single bounded runtime observation from target repository execution."""

    seq: int = Field(ge=0)
    kind: TraceEventKind
    file_path: str
    line: int = Field(ge=0)
    function_name: str
    depth: int = Field(ge=0)
    elapsed_ms: float = Field(ge=0.0)
    locals_snapshot: dict[str, str] = Field(default_factory=dict)
    return_preview: str | None = None
    exception_type: str | None = None
    exception_message: str | None = None


class ExecutionTrace(BaseModel):
    """Queryable collection of bounded trace events from a single test run."""

    trace_id: str
    events: list[TraceEvent] = Field(default_factory=list)
    total_events_seen: int = Field(default=0, ge=0)
    truncated: bool = False
    redacted_keys_count: int = Field(default=0, ge=0)
    duration_ms: float = Field(default=0.0, ge=0.0)
    summary: TraceSummary = Field(default_factory=TraceSummary)

    def exceptions(self) -> list[TraceEvent]:
        """Return all captured exception events in chronological order."""
        return [ev for ev in self.events if ev.kind == TraceEventKind.EXCEPTION]

    def events_for_function(self, name: str) -> list[TraceEvent]:
        """Return all events matching a function name."""
        return [ev for ev in self.events if ev.function_name == name]

    def calls_for_function(self, name: str) -> list[TraceEvent]:
        """Return CALL events matching a function name."""
        return [
            ev
            for ev in self.events
            if ev.function_name == name and ev.kind == TraceEventKind.CALL
        ]

    def events_for_file(self, relative_path: str) -> list[TraceEvent]:
        """Return events occurring inside relative_path."""
        normalized = relative_path.replace("\\", "/")
        return [ev for ev in self.events if ev.file_path == normalized]

    def to_compact_timeline(self, *, limit: int = 30) -> list[str]:
        """Format a concise timeline suitable for reports or bounded LLM prompts."""
        lines: list[str] = []
        for ev in self.events[:limit]:
            indent = "  " * min(ev.depth, 6)
            loc = f"{ev.file_path}:{ev.line}"
            if ev.kind == TraceEventKind.CALL:
                args = ", ".join(f"{k}={v}" for k, v in ev.locals_snapshot.items())
                lines.append(f"{indent}-> {ev.function_name}({args}) [{loc}]")
            elif ev.kind == TraceEventKind.RETURN:
                ret = f" => {ev.return_preview}" if ev.return_preview is not None else ""
                lines.append(f"{indent}<- {ev.function_name}{ret} [{loc}]")
            else:
                lines.append(
                    f"{indent}!! {ev.exception_type}: {ev.exception_message or ''} [{loc}]"
                )
        return lines
