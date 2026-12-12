"""Command-line entrypoint for FAULTLINE."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from faultline import __version__
from faultline.config import FaultlineSettings
from faultline.execution import (
    ExperimentRunner,
    InvalidTargetError,
    SandboxUnavailableError,
    select_sandbox,
)
from faultline.logging import configure_logging
from faultline.repo_intel import analyze_repository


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
    test_parser.add_argument("repo_path", type=Path, help="Path to target Python repository.")
    test_parser.add_argument(
        "--target",
        action="append",
        dest="targets",
        default=None,
        help="Optional pytest file or node ID to run (can be passed multiple times).",
    )
    test_parser.add_argument(
        "--allow-host-fallback",
        action="store_true",
        help="Allow untrusted host subprocess execution if Docker is unavailable.",
    )
    test_parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit the ExperimentRecord as JSON.",
    )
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


def _run_test(
    repo_path: Path,
    targets: list[str] | None,
    allow_host_fallback: bool,
    as_json: bool,
    settings: FaultlineSettings,
) -> int:
    """Execute a Phase 2 controlled pytest experiment."""
    budget = settings.budget.model_copy(
        update={
            "allow_untrusted_host_fallback": (
                allow_host_fallback or settings.budget.allow_untrusted_host_fallback
            )
        }
    )
    try:
        sandbox = select_sandbox(budget)
        runner = ExperimentRunner(sandbox, timeout_seconds=budget.command_timeout_seconds)
        record = (
            runner.run_pytest_experiment(
                repo_path,
                objective="Targeted pytest experiment",
                targets=targets,
            )
            if targets
            else runner.run_baseline(repo_path)
        )
    except (FileNotFoundError, InvalidTargetError, SandboxUnavailableError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if as_json:
        print(record.model_dump_json(indent=2))
    else:
        print(f"[{record.execution.environment}] {record.conclusion}")
    return 0 if record.execution.exit_code == 0 else 1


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

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
