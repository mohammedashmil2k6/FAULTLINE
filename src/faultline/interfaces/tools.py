"""Typed allowlisted agent tool interface and registry."""

import time
from typing import Any, Generic, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from faultline.models.tools import ToolCallRequest, ToolCallResult, ToolError

TIn = TypeVar("TIn", bound=BaseModel)
TOut = TypeVar("TOut", bound=BaseModel)


class AgentTool(Protocol, Generic[TIn, TOut]):
    """Contract implemented by every investigation tool exposed to the agent."""

    name: str
    description: str
    input_schema: type[TIn]
    output_schema: type[TOut]

    def execute(self, args: TIn) -> TOut:
        """Execute the tool with validated arguments."""
        ...


class ToolRegistry:
    """Allowlisted dispatcher that validates inputs, outputs, and captures errors."""

    def __init__(self) -> None:
        self._tools: dict[str, AgentTool[Any, Any]] = {}

    def register(self, tool: AgentTool[Any, Any]) -> None:
        """Register an approved tool by unique name."""
        if tool.name in self._tools:
            raise ValueError(f"Tool '{tool.name}' is already registered.")
        self._tools[tool.name] = tool

    def list_tools(self) -> list[str]:
        """Return sorted names of all allowlisted tools."""
        return sorted(self._tools)

    def invoke(self, request: ToolCallRequest) -> ToolCallResult:
        """Validate arguments, run the allowlisted tool, and return structured output."""
        started = time.perf_counter()
        tool = self._tools.get(request.tool_name)
        if tool is None:
            return ToolCallResult(
                tool_name=request.tool_name,
                ok=False,
                error=ToolError(
                    code="UNKNOWN_TOOL",
                    message=f"Tool '{request.tool_name}' is not in the allowlist.",
                    retryable=False,
                ),
                duration_seconds=time.perf_counter() - started,
            )

        try:
            validated_args = tool.input_schema.model_validate(request.arguments)
        except ValidationError as exc:
            return ToolCallResult(
                tool_name=request.tool_name,
                ok=False,
                error=ToolError(
                    code="INVALID_ARGUMENTS",
                    message=str(exc),
                    retryable=True,
                ),
                duration_seconds=time.perf_counter() - started,
            )

        try:
            output = tool.execute(validated_args)
            validated_out = tool.output_schema.model_validate(output)
        except Exception as exc:  # noqa: BLE001 - boundary converts tool faults to structured errors
            return ToolCallResult(
                tool_name=request.tool_name,
                ok=False,
                error=ToolError(
                    code="EXECUTION_ERROR",
                    message=f"{type(exc).__name__}: {exc}",
                    retryable=False,
                ),
                duration_seconds=time.perf_counter() - started,
            )

        return ToolCallResult(
            tool_name=request.tool_name,
            ok=True,
            data=validated_out.model_dump(mode="json"),
            duration_seconds=time.perf_counter() - started,
        )
