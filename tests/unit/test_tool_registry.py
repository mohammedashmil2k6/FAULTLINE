"""Unit tests for tool allowlisting, schema validation, and path confinement."""

from pathlib import Path

import pytest
from pydantic import BaseModel

from faultline.interfaces import PathEscapeError, ToolRegistry, WorkspacePathGuard
from faultline.models import ToolCallRequest


class _EchoIn(BaseModel):
    message: str


class _EchoOut(BaseModel):
    echoed: str


class _EchoTool:
    name = "echo"
    description = "Echo a message for testing."
    input_schema = _EchoIn
    output_schema = _EchoOut

    def execute(self, args: _EchoIn) -> _EchoOut:
        return _EchoOut(echoed=args.message)


def test_tool_registry_rejects_unknown_tool() -> None:
    registry = ToolRegistry()
    res = registry.invoke(ToolCallRequest(tool_name="rm_rf", arguments={}))
    assert res.ok is False
    assert res.error is not None
    assert res.error.code == "UNKNOWN_TOOL"


def test_tool_registry_validates_arguments_and_returns_output() -> None:
    registry = ToolRegistry()
    registry.register(_EchoTool())

    bad = registry.invoke(ToolCallRequest(tool_name="echo", arguments={"wrong": 1}))
    assert bad.ok is False
    assert bad.error is not None
    assert bad.error.code == "INVALID_ARGUMENTS"

    good = registry.invoke(ToolCallRequest(tool_name="echo", arguments={"message": "ok"}))
    assert good.ok is True
    assert good.data == {"echoed": "ok"}


def test_workspace_path_guard_blocks_traversal(sample_workspace: Path) -> None:
    guard = WorkspacePathGuard(sample_workspace)
    inside = guard.resolve_inside("app.py")
    assert inside == (sample_workspace / "app.py").resolve()

    with pytest.raises(PathEscapeError):
        guard.resolve_inside("../outside.py")

    with pytest.raises(PathEscapeError):
        guard.resolve_inside(sample_workspace.parent / "outside.py")
