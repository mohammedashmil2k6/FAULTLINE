# FAULTLINE Architecture (Phase 0)

## 1. Core Principle

FAULTLINE is an evidence-driven autonomous debugging and repair system.
**No repair is considered verified merely because a language model generated it.**
Every candidate patch must pass independent execution and regression checks inside an isolated working copy.

## 2. Module Boundaries

```text
CLI / FastAPI (Phase 7)
        │
        ▼
Investigation & Reasoning Engine (Phase 4)
  ├── Bounded State Machine (OBSERVE -> HYPOTHESIZE -> EXPERIMENT -> VERIFY -> REPORT)
  ├── Hypothesis Management Engine (competing hypotheses + epistemic provenance)
  └── Typed Tool Registry (allowlisted, path-validated, schema-enforced)
        │
        ├──► Repository Intelligence Engine (Phase 1: AST, symbol index, import/call graphs)
        ├──► Experiment Execution Engine (Phase 2: pytest runner inside Sandbox)
        ├──► Runtime Observability Engine (Phase 3: bounded tracing + secret redaction)
        ├──► Repair & Verification Engine (Phase 5: git diff, worktree/copy, baseline compare)
        └──► Investigation Memory (Phase 6: SQLite retrieval of past cases)
```

## 3. Design Decisions

1. **Explicit bounded state machine over heavy agent frameworks**: Small quantized CPU models (3B-4B) degrade rapidly with deep framework abstractions and large tool prompts. An explicit Python state machine keeps prompts compact, budgets deterministic (`max_iterations`, `max_model_calls`, `max_duration_seconds`), and transitions auditable.
2. **Deterministic tools first, LLM second**: AST parsing, graph construction, test discovery, diff application, and verification verdicts are 100% deterministic. The LLM only performs semantic ranking, hypothesis generation, experiment selection, and patch synthesis.
3. **Epistemic separation**: Every claim in `InvestigationState` is tagged as `observed_fact`, `inference`, `model_hypothesis`, or `confirmed_finding`.
4. **Modular monolith**: Single Python package with strict `Protocol` interfaces under `faultline.interfaces`, backed by SQLite in later phases.
