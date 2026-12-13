# FAULTLINE Technical Report & Demo Guide

## 1. Executive Summary

FAULTLINE is a local-first autonomous software debugging, investigation, and repair system built for Python repositories on 16 GB RAM CPU-only machines. Rather than treating debugging as single-turn chat completion, it combines deterministic static analysis (`ast`, `networkx`), isolated execution (`Docker` with explicit opt-in fallback), bounded `sys.settrace` observability, competing hypothesis tracking with epistemic provenance, and independent patch verification.

## 2. Key Technical Trade-offs

1. **CPU-Only Small Models (3B–4B) vs. Deterministic Tooling**:
   - Small quantized models lose accuracy on large contexts and multi-step tool chains.
   - FAULTLINE delegates scanning, AST indexing, graph traversal, test discovery, diff formatting, and regression checking entirely to deterministic Python code, reserving the LLM for hypothesis synthesis, next-step selection, and bounded repair edits.
2. **Modular Monolith vs. Microservices**:
   - SQLite + `ThreadPoolExecutor` + FastAPI + static React bundle run in a single local process with minimal memory footprint (~2.5 GB total when paired with a quantized 3B Ollama model).
3. **Independent Verification**:
   - Candidate patches are evaluated in fresh disposable copies against the unmodified baseline across syntax/AST checks, targeted reproduction tests, and the full regression suite. Any regression or unapplied diff results in `rejected_repair`.

## 3. Observed Benchmark Behavior (`deterministic` Baseline)

On a verified 3-case sample run (`faultline benchmark --limit 3 --allow-host-fallback` using `provider=deterministic`) from the 54-case multi-category dataset:
- **Config A (`A_limited_prompt`)**: `0.0%` reproduction, `0.0%` root-cause localization (no repo index or test execution).
- **Config B (`B_indexed_context`)**: `0.0%` reproduction, `100.0%` root-cause file/symbol localization via Phase 1 AST indexing.
- **Config C (`C_full_faultline`)**: `100.0%` bug reproduction, `100.0%` root-cause localization, `1.00` hypothesis quality via traced execution, `0.0%` patch verification in `deterministic` mode (because patch synthesis requires a live LLM provider such as Ollama or `llama.cpp`).

To run the full 54-case evaluation locally with Ollama (`qwen2.5-coder:3b-instruct-q4_K_M`):

```powershell
faultline benchmark --limit 54 --provider ollama --out-md benchmark_report.md
```

## 4. Demo Walkthrough Plan

1. **Repository Reconnaissance**: `faultline analyze examples/demo_shop --query "discount applied twice"`
2. **Controlled Investigation & Tracing**: `faultline investigate examples/demo_shop --bug "apply_discount applies discount twice" --allow-host-fallback`
3. **Independent Patch Verification**: `faultline verify-patch examples/demo_shop --patch-file examples/demo_shop/fix.diff --allow-host-fallback`
4. **Web Engineering Interface**: `faultline serve` -> open `http://127.0.0.1:8000`, inspect Dashboard, Repository Explorer, Investigation Timeline, Runtime Trace, and Patch Review.

## 5. Resume Highlights (Strictly Grounded in Implemented Capabilities)

- Architected **FAULTLINE**, a local-first autonomous Python debugging and repair system combining AST/NetworkX repository intelligence, bounded `sys.settrace` runtime tracing, and an explicit hypothesis-driven investigation state machine.
- Built an isolated verification pipeline using disposable working copies and hardened Docker containers (`--network=none`, `--cap-drop=ALL`, resource limits) with baseline-vs-patched regression detection and path-traversal confinement (`WorkspacePathGuard`).
- Implemented a FastAPI + React/TypeScript engineering interface backed by SQLite persistence (`SQLiteInvestigationStore`) and a 54-case multi-category benchmark suite comparing limited prompting, indexed context, and full evidence-driven investigation.
