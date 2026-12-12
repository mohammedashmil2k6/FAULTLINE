"""Provider-independent LLM interface and deterministic fallback."""

from typing import Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel

TModel = TypeVar("TModel", bound=BaseModel)


class LLMGenerationError(RuntimeError):
    """Raised when an LLM backend fails to return valid structured output."""


@runtime_checkable
class LLMProvider(Protocol):
    """Abstract interface for local or hosted structured-output inference."""

    @property
    def provider_name(self) -> str:
        """Identifier for the active backend (e.g. 'ollama', 'deterministic')."""
        ...

    def is_available(self) -> bool:
        """Return True if the inference backend is reachable and ready."""
        ...

    def generate_structured(
        self,
        prompt: str,
        response_schema: type[TModel],
        *,
        system_prompt: str | None = None,
    ) -> TModel:
        """Generate a validated Pydantic response matching response_schema."""
        ...


class DeterministicFallbackProvider:
    """Zero-LLM baseline used for testing and non-AI fallback paths."""

    @property
    def provider_name(self) -> str:
        return "deterministic"

    def is_available(self) -> bool:
        return True

    def generate_structured(
        self,
        prompt: str,
        response_schema: type[TModel],
        *,
        system_prompt: str | None = None,
    ) -> TModel:
        raise LLMGenerationError(
            f"Deterministic provider cannot synthesize {response_schema.__name__}; "
            "configure a local Ollama/llama.cpp provider for AI reasoning."
        )
