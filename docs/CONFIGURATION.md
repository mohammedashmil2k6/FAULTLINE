# FAULTLINE Configuration Guide

FAULTLINE reads settings via `pydantic-settings` from environment variables or a `.env` file (see [`.env.example`](../.env.example)).

## LLM Settings (`FAULTLINE_LLM_*`)

| Variable | Default | Description |
|---|---|---|
| `FAULTLINE_LLM_PROVIDER` | `deterministic` | `deterministic`, `ollama`, or `llamacpp` |
| `FAULTLINE_LLM_MODEL_NAME` | `qwen2.5-coder:3b-instruct-q4_K_M` | Local quantized model tag (3B–4B recommended for 16 GB CPU) |
| `FAULTLINE_LLM_BASE_URL` | `http://127.0.0.1:11434` | Ollama or `llama-server` base URL |
| `FAULTLINE_LLM_CONTEXT_WINDOW_TOKENS` | `4096` | Context window cap to keep CPU inference responsive |
| `FAULTLINE_LLM_MAX_OUTPUT_TOKENS` | `1024` | Max tokens per structured JSON response |
| `FAULTLINE_LLM_TEMPERATURE` | `0.1` | Low sampling temperature for deterministic schema outputs |

## Budget & Sandbox Settings (`FAULTLINE_BUDGET_*`)

| Variable | Default | Description |
|---|---|---|
| `FAULTLINE_BUDGET_MAX_ITERATIONS` | `8` | Maximum hypothesis/experiment loop iterations |
| `FAULTLINE_BUDGET_MAX_MODEL_CALLS` | `20` | Hard cap on LLM calls per investigation |
| `FAULTLINE_BUDGET_MAX_INVESTIGATION_SECONDS` | `600` | Wall-clock time cap per investigation |
| `FAULTLINE_BUDGET_COMMAND_TIMEOUT_SECONDS` | `60` | Timeout per pytest/Docker execution |
| `FAULTLINE_BUDGET_SANDBOX_MEMORY_MB` | `1024` | Docker container RAM cap |
| `FAULTLINE_BUDGET_SANDBOX_CPUS` | `1.0` | Docker container CPU cap |
| `FAULTLINE_BUDGET_ALLOW_UNTRUSTED_HOST_FALLBACK` | `false` | Must be explicitly enabled if Docker is unavailable |
