"""Command-line entrypoint for FAULTLINE."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from faultline import __version__
from faultline.agent import InvestigationEngine, create_llm_provider
from faultline.benchmark import (
    BenchmarkConfigMode,
    BenchmarkRunner,
    DefectCategory,
    build_benchmark_dataset,
    format_markdown_report,
)
from faultline.config import ExecutionBudgetConfig, FaultlineSettings
from faultline.execution import (
    ExperimentRunner,
    InvalidTargetError,
    SandboxUnavailableError,
    select_sandbox,
)
from faultline.logging import configure_logging
from faultline.memory import CorruptedMemoryStoreError, SQLiteInvestigationStore
from faultline.models import RepairVerdict
from faultline.repair import DiffValidationError, IndependentVerifier, RepairGenerator
from faultline.repo_intel import analyze_repository
from faultline.tracing import TraceCapturePolicy


def _add_execution_options(subparser: argparse.ArgumentParser) -> None:
    """Register shared repo/target/sandbox flags for test and trace subcommands."""
    subparser.add_argument("repo_path", type=Path, help="Path to target Python repository.")
    subparser.add_argument(
        "--target",
        action="append",
        dest="targets",
        default=None,
        help="Optional pytest file or node ID to run (can be passed multiple times).",
    )
    subparser.add_argument(
        "--allow-host-fallback",
        action="store_true",
        help="Allow untrusted host subprocess execution if Docker is unavailable.",
    )
    subparser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit structured JSON output.",
    )


def build_parser() -> argparse.ArgumentParser:
    """Create the root CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="faultline",
        description="FAULTLINE autonomous software debugging and repair engineer.",
    )
    parser.add_argument("--version", action="version", version=f"faultline {__version__}")

    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser("info", help="Print active configuration and budget limits.")

    analyze_parser = subparsers.add_parser(
        "analyze",
        help="Analyze a local Python repository and produce a structured report.",
    )
    analyze_parser.add_argument("repo_path", type=Path, help="Path to target Python repository.")
    analyze_parser.add_argument(
        "--query",
        type=str,
        default=None,
        help="Optional bug description used to rank relevant source files.",
    )
    analyze_parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit the full structured RepoAnalysisReport as JSON.",
    )

    test_parser = subparsers.add_parser(
        "test",
        help="Run baseline or targeted pytest experiments in an isolated copy.",
    )
    _add_execution_options(test_parser)

    trace_parser = subparsers.add_parser(
        "trace",
        help="Run a traced pytest experiment and capture a bounded runtime trace.",
    )
    _add_execution_options(trace_parser)
    trace_parser.add_argument(
        "--capture-locals",
        action="store_true",
        help="Capture non-sensitive local variables with automatic secret redaction.",
    )

    inv_parser = subparsers.add_parser(
        "investigate",
        help="Run a bounded AI/deterministic debugging investigation on a repository.",
    )
    inv_parser.add_argument("repo_path", type=Path, help="Path to target Python repository.")
    inv_parser.add_argument("--bug", required=True, type=str, help="Natural-language bug report.")
    inv_parser.add_argument("--error", default=None, type=str, help="Optional error/traceback.")
    inv_parser.add_argument(
        "--provider",
        choices=["deterministic", "ollama", "llamacpp"],
        default=None,
        help="Override configured LLM provider.",
    )
    inv_parser.add_argument("--model", default=None, type=str, help="Override local model name.")
    inv_parser.add_argument(
        "--repair",
        action="store_true",
        help="Attempt candidate patch synthesis and independent verification.",
    )
    inv_parser.add_argument(
        "--no-memory",
        action="store_true",
        help="Disable SQLite retrieval and persistence for this investigation.",
    )
    inv_parser.add_argument(
        "--db-path",
        type=Path,
        default=None,
        help="Optional custom SQLite database path for investigation memory.",
    )
    inv_parser.add_argument(
        "--allow-host-fallback",
        action="store_true",
        help="Allow untrusted host subprocess execution if Docker is unavailable.",
    )
    inv_parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit full InvestigationState and EngineeringReport as JSON.",
    )

    verify_parser = subparsers.add_parser(
        "verify-patch",
        help="Independently verify a unified diff patch in an isolated working copy.",
    )
    _add_execution_options(verify_parser)
    verify_parser.add_argument(
        "--patch-file",
        required=True,
        type=Path,
        help="Path to a Git-compatible unified diff file.",
    )

    history_parser = subparsers.add_parser(
        "history",
        help="List or search prior investigations stored in SQLite memory.",
    )
    history_parser.add_argument("--limit", type=int, default=20, help="Max results to return.")
    history_parser.add_argument("--search", type=str, default=None, help="Search similar bugs.")
    history_parser.add_argument("--db-path", type=Path, default=None, help="SQLite database path.")
    history_parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON.")

    show_parser = subparsers.add_parser(
        "show",
        help="Show a saved investigation state and report by ID.",
    )
    show_parser.add_argument("investigation_id", type=str, help="Investigation ID to inspect.")
    show_parser.add_argument("--db-path", type=Path, default=None, help="SQLite database path.")
    show_parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON.")

    serve_parser = subparsers.add_parser(
        "serve",
        help="Start the local FAULTLINE FastAPI backend and web UI server.",
    )
    serve_parser.add_argument("--host", type=str, default="127.0.0.1", help="Bind host.")
    serve_parser.add_argument("--port", type=int, default=8000, help="Bind port.")
    serve_parser.add_argument("--db-path", type=Path, default=None, help="SQLite database path.")

    bench_parser = subparsers.add_parser(
        "benchmark",
        help="Run the seeded defect evaluation benchmark across Configs A, B, and C.",
    )
    bench_parser.add_argument("--limit", type=int, default=9, help="Number of cases to run.")
    bench_parser.add_argument(
        "--category",
        action="append",
        dest="categories",
        choices=[c.value for c in DefectCategory],
        default=None,
        help="Filter benchmark cases by defect category.",
    )
    bench_parser.add_argument(
        "--provider",
        choices=["deterministic", "ollama", "llamacpp"],
        default=None,
        help="Override LLM provider.",
    )
    bench_parser.add_argument("--model", default=None, type=str, help="Override local model.")
    bench_parser.add_argument(
        "--allow-host-fallback",
        action="store_true",
        help="Allow untrusted host subprocess execution if Docker is unavailable.",
    )
    bench_parser.add_argument("--out-md", type=Path, default=None, help="Save Markdown report.")
    bench_parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON.")
    return parser


def _run_analyze(repo_path: Path, query: str | None, as_json: bool) -> int:
    """Execute Phase 1 repository analysis and print formatted output."""
    try:
        report, _ = analyze_repository(repo_path, query=query)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if as_json:
        print(report.model_dump_json(indent=2))
        return 0

    print(report.repo_map.summary)
    if report.relevant_candidates:
        print("\nRelevant candidates:")
        for cand in report.relevant_candidates:
            terms = ", ".join(cand.matched_terms)
            print(f"  - {cand.file_path} (score={cand.score}, matched=[{terms}])")
    if report.parse_errors:
        print("\nParse errors:")
        for path, err in report.parse_errors.items():
            print(f"  - {path}: {err}")
    return 0


def _build_runner(
    allow_host_fallback: bool,
    settings: FaultlineSettings,
) -> ExperimentRunner:
    budget = settings.budget.model_copy(
        update={
            "allow_untrusted_host_fallback": (
                allow_host_fallback or settings.budget.allow_untrusted_host_fallback
            )
        }
    )
    sandbox = select_sandbox(budget)
    return ExperimentRunner(sandbox, timeout_seconds=budget.command_timeout_seconds)


def _run_test(
    repo_path: Path,
    targets: list[str] | None,
    allow_host_fallback: bool,
    as_json: bool,
    settings: FaultlineSettings,
) -> int:
    """Execute a Phase 2 controlled pytest experiment."""
    try:
        runner = _build_runner(allow_host_fallback, settings)
        record = (
            runner.run_pytest_experiment(
                repo_path,
                objective="Targeted pytest experiment",
                targets=targets,
            )
            if targets
            else runner.run_baseline(repo_path)
        )
    except (
        FileNotFoundError,
        InvalidTargetError,
        SandboxUnavailableError,
        CorruptedMemoryStoreError,
    ) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if as_json:
        print(record.model_dump_json(indent=2))
    else:
        print(f"[{record.execution.environment}] {record.conclusion}")
    return 0 if record.execution.exit_code == 0 else 1


def _run_trace(
    repo_path: Path,
    targets: list[str] | None,
    allow_host_fallback: bool,
    capture_locals: bool,
    as_json: bool,
    settings: FaultlineSettings,
) -> int:
    """Execute a Phase 3 traced pytest experiment."""
    try:
        runner = _build_runner(allow_host_fallback, settings)
        policy = TraceCapturePolicy(capture_locals=capture_locals)
        record, trace = runner.run_traced_experiment(
            repo_path,
            objective="Traced pytest experiment",
            targets=targets,
            policy=policy,
        )
    except (
        FileNotFoundError,
        InvalidTargetError,
        SandboxUnavailableError,
        CorruptedMemoryStoreError,
    ) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if as_json:
        payload = {
            "experiment": record.model_dump(mode="json"),
            "trace": trace.model_dump(mode="json") if trace is not None else None,
        }
        print(json.dumps(payload, indent=2))
    else:
        print(f"[{record.execution.environment}] {record.conclusion}")
        if trace is not None:
            print(
                f"Trace: {trace.summary.captured_calls} calls, "
                f"{len(trace.summary.exceptions)} exceptions, "
                f"{trace.summary.redacted_keys_count} redactions"
            )
            for line in trace.to_compact_timeline(limit=15):
                print(f"  {line}")
    return 0 if record.execution.exit_code == 0 else 1


def _resolve_budget(
    allow_host_fallback: bool,
    settings: FaultlineSettings,
) -> ExecutionBudgetConfig:
    return settings.budget.model_copy(
        update={
            "allow_untrusted_host_fallback": (
                allow_host_fallback or settings.budget.allow_untrusted_host_fallback
            )
        }
    )


def _run_investigate(
    args: argparse.Namespace,
    settings: FaultlineSettings,
) -> int:
    """Execute a Phase 4 bounded bug investigation."""
    budget = _resolve_budget(args.allow_host_fallback, settings)
    llm_cfg = settings.llm.model_copy(
        update={
            k: v
            for k, v in (("provider", args.provider), ("model_name", args.model))
            if v is not None
        }
    )
    effective_settings = settings.model_copy(update={"budget": budget, "llm": llm_cfg})
    try:
        sandbox = select_sandbox(budget)
        llm = create_llm_provider(llm_cfg)
        store = (
            None
            if args.no_memory
            else SQLiteInvestigationStore(args.db_path or (settings.data_dir / "faultline.db"))
        )
        engine = InvestigationEngine(
            settings=effective_settings,
            sandbox=sandbox,
            llm=llm,
            memory=store,
        )
        state, report = engine.investigate(
            args.repo_path,
            args.bug,
            initial_error=args.error,
            attempt_repair=args.repair,
        )
    except (
        FileNotFoundError,
        InvalidTargetError,
        SandboxUnavailableError,
        CorruptedMemoryStoreError,
    ) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.as_json:
        print(
            json.dumps(
                {
                    "state": state.model_dump(mode="json"),
                    "report": report.model_dump(mode="json"),
                },
                indent=2,
            )
        )
    else:
        print(f"Investigation {report.investigation_id} [{state.stopping_reason}]")
        print(f"Root cause (conf={report.confidence}): {report.root_cause}")
        print(
            f"Experiments run: {report.experiments_run}, "
            f"Hypotheses: {len(state.hypotheses)}, "
            f"Verdict: {report.verification_verdict}"
        )
        if report.proposed_repair_diff:
            print("Proposed repair diff:\n" + report.proposed_repair_diff)
        if report.remaining_uncertainty:
            print("Remaining uncertainty:")
            for item in report.remaining_uncertainty:
                print(f"  - {item}")
    return 0


def _run_verify_patch(args: argparse.Namespace, settings: FaultlineSettings) -> int:
    """Execute Phase 5 independent patch verification against a repository."""
    budget = _resolve_budget(args.allow_host_fallback, settings)
    try:
        patch_path: Path = args.patch_file
        if not patch_path.is_file():
            raise FileNotFoundError(f"Patch file not found: {patch_path}")
        diff_text = patch_path.read_text(encoding="utf-8", errors="replace")
        sandbox = select_sandbox(budget)
        generator = RepairGenerator()
        candidate = generator.propose_from_diff(
            args.repo_path,
            unified_diff=diff_text,
            description=f"Patch from {patch_path.name}",
        )
        verifier = IndependentVerifier(
            sandbox,
            timeout_seconds=budget.command_timeout_seconds,
        )
        result = verifier.verify_patch(
            args.repo_path,
            candidate,
            reproduction_targets=args.targets,
        )
    except (
        FileNotFoundError,
        DiffValidationError,
        InvalidTargetError,
        SandboxUnavailableError,
    ) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.as_json:
        print(result.model_dump_json(indent=2))
    else:
        print(f"Patch {result.patch_id}: {result.verdict}")
        for reason in result.failure_reasons:
            print(f"  - {reason}")
    return (
        0
        if result.verdict
        in {RepairVerdict.VERIFIED_REPAIR, RepairVerdict.PARTIALLY_VERIFIED_REPAIR}
        else 1
    )


def _run_history(args: argparse.Namespace, settings: FaultlineSettings) -> int:
    """List or search persisted investigations in SQLite."""
    try:
        store = SQLiteInvestigationStore(args.db_path or (settings.data_dir / "faultline.db"))
        if args.search:
            reports = store.search_similar(args.search, limit=args.limit)
            if args.as_json:
                print(json.dumps([r.model_dump(mode="json") for r in reports], indent=2))
            else:
                for r in reports:
                    print(f"{r.investigation_id} [{r.verification_verdict}] {r.bug_summary}")
            return 0

        rows = store.list_investigations(limit=args.limit)
    except CorruptedMemoryStoreError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    if args.as_json:
        print(json.dumps([row.model_dump(mode="json") for row in rows], indent=2))
    elif not rows:
        print("No investigations recorded yet.")
    else:
        for row in rows:
            print(
                f"{row.investigation_id} [{row.verification_verdict}] "
                f"({row.experiments_count} exp) {row.bug_description}"
            )
    return 0


def _run_show(args: argparse.Namespace, settings: FaultlineSettings) -> int:
    """Display a persisted investigation state and report."""
    try:
        store = SQLiteInvestigationStore(args.db_path or (settings.data_dir / "faultline.db"))
        state = store.load_state(args.investigation_id)
        report = store.load_report(args.investigation_id)
    except CorruptedMemoryStoreError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    if state is None:
        print(f"Error: Investigation '{args.investigation_id}' not found.", file=sys.stderr)
        return 2
    if args.as_json:
        print(
            json.dumps(
                {
                    "state": state.model_dump(mode="json"),
                    "report": report.model_dump(mode="json") if report else None,
                },
                indent=2,
            )
        )
    else:
        print(f"Investigation {state.investigation_id} ({state.phase})")
        print(f"Repo: {state.repository_path}")
        print(f"Bug: {state.bug_description}")
        if report is not None:
            print(f"Root cause: {report.root_cause}")
            print(f"Verdict: {report.verification_verdict}")
    return 0


def _run_serve(args: argparse.Namespace, settings: FaultlineSettings) -> int:
    """Start the FastAPI web server (and built frontend bundle if present)."""
    try:
        import uvicorn

        from faultline.api import create_app
    except ImportError as exc:
        print(
            f"Error: FastAPI/uvicorn dependencies missing ({exc}). Run: pip install -e '.[api]'",
            file=sys.stderr,
        )
        return 2

    frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    app = create_app(
        settings=settings,
        db_path=args.db_path or (settings.data_dir / "faultline.db"),
        frontend_dist_dir=frontend_dist if frontend_dist.is_dir() else None,
    )
    uvicorn.run(app, host=args.host, port=args.port, log_level=settings.log_level.lower())
    return 0


def _run_benchmark(args: argparse.Namespace, settings: FaultlineSettings) -> int:
    """Run Phase 8 reproducible evaluation benchmark across A, B, and C."""
    budget = _resolve_budget(args.allow_host_fallback, settings)
    llm_cfg = settings.llm.model_copy(
        update={
            k: v
            for k, v in (("provider", args.provider), ("model_name", args.model))
            if v is not None
        }
    )
    effective_settings = settings.model_copy(update={"budget": budget, "llm": llm_cfg})
    try:
        sandbox = select_sandbox(budget)
    except SandboxUnavailableError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    all_cases = build_benchmark_dataset()
    filtered = all_cases
    if args.categories:
        wanted = {DefectCategory(c) for c in args.categories}
        filtered = [c for c in all_cases if c.category in wanted]
    selected = filtered[: max(1, args.limit)]

    runner = BenchmarkRunner(
        settings=effective_settings,
        sandbox=sandbox,
        llm=create_llm_provider(llm_cfg),
    )
    report = runner.run_suite(
        selected,
        configs=[
            BenchmarkConfigMode.A_LIMITED_PROMPT,
            BenchmarkConfigMode.B_INDEXED_CONTEXT,
            BenchmarkConfigMode.C_FULL_FAULTLINE,
        ],
        total_dataset_size=len(all_cases),
    )
    md = format_markdown_report(report)
    if args.out_md:
        args.out_md.write_text(md, encoding="utf-8")

    if args.as_json:
        print(report.model_dump_json(indent=2))
    else:
        print(md)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the FAULTLINE CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = FaultlineSettings()
    configure_logging(settings.log_level)

    if args.command == "info":
        print(json.dumps(settings.model_dump(mode="json"), indent=2))
        return 0

    if args.command == "analyze":
        return _run_analyze(args.repo_path, args.query, args.as_json)

    if args.command == "test":
        return _run_test(
            args.repo_path,
            args.targets,
            args.allow_host_fallback,
            args.as_json,
            settings,
        )

    if args.command == "trace":
        return _run_trace(
            args.repo_path,
            args.targets,
            args.allow_host_fallback,
            args.capture_locals,
            args.as_json,
            settings,
        )

    if args.command == "investigate":
        return _run_investigate(args, settings)

    if args.command == "verify-patch":
        return _run_verify_patch(args, settings)

    if args.command == "history":
        return _run_history(args, settings)

    if args.command == "show":
        return _run_show(args, settings)

    if args.command == "serve":
        return _run_serve(args, settings)

    if args.command == "benchmark":
        return _run_benchmark(args, settings)

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
