"""Provider-independent local LLM clients (Ollama, llama.cpp, and deterministic mode)."""

import json
import urllib.error
import urllib.request
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from faultline.config import LLMConfig
from faultline.interfaces.llm import (
    DeterministicFallbackProvider,
    LLMGenerationError,
    LLMProvider,
)

TModel = TypeVar("TModel", bound=BaseModel)


def _post_json(url: str, payload: dict[str, Any], timeout_seconds: int) -> dict[str, Any]:
    """Send a JSON HTTP POST request using stdlib urllib."""
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw)
            if not isinstance(parsed, dict):
                raise LLMGenerationError(f"Expected JSON object from {url}, got {type(parsed)}.")
            return parsed
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise LLMGenerationError(f"HTTP inference call to {url} failed: {exc}") from exc


def _get_json(url: str, timeout_seconds: int = 3) -> bool:
    """Return True if an HTTP GET health check succeeds with 2xx."""
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            return 200 <= int(resp.status) < 300
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def _validate_json_content(content: str, response_schema: type[TModel]) -> TModel:
    """Strip optional markdown fences and validate raw model JSON against Pydantic schema."""
    cleaned = content.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 3:
            cleaned = "\n".join(lines[1:-1]).strip()
    try:
        return response_schema.model_validate_json(cleaned)
    except ValidationError as exc:
        raise LLMGenerationError(
            f"Model output failed {response_schema.__name__} validation: {exc}"
        ) from exc


class OllamaLLMProvider:
    """Local Ollama provider using /api/chat with native JSON schema enforcement."""

    def __init__(self, config: LLMConfig) -> None:
        self.config = config
        self._base = config.base_url.rstrip("/")

    @property
    def provider_name(self) -> str:
        return f"ollama:{self.config.model_name}"

    def is_available(self) -> bool:
        return _get_json(f"{self._base}/api/tags")

    def generate_structured(
        self,
        prompt: str,
        response_schema: type[TModel],
        *,
        system_prompt: str | None = None,
    ) -> TModel:
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        payload: dict[str, Any] = {
            "model": self.config.model_name,
            "messages": messages,
            "stream": False,
            "format": response_schema.model_json_schema(),
            "options": {
                "temperature": self.config.temperature,
                "num_ctx": self.config.context_window_tokens,
                "num_predict": self.config.max_output_tokens,
            },
        }
        data = _post_json(
            f"{self._base}/api/chat",
            payload,
            self.config.request_timeout_seconds,
        )
        message = data.get("message")
        content = message.get("content", "") if isinstance(message, dict) else ""
        if not isinstance(content, str) or not content.strip():
            raise LLMGenerationError("Ollama returned empty message content.")
        return _validate_json_content(content, response_schema)


class LlamaCppLLMProvider:
    """Local llama.cpp server provider via OpenAI-compatible /v1/chat/completions."""

    def __init__(self, config: LLMConfig) -> None:
        self.config = config
        self._base = config.base_url.rstrip("/")

    @property
    def provider_name(self) -> str:
        return f"llamacpp:{self.config.model_name}"

    def is_available(self) -> bool:
        return _get_json(f"{self._base}/health")

    def generate_structured(
        self,
        prompt: str,
        response_schema: type[TModel],
        *,
        system_prompt: str | None = None,
    ) -> TModel:
        schema_hint = json.dumps(response_schema.model_json_schema())
        sys_msg = (
            f"{system_prompt or ''}\n"
            f"Respond ONLY with valid JSON matching schema: {schema_hint}"
        ).strip()
        payload: dict[str, Any] = {
            "model": self.config.model_name,
            "messages": [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": prompt},
            ],
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_output_tokens,
            "response_format": {"type": "json_object"},
        }
        data = _post_json(
            f"{self._base}/v1/chat/completions",
            payload,
            self.config.request_timeout_seconds,
        )
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise LLMGenerationError("llama.cpp returned no choices.")
        msg = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = msg.get("content", "") if isinstance(msg, dict) else ""
        if not isinstance(content, str) or not content.strip():
            raise LLMGenerationError("llama.cpp returned empty choice content.")
        return _validate_json_content(content, response_schema)


def create_llm_provider(config: LLMConfig) -> LLMProvider:
    """Instantiate the configured LLMProvider backend."""
    if config.provider == "ollama":
        return OllamaLLMProvider(config)
    if config.provider == "llamacpp":
        return LlamaCppLLMProvider(config)
    return DeterministicFallbackProvider()
