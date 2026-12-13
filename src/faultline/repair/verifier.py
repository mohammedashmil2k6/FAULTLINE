"""Independent patch verification engine isolated from LLM confidence."""

import ast
from pathlib import Path

from faultline.execution.runner import parse_pytest_summary
from faultline.execution.workspace import disposable_workspace
from faultline.interfaces.sandbox import ExecutionSandbox
from faultline.models.experiment import ExecutionResult
from faultline.models.repair import PatchCandidate, RepairVerdict, VerificationResult
from faultline.repair.diff import DiffValidationError, apply_unified_diff

_VERDICT_PRIORITY: dict[RepairVerdict, int] = {
    RepairVerdict.VERIFIED_REPAIR: 4,
    RepairVerdict.PARTIALLY_VERIFIED_REPAIR: 3,
    RepairVerdict.UNVERIFIED_CANDIDATE: 2,
    RepairVerdict.INVESTIGATION_INCONCLUSIVE: 1,
    RepairVerdict.REJECTED_REPAIR: 0,
}


def _check_modified_python_files(
    copy_path: Path, modified_files: list[str]
) -> tuple[bool, bool, list[str]]:
    """Run deterministic syntax and AST compilation checks on patched Python files."""
    syntax_ok = True
    static_ok = True
    errors: list[str] = []

    for rel in modified_files:
        if not rel.endswith(".py"):
            continue
        target = copy_path / rel
        source = target.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(source, filename=rel)
            compile(tree, rel, "exec")
        except SyntaxError as exc:
            syntax_ok = False
            static_ok = False
            errors.append(f"SyntaxError in {rel}:{exc.lineno}: {exc.msg}")
            continue

        # Lightweight static sanity: duplicate function parameter names are invalid,
        # and empty/broken AST check passed; check for bare `raise` outside except if needed.
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                all_args = (
                    node.args.posonlyargs + node.args.args + node.args.kwonlyargs
                )
                arg_names = [a.arg for a in all_args]
                if len(arg_names) != len(set(arg_names)):
                    static_ok = False
                    errors.append(f"Duplicate argument in {rel}:{node.lineno} ({node.name})")

    return syntax_ok, static_ok, errors


class IndependentVerifier:
    """Evaluates candidate patches in disposable copies against baseline test results."""

    def __init__(self, sandbox: ExecutionSandbox, *, timeout_seconds: int = 60) -> None:
        self.sandbox = sandbox
        self.timeout_seconds = timeout_seconds

    def verify_patch(
        self,
        repo_path: Path,
        candidate: PatchCandidate,
        *,
        reproduction_targets: list[str] | None = None,
        baseline_execution: ExecutionResult | None = None,
    ) -> VerificationResult:
        """Apply candidate in an isolated copy and verify reproduction + regression suites."""
        baseline = baseline_execution or self.sandbox.run_pytest(
            repo_path,
            targets=None,
            timeout_seconds=self.timeout_seconds,
        )
        baseline_summary = parse_pytest_summary(baseline.stdout, baseline.stderr)
        effective_repro = (
            reproduction_targets
            if reproduction_targets is not None
            else list(baseline_summary.failed_node_ids)
        )

        failure_reasons: list[str] = []
        with disposable_workspace(repo_path) as copy_path:
            try:
                modified_files = apply_unified_diff(copy_path, candidate.unified_diff)
            except (DiffValidationError, OSError) as exc:
                result = VerificationResult(
                    patch_id=candidate.patch_id,
                    applied_cleanly=False,
                    verdict=RepairVerdict.REJECTED_REPAIR,
                    failure_reasons=[f"Patch failed to apply cleanly: {exc}"],
                )
                candidate.verification = result
                return result

            syntax_ok, static_ok, check_errors = _check_modified_python_files(
                copy_path, modified_files
            )
            failure_reasons.extend(check_errors)
            if not syntax_ok:
                result = VerificationResult(
                    patch_id=candidate.patch_id,
                    applied_cleanly=True,
                    syntax_ok=False,
                    static_checks_ok=static_ok,
                    verdict=RepairVerdict.REJECTED_REPAIR,
                    failure_reasons=failure_reasons,
                )
                candidate.verification = result
                return result

            reproduction_passed: bool | None = None
            if effective_repro:
                repro_exec = self.sandbox.run_pytest(
                    copy_path,
                    targets=effective_repro,
                    timeout_seconds=self.timeout_seconds,
                )
                reproduction_passed = (not repro_exec.timed_out) and repro_exec.exit_code == 0
                if not reproduction_passed:
                    failure_reasons.append(
                        "Targeted reproduction test timed out."
                        if repro_exec.timed_out
                        else f"Targeted reproduction test failed (exit {repro_exec.exit_code})."
                    )

            full_exec = self.sandbox.run_pytest(
                copy_path,
                targets=None,
                timeout_seconds=self.timeout_seconds,
            )
            if full_exec.timed_out:
                failure_reasons.append("Full regression suite timed out.")
                result = VerificationResult(
                    patch_id=candidate.patch_id,
                    applied_cleanly=True,
                    reproduction_passed=reproduction_passed,
                    existing_tests_passed=False,
                    syntax_ok=syntax_ok,
                    static_checks_ok=static_ok,
                    verdict=RepairVerdict.REJECTED_REPAIR,
                    failure_reasons=failure_reasons,
                )
                candidate.verification = result
                return result

            full_summary = parse_pytest_summary(full_exec.stdout, full_exec.stderr)
            regressed = sorted(
                set(full_summary.failed_node_ids) - set(baseline_summary.failed_node_ids)
            )
            regression_count = len(regressed)
            if baseline.exit_code == 0 and full_exec.exit_code != 0 and regression_count == 0:
                regression_count = max(1, full_summary.failed + full_summary.errors)

            if regression_count > 0:
                failure_reasons.append(
                    f"Introduced {regression_count} regression(s): {', '.join(regressed[:5])}"
                )

            existing_tests_passed = full_exec.exit_code == 0 and regression_count == 0
            if not existing_tests_passed and full_exec.exit_code != 0 and regression_count == 0:
                failure_reasons.append(
                    f"Pre-existing suite failures remain (exit {full_exec.exit_code})."
                )

            verdict = self._compute_verdict(
                syntax_ok=syntax_ok,
                static_ok=static_ok,
                reproduction_passed=reproduction_passed,
                existing_tests_passed=existing_tests_passed,
                regression_count=regression_count,
                baseline_exit_code=baseline.exit_code,
                full_exit_code=full_exec.exit_code,
            )
            if verdict == RepairVerdict.UNVERIFIED_CANDIDATE:
                failure_reasons.append(
                    "No failing baseline/reproduction test existed to prove the repair fixed a bug."
                )

            result = VerificationResult(
                patch_id=candidate.patch_id,
                applied_cleanly=True,
                reproduction_passed=reproduction_passed,
                existing_tests_passed=existing_tests_passed,
                regression_count=regression_count,
                syntax_ok=syntax_ok,
                static_checks_ok=static_ok,
                verdict=verdict,
                failure_reasons=failure_reasons,
            )
            candidate.verification = result
            return result

    @staticmethod
    def _compute_verdict(
        *,
        syntax_ok: bool,
        static_ok: bool,
        reproduction_passed: bool | None,
        existing_tests_passed: bool,
        regression_count: int,
        baseline_exit_code: int,
        full_exit_code: int,
    ) -> RepairVerdict:
        if not syntax_ok or regression_count > 0 or reproduction_passed is False:
            return RepairVerdict.REJECTED_REPAIR
        if reproduction_passed is True and existing_tests_passed and static_ok:
            return RepairVerdict.VERIFIED_REPAIR
        if reproduction_passed is True and not existing_tests_passed:
            return RepairVerdict.PARTIALLY_VERIFIED_REPAIR
        if baseline_exit_code != 0 and full_exit_code == 0 and static_ok:
            return RepairVerdict.VERIFIED_REPAIR
        if full_exit_code != 0:
            return RepairVerdict.REJECTED_REPAIR
        return RepairVerdict.UNVERIFIED_CANDIDATE

    def verify_candidates(
        self,
        repo_path: Path,
        candidates: list[PatchCandidate],
        *,
        reproduction_targets: list[str] | None = None,
    ) -> tuple[list[PatchCandidate], PatchCandidate | None]:
        """Verify multiple candidates against a shared unmodified baseline and pick best."""
        if not candidates:
            return [], None

        baseline = self.sandbox.run_pytest(
            repo_path,
            targets=None,
            timeout_seconds=self.timeout_seconds,
        )
        for cand in candidates:
            self.verify_patch(
                repo_path,
                cand,
                reproduction_targets=reproduction_targets,
                baseline_execution=baseline,
            )

        ranked = sorted(
            candidates,
            key=lambda c: (
                _VERDICT_PRIORITY[
                    c.verification.verdict if c.verification else RepairVerdict.UNVERIFIED_CANDIDATE
                ],
                -(c.verification.regression_count if c.verification else 999),
                -len(c.unified_diff),
            ),
            reverse=True,
        )
        best = ranked[0]
        if best.verification and best.verification.verdict in {
            RepairVerdict.VERIFIED_REPAIR,
            RepairVerdict.PARTIALLY_VERIFIED_REPAIR,
        }:
            return ranked, best
        return ranked, None
