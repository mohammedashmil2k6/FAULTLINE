"""Typed agent tool request, result, and error schemas."""

from typing import Any

from pydantic import BaseModel, Field


class ToolError(BaseModel):
    """Structured error returned when a tool call fails validation or execution."""

    code: str
    message: str
    retryable: bool = False


class ToolCallRequest(BaseModel):
    """Validated request to invoke an allowlisted tool."""

    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolCallResult(BaseModel):
    """Structured response from an allowlisted tool invocation."""

    tool_name: str
    ok: bool
    data: dict[str, Any] = Field(default_factory=dict)
    error: ToolError | None = None
    duration_seconds: float = Field(default=0.0, ge=0.0)
