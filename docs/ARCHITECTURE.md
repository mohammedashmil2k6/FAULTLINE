# FAULTLINE Architecture

## 1. Core Engineering Principle

FAULTLINE is an evidence-driven autonomous debugging and repair system.
**No repair is considered verified merely because a language model generated it.**
Every candidate patch must pass independent execution, syntax/AST verification, and baseline regression comparison inside an isolated working copy.

## 2. System Component Diagram

```mermaid
flowchart TD
    UI["CLI / FastAPI + React UI (Phase 7)"] --> Engine["InvestigationEngine (Phase 4)"]
    Engine --> Hyps["HypothesisManager (Epistemic Provenance)"]
    Engine --> Tools["Allowlisted ToolRegistry + WorkspacePathGuard"]
    Tools --> Intel["repo_intel: AST, NetworkX Graphs, Test Index (Phase 1)"]
    Tools --> Exec["execution: Disposable Copies + Docker/Opt-In Sandbox (Phase 2)"]
    Exec --> Trace["tracing: Bounded sys.settrace + Secret Filter (Phase 3)"]
    Engine --> Repair["repair: Unified Diff + IndependentVerifier (Phase 5)"]
    Repair --> Exec
    Engine --> Memory["memory: SQLiteInvestigationStore (Phase 6)"]
    Benchmark["benchmark: 54-Case Dataset + A/B/C Runner (Phase 8)"] --> Engine
```

## 3. Bounded Investigation State Machine

```mermaid
stateDiagram-v2
    [*] --> observe
    observe --> hypothesize: Static analysis + baseline test
    hypothesize --> select_experiment
    select_experiment --> execute_experiment
    execute_experiment --> collect_evidence
    collect_evidence --> update_hypotheses
    update_hypotheses --> select_experiment: Budget remaining & unresolved
    update_hypotheses --> identify_root_cause: Conclude or budget exhausted
    identify_root_cause --> generate_patch: attempt_repair=true
    generate_patch --> verify_patch: Candidates synthesized
    verify_patch --> report
    identify_root_cause --> report: attempt_repair=false
    report --> [*]
```

## 4. Key Architectural Decisions

1. **Explicit bounded state machine over heavy agent frameworks**: Quantized 3B–4B CPU models degrade rapidly under deep framework abstractions and large tool prompts. An explicit state machine enforces `max_iterations`, `max_model_calls`, and `max_investigation_seconds` deterministically.
2. **Deterministic tools first, LLM second**: AST parsing, dependency graphs, test discovery, diff application, and verification verdicts never depend on an LLM.
3. **Search/replace synthesis -> deterministic unified diff**: Small models frequently miscount unified diff `@@` hunk line counts; generating structured search/replace blocks and building diffs via `difflib.unified_diff` prevents malformed hunks.
4. **Epistemic provenance separation**: Claims are explicitly tagged `observed_fact`, `inference`, `model_hypothesis`, or `confirmed_finding`. Guesses cannot self-confirm without empirical execution facts.
5. **Modular monolith**: Single Python package backed by SQLite (`faultline.db`) with strict `Protocol` interfaces under `faultline.interfaces`.
