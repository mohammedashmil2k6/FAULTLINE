# FAULTLINE Security Model & Isolation Strategy

## 1. Threat Model

FAULTLINE inspects and executes untrusted Python repositories, test suites, and LLM-proposed patches.

| Threat Vector | Risk | Mitigation Implemented |
|---|---|---|
| Malicious code in target repo (`conftest.py`, tests, imports) | Host filesystem/credential access, network exfiltration, fork bombs | `DockerExecutionSandbox`: `--network=none`, `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`, `--memory`, `--cpus`, `--pids-limit`, hard timeout + `docker rm -f` |
| Prompt injection in source comments, docstrings, or test output | Hijacking agent tool calls or overriding constraints | System prompt untrusted-data framing + strict `ToolRegistry` allowlist (zero arbitrary shell execution) |
| Path traversal or symlink escape | Reading/patching host files outside target repo | `WorkspacePathGuard.resolve_inside()` resolves symlinks and enforces `relative_to(root)`; `validate_pytest_targets()` blocks option-flag injection |
| Original repository corruption | Losing user code from bad candidate patches | All execution and patching runs inside `disposable_workspace()` temp copies; original repository is read-only to repair/execution steps |
| Credential/PII leakage into traces, SQLite, or LLM prompts | Exposing passwords, tokens, DSNs, or `os.environ` | `SensitiveDataFilter` + `redact_secrets()` + recursive JSON redaction in `SQLiteInvestigationStore` |

## 2. Execution Isolation Controls & Fallback Trade-offs

- **Primary isolation (`docker_isolated`)**: Runs `pytest` and the standalone stdlib trace plugin inside an ephemeral `python:3.12-slim` container with networking disabled and resource limits enforced.
- **Explicit opt-in fallback (`untrusted_host_fallback`)**: Disabled by default (`allow_untrusted_host_fallback=False`). If Docker is unavailable, FAULTLINE refuses execution unless the user explicitly passes `--allow-host-fallback` (or sets the env flag).
- **Security guarantees lost under host fallback**:
  - An ordinary host subprocess is **NOT a security sandbox**.
  - Even though `UntrustedHostFallbackSandbox` runs in a disposable copy with scrubbed environment variables and `PYTHONNOUSERSITE=1`, it still shares the user's OS privileges, local network access, and host filesystem permissions.

## 3. Known Limitations

1. Repositories requiring external C-extension wheels or PyPI packages not present in `python:3.12-slim` cannot install network dependencies under `--network=none` without pre-built custom base images.
2. Static `SensitiveDataFilter` key/pattern matching reduces credential leakage risk, but obfuscated secrets with non-standard variable names cannot be guaranteed caught.
3. Host fallback should only be used on repositories you trust when Docker is unavailable.
