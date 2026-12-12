"""Allowlisted, path-confined tools for the FAULTLINE investigation agent."""

from pathlib import Path

from pydantic import BaseModel, Field

from faultline.execution.runner import ExperimentComparison, ExperimentRunner, parse_pytest_summary
from faultline.interfaces.sandbox import WorkspacePathGuard
from faultline.interfaces.tools import ToolRegistry
from faultline.logging import redact_secrets
from faultline.models.experiment import TraceSummary
from faultline.models.repository import SymbolInfo, TestTarget
from faultline.repo_intel.index import RelevantCandidate, RepositoryIndex
from faultline.tracing.policy import TraceCapturePolicy


class InspectRepositoryIn(BaseModel):
    query: str | None = None
    limit: int = Field(default=6, ge=1, le=20)


class InspectRepositoryOut(BaseModel):
    summary: str
    python_files: int
    test_files: int
    test_targets: list[TestTarget]
    relevant_candidates: list[RelevantCandidate]


class InspectRepositoryTool:
    name = "inspect_repository"
    description = "Summarize repository structure, tests, and files matching a bug query."
    input_schema = InspectRepositoryIn
    output_schema = InspectRepositoryOut

    def __init__(self, index: RepositoryIndex) -> None:
        self._index = index

    def execute(self, args: InspectRepositoryIn) -> InspectRepositoryOut:
        candidates = (
            self._index.detect_relevant_code(args.query, limit=args.limit) if args.query else []
        )
        return InspectRepositoryOut(
            summary=self._index.repo_map.summary,
            python_files=self._index.repo_map.python_files,
            test_files=self._index.repo_map.test_files,
            test_targets=self._index.repo_map.test_targets[:25],
            relevant_candidates=candidates,
        )


class InspectFileIn(BaseModel):
    file_path: str
    start_line: int = Field(default=1, ge=1)
    end_line: int = Field(default=120, ge=1)


class InspectFileOut(BaseModel):
    file_path: str
    start_line: int
    end_line: int
    total_lines: int
    content: str


class InspectFileTool:
    name = "inspect_file"
    description = "Read a bounded line slice (max 150 lines) of a file inside the repository."
    input_schema = InspectFileIn
    output_schema = InspectFileOut

    def __init__(self, workspace_root: Path) -> None:
        self._guard = WorkspacePathGuard(workspace_root)

    def execute(self, args: InspectFileIn) -> InspectFileOut:
        resolved = self._guard.resolve_inside(args.file_path)
        if not resolved.is_file():
            raise FileNotFoundError(f"File not found: {args.file_path}")
        lines = resolved.read_text(encoding="utf-8", errors="replace").splitlines()
        total = len(lines)
        start = min(args.start_line, max(1, total))
        capped_end = min(args.end_line, start + 149, total)
        numbered = [
            f"{idx}: {redact_secrets(lines[idx - 1])}" for idx in range(start, capped_end + 1)
        ]
        rel = resolved.relative_to(self._guard.root).as_posix()
        return InspectFileOut(
            file_path=rel,
            start_line=start,
            end_line=capped_end,
            total_lines=total,
            content="\n".join(numbered),
        )


class FindSymbolIn(BaseModel):
    query: str = Field(min_length=1)


class FindSymbolOut(BaseModel):
    matches: list[SymbolInfo]


class FindSymbolTool:
    name = "find_symbol"
    description = "Find Python classes, functions, or methods matching a name or substring."
    input_schema = FindSymbolIn
    output_schema = FindSymbolOut

    def __init__(self, index: RepositoryIndex) -> None:
        self._index = index

    def execute(self, args: FindSymbolIn) -> FindSymbolOut:
        return FindSymbolOut(matches=self._index.find_symbol(args.query)[:20])


class FindReferencesIn(BaseModel):
    symbol_name: str = Field(min_length=1)


class ReferenceLocation(BaseModel):
    file_path: str
    line: int
    context_symbol: str


class FindReferencesOut(BaseModel):
    references: list[ReferenceLocation]


class FindReferencesTool:
    name = "find_references"
    description = "Locate static AST references to a symbol across the repository."
    input_schema = FindReferencesIn
    output_schema = FindReferencesOut

    def __init__(self, index: RepositoryIndex) -> None:
        self._index = index

    def execute(self, args: FindReferencesIn) -> FindReferencesOut:
        hits = self._index.find_references(args.symbol_name)[:30]
        return FindReferencesOut(
            references=[
                ReferenceLocation(
                    file_path=h.file_path,
                    line=h.line,
                    context_symbol=h.context_symbol,
                )
                for h in hits
            ]
        )


class GetCallGraphIn(BaseModel):
    symbol_name: str = Field(min_length=1)


class GetCallGraphOut(BaseModel):
    symbol_name: str
    callers: list[str]
    callees: list[str]


class GetCallGraphTool:
    name = "get_call_graph"
    description = "Query static callers and callees for a function or qualified symbol."
    input_schema = GetCallGraphIn
    output_schema = GetCallGraphOut

    def __init__(self, index: RepositoryIndex) -> None:
        self._index = index

    def execute(self, args: GetCallGraphIn) -> GetCallGraphOut:
        return GetCallGraphOut(
            symbol_name=args.symbol_name,
            callers=self._index.graph.callers_of(args.symbol_name),
            callees=self._index.graph.callees_of(args.symbol_name),
        )


class FindRelatedTestsIn(BaseModel):
    file_path: str = Field(min_length=1)


class FindRelatedTestsOut(BaseModel):
    tests: list[TestTarget]


class FindRelatedTestsTool:
    name = "find_related_tests"
    description = "Find test targets that import or relate to a given source file."
    input_schema = FindRelatedTestsIn
    output_schema = FindRelatedTestsOut

    def __init__(self, index: RepositoryIndex) -> None:
        self._index = index

    def execute(self, args: FindRelatedTestsIn) -> FindRelatedTestsOut:
        return FindRelatedTestsOut(tests=self._index.find_related_tests(args.file_path))


class RunTestIn(BaseModel):
    objective: str = Field(min_length=1)
    targets: list[str] | None = None
    hypothesis_id: str | None = None
    capture_locals: bool = False


class RunTestOut(BaseModel):
    experiment_id: str
    exit_code: int
    timed_out: bool
    environment: str
    conclusion: str
    failed_node_ids: list[str]
    output_excerpt: str
    trace_summary: TraceSummary | None = None


class RunTestTool:
    name = "run_test"
    description = "Run baseline or targeted pytest inside the isolated sandbox with tracing."
    input_schema = RunTestIn
    output_schema = RunTestOut

    def __init__(self, repo_path: Path, runner: ExperimentRunner) -> None:
        self._repo_path = repo_path
        self._runner = runner

    def execute(self, args: RunTestIn) -> RunTestOut:
        policy = TraceCapturePolicy(capture_locals=args.capture_locals)
        record, _ = self._runner.run_traced_experiment(
            self._repo_path,
            objective=args.objective,
            targets=args.targets,
            hypothesis_id=args.hypothesis_id,
            policy=policy,
        )
        summary = parse_pytest_summary(record.execution.stdout, record.execution.stderr)
        combined = "\n".join(
            part for part in (record.execution.stdout, record.execution.stderr) if part
        )
        excerpt = redact_secrets(combined[-1500:])
        return RunTestOut(
            experiment_id=record.experiment_id,
            exit_code=record.execution.exit_code,
            timed_out=record.execution.timed_out,
            environment=str(record.execution.environment),
            conclusion=record.conclusion,
            failed_node_ids=summary.failed_node_ids,
            output_excerpt=excerpt,
            trace_summary=record.trace_summary,
        )


class InspectTraceIn(BaseModel):
    experiment_id: str = Field(min_length=1)
    file_path: str | None = None
    limit: int = Field(default=25, ge=1, le=100)


class InspectTraceOut(BaseModel):
    experiment_id: str
    found: bool
    exceptions: list[str] = Field(default_factory=list)
    timeline: list[str] = Field(default_factory=list)
    truncated: bool = False


class InspectTraceTool:
    name = "inspect_trace"
    description = "Inspect bounded runtime trace events and exceptions from an experiment."
    input_schema = InspectTraceIn
    output_schema = InspectTraceOut

    def __init__(self, runner: ExperimentRunner) -> None:
        self._runner = runner

    def execute(self, args: InspectTraceIn) -> InspectTraceOut:
        trace = self._runner.get_trace(args.experiment_id)
        if trace is None:
            return InspectTraceOut(experiment_id=args.experiment_id, found=False)
        timeline = trace.to_compact_timeline(limit=args.limit)
        if args.file_path:
            normalized = args.file_path.replace("\\", "/")
            file_events = trace.events_for_file(normalized)
            timeline = [
                f"{ev.kind} {ev.function_name} [{ev.file_path}:{ev.line}]"
                for ev in file_events[: args.limit]
            ]
        return InspectTraceOut(
            experiment_id=args.experiment_id,
            found=True,
            exceptions=trace.summary.exceptions,
            timeline=timeline,
            truncated=trace.truncated,
        )


class CompareExperimentsIn(BaseModel):
    baseline_id: str = Field(min_length=1)
    candidate_id: str = Field(min_length=1)


class CompareExperimentsOut(BaseModel):
    comparison: ExperimentComparison


class CompareExperimentsTool:
    name = "compare_experiments"
    description = "Compare two recorded experiments for fixes and regressions."
    input_schema = CompareExperimentsIn
    output_schema = CompareExperimentsOut

    def __init__(self, runner: ExperimentRunner) -> None:
        self._runner = runner

    def execute(self, args: CompareExperimentsIn) -> CompareExperimentsOut:
        return CompareExperimentsOut(
            comparison=self._runner.compare_experiments(args.baseline_id, args.candidate_id)
        )


def build_investigation_registry(
    repo_path: Path,
    index: RepositoryIndex,
    runner: ExperimentRunner,
) -> ToolRegistry:
    """Create a ToolRegistry populated with all allowlisted Phase 4 investigation tools."""
    registry = ToolRegistry()
    for tool in (
        InspectRepositoryTool(index),
        InspectFileTool(repo_path),
        FindSymbolTool(index),
        FindReferencesTool(index),
        GetCallGraphTool(index),
        FindRelatedTestsTool(index),
        RunTestTool(repo_path, runner),
        InspectTraceTool(runner),
        CompareExperimentsTool(runner),
    ):
        registry.register(tool)
    return registry
