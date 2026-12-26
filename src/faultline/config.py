"""Runtime configuration for FAULTLINE."""

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMConfig(BaseSettings):
    """Settings for provider-independent local-first LLM inference."""

    model_config = SettingsConfigDict(env_prefix="FAULTLINE_LLM_", extra="ignore")

    provider: Literal["ollama", "llamacpp", "deterministic"] = "deterministic"
    model_name: str = "qwen2.5-coder:3b-instruct-q4_K_M"
    base_url: str = "http://127.0.0.1:11434"
    context_window_tokens: int = Field(default=4096, ge=512, le=32768)
    max_output_tokens: int = Field(default=1024, ge=128, le=8192)
    temperature: float = Field(default=0.1, ge=0.0, le=1.0)
    request_timeout_seconds: int = Field(default=90, ge=5, le=600)


class ExecutionBudgetConfig(BaseSettings):
    """Hard bounds for autonomous investigation loops and sandboxed runs."""

    model_config = SettingsConfigDict(env_prefix="FAULTLINE_BUDGET_", extra="ignore")

    max_iterations: int = Field(default=8, ge=1, le=50)
    max_model_calls: int = Field(default=20, ge=1, le=200)
    max_investigation_seconds: int = Field(default=600, ge=30, le=7200)
    command_timeout_seconds: int = Field(default=60, ge=5, le=600)
    sandbox_memory_mb: int = Field(default=1024, ge=128, le=8192)
    sandbox_cpus: float = Field(default=1.0, ge=0.25, le=4.0)
    docker_image: str = "faultline-sandbox:py312"
    allow_untrusted_host_fallback: bool = False


class FaultlineSettings(BaseSettings):
    """Top-level application configuration."""

    model_config = SettingsConfigDict(env_prefix="FAULTLINE_", extra="ignore")

    data_dir: Path = Path(".faultline")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    llm: LLMConfig = Field(default_factory=LLMConfig)
    budget: ExecutionBudgetConfig = Field(default_factory=ExecutionBudgetConfig)
