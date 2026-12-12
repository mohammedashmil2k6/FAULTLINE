"""In-process bounded sys.settrace collector scoped to a target workspace."""

import sys
import time
import uuid
from pathlib import Path
from types import FrameType, TracebackType
from typing import Any

from faultline.interfaces.sandbox import PathEscapeError, WorkspacePathGuard
from faultline.models.experiment import TraceSummary
from faultline.tracing.models import ExecutionTrace, TraceEvent, TraceEventKind
from faultline.tracing.policy import SensitiveDataFilter, TraceCapturePolicy

_IGNORED_TRACE_PARTS: frozenset[str] = frozenset(
    {".venv", "venv", "site-packages", "__pycache__", ".pytest_cache"}
)


class RuntimeTracer:
    """Context manager that traces calls, returns, and exceptions inside workspace_root."""

    def __init__(
        self,
        workspace_root: Path,
        policy: TraceCapturePolicy | None = None,
    ) -> None:
        self.guard = WorkspacePathGuard(workspace_root)
        self.policy = policy or TraceCapturePolicy()
        self._events: list[TraceEvent] = []
        self._total_seen = 0
        self._redacted_count = 0
        self._truncated = False
        self._depth = 0
        self._started_perf = 0.0
        self._previous_trace: Any = None
        self._path_cache: dict[str, str | None] = {}

    def _resolve_workspace_rel(self, filename: str) -> str | None:
        """Return POSIX relative path if filename belongs to workspace_root, else None."""
        cached = self._path_cache.get(filename)
        if filename in self._path_cache:
            return cached
        if (
            not filename
            or filename.startswith("<")
            or filename.endswith("_faultline_trace_plugin.py")
        ):
            self._path_cache[filename] = None
            return None
        try:
            resolved = self.guard.resolve_inside(filename)
        except (PathEscapeError, OSError):
            self._path_cache[filename] = None
            return None
        rel = resolved.relative_to(self.guard.root).as_posix()
        parts = set(rel.split("/"))
        if parts & _IGNORED_TRACE_PARTS:
            self._path_cache[filename] = None
            return None
        if self.policy.include_path_prefixes and not any(
            rel.startswith(prefix.lstrip("/")) for prefix in self.policy.include_path_prefixes
        ):
            self._path_cache[filename] = None
            return None
        self._path_cache[filename] = rel
        return rel

    def _record_event(self, event: TraceEvent) -> None:
        self._total_seen += 1
        if len(self._events) >= self.policy.max_events:
            self._truncated = True
            return
        self._events.append(event)

    def _trace_dispatch(self, frame: FrameType, event: str, arg: Any) -> Any:
        rel_path = self._resolve_workspace_rel(frame.f_code.co_filename)
        if rel_path is None:
            return None

        elapsed_ms = round((time.perf_counter() - self._started_perf) * 1000.0, 3)
        func_name = frame.f_code.co_name

        if event == "call":
            if self._depth >= self.policy.max_call_depth:
                return None
            if self.policy.capture_calls:
                snap, redacted = SensitiveDataFilter.sanitize_locals(frame.f_locals, self.policy)
                self._redacted_count += redacted
                self._record_event(
                    TraceEvent(
                        seq=self._total_seen,
                        kind=TraceEventKind.CALL,
                        file_path=rel_path,
                        line=frame.f_lineno,
                        function_name=func_name,
                        depth=self._depth,
                        elapsed_ms=elapsed_ms,
                        locals_snapshot=snap,
                    )
                )
            self._depth += 1
            return self._trace_dispatch

        if event == "return":
            self._depth = max(0, self._depth - 1)
            if self.policy.capture_returns:
                ret_str, redacted = SensitiveDataFilter.sanitize_value(
                    arg, max_length=self.policy.max_value_length
                )
                if redacted:
                    self._redacted_count += 1
                self._record_event(
                    TraceEvent(
                        seq=self._total_seen,
                        kind=TraceEventKind.RETURN,
                        file_path=rel_path,
                        line=frame.f_lineno,
                        function_name=func_name,
                        depth=self._depth,
                        elapsed_ms=elapsed_ms,
                        return_preview=ret_str,
                    )
                )
            return None

        if event == "exception" and self.policy.capture_exceptions:
            exc_type, exc_val, _ = arg
            exc_name = exc_type.__name__ if exc_type is not None else "Exception"
            msg, redacted = SensitiveDataFilter.sanitize_text(
                str(exc_val), max_length=self.policy.max_value_length
            )
            if redacted:
                self._redacted_count += 1
            self._record_event(
                TraceEvent(
                    seq=self._total_seen,
                    kind=TraceEventKind.EXCEPTION,
                    file_path=rel_path,
                    line=frame.f_lineno,
                    function_name=func_name,
                    depth=max(0, self._depth - 1),
                    elapsed_ms=elapsed_ms,
                    exception_type=exc_name,
                    exception_message=msg,
                )
            )
        return self._trace_dispatch

    def __enter__(self) -> "RuntimeTracer":
        self._started_perf = time.perf_counter()
        self._previous_trace = sys.gettrace()
        sys.settrace(self._trace_dispatch)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        sys.settrace(self._previous_trace)

    def build_trace(self) -> ExecutionTrace:
        """Build the immutable ExecutionTrace and TraceSummary from collected events."""
        duration_ms = round((time.perf_counter() - self._started_perf) * 1000.0, 3)
        calls_count = sum(1 for ev in self._events if ev.kind == TraceEventKind.CALL)
        exc_labels = [
            f"{ev.exception_type}: {ev.exception_message} ({ev.file_path}:{ev.line})"
            for ev in self._events
            if ev.kind == TraceEventKind.EXCEPTION
        ]
        summary = TraceSummary(
            captured_calls=calls_count,
            exceptions=exc_labels[:20],
            redacted_keys_count=self._redacted_count,
            truncated=self._truncated,
        )
        return ExecutionTrace(
            trace_id=f"trace-{uuid.uuid4().hex[:8]}",
            events=list(self._events),
            total_events_seen=self._total_seen,
            truncated=self._truncated,
            redacted_keys_count=self._redacted_count,
            duration_ms=duration_ms,
            summary=summary,
        )
