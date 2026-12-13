# FAULTLINE

**Autonomous AI Software Debugging, Investigation & Repair Engineer**

FAULTLINE is a local-first, evidence-driven debugging system for Python repositories. Given a repository and a bug description, it performs deterministic static analysis, forms competing hypotheses, runs controlled experiments inside isolated environments, collects bounded runtime traces, proposes candidate repairs, and independently verifies patches against regression suites.

> **Core Engineering Principle:** No repair is considered successful merely because a language model generated it. Every candidate patch must pass independent execution and regression verification in an isolated working copy.

---

## Project Status

FAULTLINE is being built incrementally with each milestone verified by tests and static checks:

- [x] **Phase 0 — Architecture & Foundation:** Core Pydantic v2 domain models, epistemic provenance (`observed_fact` / `inference` / `model_hypothesis` / `confirmed_finding`), typed allowlisted `ToolRegistry`, `WorkspacePathGuard`, structured secret-redacting logging, and CLI skeleton.
- [x] **Phase 1 — Repository Intelligence Engine:** `.gitignore`-aware safe scanner, Python AST symbol/signature/call extractor, `NetworkX` import & call graphs, `pytest` target discovery, deterministic relevance ranking, and `faultline analyze`.
- [x] **Phase 2 — Controlled Experiment Execution & Sandbox:** Disposable workspace copies, Docker isolation (`--network=none`, resource limits), explicit opt-in host fallback, and `ExperimentRecord` runner.
- [x] **Phase 3 — Runtime Observability:** Bounded `sys.settrace` execution collector with secret filtering (`faultline trace`).
- [x] **Phase 4 — Investigation & Hypothesis Engine:** Bounded iterative agent state machine, allowlisted tools, competing hypotheses, local Ollama/`llama.cpp` inference, and deterministic fallback (`faultline investigate`).
- [x] **Phase 5 — Automated Repair & Independent Verification:** Git unified diff generation/validation, isolated working-copy patching, syntax/AST checks, and baseline vs. patched verification (`faultline verify-patch`, `--repair`).
- [x] **Phase 6 — Persistent Investigation Memory:** SQLite history and retrieval of past investigations (`faultline history`, `faultline show`).
- [x] **Phase 7 — Developer UI:** FastAPI backend (`faultline serve`) and React + TypeScript + Vite dark developer interface.
- [x] **Phase 8 — Evaluation Benchmark:** 54 seeded Python defects across 9 categories comparing Configs A, B, and C (`faultline benchmark`).
- [x] **Phase 9 — Final Productization:** Demo repository (`examples/demo_shop`), architecture/security/config docs, and technical report.

---

## Architecture Overview

FAULTLINE is designed as a **modular monolith** optimized for **16 GB RAM, CPU-only local environments** (targeting quantized 3B–4B models alongside deterministic static/execution tooling):

```text
src/faultline/
├── config.py          # Local LLM defaults & hard iteration/model-call/sandbox budgets
├── logging.py         # Structured JSON logging with credential redaction
├── cli.py             # CLI entrypoint (`info`, `analyze`, `test`, `trace`, `investigate`, `verify-patch`, `history`, `show`, `serve`, `benchmark`)
├── models/            # Pydantic schemas (investigation, hypothesis, repository, repair, tools)
├── interfaces/        # Subsystem protocols (LLMProvider, ExecutionSandbox, ToolRegistry, InvestigationStore)
├── repo_intel/        # Phase 1: safe scanner, AST parser, NetworkX graphs, symbol/relevance index
├── execution/         # Phase 2: disposable workspaces, Docker/opt-in host sandboxes, ExperimentRunner
├── tracing/           # Phase 3: bounded sys.settrace collector, secret filter, sandbox trace plugin
├── agent/             # Phase 4: Ollama/llama.cpp clients, allowlisted tools, HypothesisManager, state machine
├── repair/            # Phase 5: unified diff engine, RepairGenerator, IndependentVerifier, repair tools
├── memory/            # Phase 6: SQLiteInvestigationStore, case similarity retrieval, history summaries
├── api/               # Phase 7: FastAPI REST backend, InvestigationService, static UI serving
└── benchmark/         # Phase 8: 54-case defect dataset, A/B/C runner, metrics & Markdown report
```
And `frontend/` houses the React + TypeScript + Vite dark engineering UI.

For detailed documentation, see:
- [Architecture Overview](docs/ARCHITECTURE.md)
- [Security & Isolation Model](docs/SECURITY.md)
- [Configuration Guide](docs/CONFIGURATION.md)
- [Technical Report & Demo Guide](docs/TECHNICAL_REPORT.md)

---

## Getting Started

### Prerequisites
- Python **3.11+** (tested on Python 3.12)
- Git
- Docker (required for isolated untrusted-code execution in Phase 2+)

### Installation (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev,api]"
# Optional: build the React/TypeScript UI bundle (requires Node.js LTS)
cd frontend; npm install; npm run build; cd ..
```

### Quick Demo (`examples/demo_shop`)

```powershell
faultline analyze examples/demo_shop --query "apply_discount applies discount twice"
faultline investigate examples/demo_shop --bug "apply_discount applies discount twice" --allow-host-fallback
faultline verify-patch examples/demo_shop --patch-file examples/demo_shop/fix.diff --allow-host-fallback
faultline benchmark --limit 9 --allow-host-fallback
faultline serve
```

### Usage

Inspect active configuration and execution budgets:

```powershell
faultline info
```

Analyze a local Python repository and rank files relevant to a bug report:

```powershell
faultline analyze path/to/repo --query "checkout applies discount twice"
```

Emit structured JSON output for tooling or downstream pipelines:

```powershell
faultline analyze path/to/repo --query "checkout applies discount twice" --json
```

Run baseline or targeted pytest experiments in an isolated working copy:

```powershell
faultline test path/to/repo --target tests/test_checkout.py --json
# If Docker daemon is unavailable and you explicitly opt into host subprocess execution:
faultline test path/to/repo --allow-host-fallback --json
```

Trace runtime function calls, exceptions, and redacted locals during a test run:

```powershell
faultline trace path/to/repo --target tests/test_checkout.py --capture-locals --allow-host-fallback
```

Run a bounded investigation with competing hypotheses and structured evidence:

```powershell
faultline investigate path/to/repo --bug "checkout applies discount twice" --provider deterministic --allow-host-fallback
# Or using a local Ollama model (e.g. qwen2.5-coder:3b-instruct-q4_K_M) with repair verification:
faultline investigate path/to/repo --bug "checkout applies discount twice" --provider ollama --repair
```

Independently verify any unified diff patch against a repository in a disposable working copy:

```powershell
faultline verify-patch path/to/repo --patch-file fix.diff --allow-host-fallback --json
```

---

## Development & Verification

Run the test suite, linter, and strict type checker:

```powershell
pytest -v
ruff check src tests
mypy src
```

---

## Design Principles

1. **Deterministic tools first:** AST parsing, dependency graphs, test discovery, diff application, and verification verdicts never depend on an LLM.
2. **Bounded autonomy:** Investigations enforce hard caps on iterations, model calls, command timeouts, and memory.
3. **Security by boundary:** Untrusted repositories are confined via `WorkspacePathGuard` against path/symlink traversal and executed in isolated environments with no arbitrary host shell access for the model.
4. **Honest reporting:** Unverified or inconclusive outcomes are reported explicitly rather than masked behind model confidence.
