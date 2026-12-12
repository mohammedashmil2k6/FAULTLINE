# FAULTLINE Security Model & Isolation Strategy

## 1. Threat Model

FAULTLINE inspects and executes untrusted Python repositories, test suites, and LLM-proposed patches. Threats include:

1. **Malicious or unsafe repository code**: `conftest.py`, `setup.py`, module import side effects, or tests executing arbitrary OS commands, exfiltrating host files/credentials, or making network calls.
2. **Prompt injection in untrusted repo artifacts**: Comments, docstrings, exception messages, or test outputs attempting to hijack the investigation agent or override tool constraints.
3. **Path traversal / symlink escapes**: Tool calls referencing `../../` or symlinks pointing outside the target repository workspace.
4. **Secret leakage**: Passwords, API tokens, database URLs, or environment variables leaking from runtime traces into logs, SQLite memory, or LLM prompts.

## 2. Security Controls

- **Zero arbitrary shell execution by the LLM**: Tools are strictly allowlisted and typed via Pydantic schemas.
- **Containerized execution boundary (primary)**: Disposable rootless/non-privileged Docker containers with `--network=none`, read-only/ephemeral copies, CPU/memory/PID/time limits, and no host credential mounts.
- **Path confinement**: Every file path is resolved (`realpath`) and verified to remain strictly inside the permitted workspace root before reading or patching.
- **Trace redaction**: Sensitive keys and patterns (passwords, tokens, API keys, DSNs, `os.environ`) are filtered/redacted before entering logs or LLM context.
- **Original repository preservation**: Candidate patches are only applied to disposable copies or temporary git worktrees.

## 3. Fallback Limitations (If Docker Is Unavailable)

If Docker is unavailable or daemonless execution cannot be used:
- An ordinary host `subprocess` with `PYTHONPATH` isolation and timeouts **is NOT a security sandbox**.
- A host subprocess still shares the user's OS privileges, local filesystem read access (unless OS-level sandboxing is applied), and network stack.
- Therefore, Phase 2+ will clearly distinguish `docker_isolated` execution from `untrusted_host_fallback` (requiring explicit opt-in and warning the user about lost isolation guarantees).
