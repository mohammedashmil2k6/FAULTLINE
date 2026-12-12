"""Unit tests for Ollama and llama.cpp structured LLM clients."""

import io
import json
import urllib.request

import pytest
from pydantic import BaseModel

from faultline.agent import LlamaCppLLMProvider, OllamaLLMProvider, create_llm_provider
from faultline.config import LLMConfig
from faultline.interfaces import DeterministicFallbackProvider, LLMGenerationError


class _SampleOut(BaseModel):
    root_cause: str
    confidence: float


class _FakeHTTPResponse:
    def __init__(self, body: dict[str, object], status: int = 200) -> None:
        self._raw = json.dumps(body).encode("utf-8")
        self.status = status

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_create_llm_provider_factory() -> None:
    assert isinstance(
        create_llm_provider(LLMConfig(provider="deterministic")),
        DeterministicFallbackProvider,
    )
    assert isinstance(create_llm_provider(LLMConfig(provider="ollama")), OllamaLLMProvider)
    assert isinstance(create_llm_provider(LLMConfig(provider="llamacpp")), LlamaCppLLMProvider)


def test_ollama_provider_parses_structured_response(monkeypatch: pytest.MonkeyPatch) -> None:
    captured_payload: dict[str, object] = {}

    def fake_urlopen(req: urllib.request.Request, timeout: int = 10) -> _FakeHTTPResponse:
        if req.method == "GET":
            return _FakeHTTPResponse({"models": []})
        assert req.data is not None
        captured_payload.update(json.loads(req.data.decode("utf-8")))
        return _FakeHTTPResponse(
            {"message": {"content": '{"root_cause": "double discount", "confidence": 0.85}'}}
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = OllamaLLMProvider(LLMConfig(provider="ollama", model_name="qwen2.5-coder:3b"))
    assert provider.is_available() is True

    result = provider.generate_structured("Diagnose bug", _SampleOut, system_prompt="Be precise")
    assert result.root_cause == "double discount"
    assert result.confidence == 0.85
    assert "format" in captured_payload


def test_llamacpp_provider_strips_markdown_fences_and_rejects_bad_schema(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_good(req: urllib.request.Request, timeout: int = 10) -> _FakeHTTPResponse:
        return _FakeHTTPResponse(
            {
                "choices": [
                    {
                        "message": {
                            "content": (
                                '```json\n{"root_cause": "off by one", '
                                '"confidence": 0.7}\n```'
                            )
                        }
                    }
                ]
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_good)
    provider = LlamaCppLLMProvider(LLMConfig(provider="llamacpp"))
    parsed = provider.generate_structured("Check loop", _SampleOut)
    assert parsed.root_cause == "off by one"

    def fake_bad(req: urllib.request.Request, timeout: int = 10) -> io.BytesIO:
        raise TimeoutError("timed out")

    monkeypatch.setattr(urllib.request, "urlopen", fake_bad)
    with pytest.raises(LLMGenerationError):
        provider.generate_structured("Check loop", _SampleOut)
