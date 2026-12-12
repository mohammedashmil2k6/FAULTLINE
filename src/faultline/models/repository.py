"""Repository intelligence domain models."""

from enum import StrEnum

from pydantic import BaseModel, Field


class SymbolKind(StrEnum):
    """Python AST symbol kinds tracked by the repository index."""

    MODULE = "module"
    CLASS = "class"
    FUNCTION = "function"
    METHOD = "method"


class SymbolInfo(BaseModel):
    """Metadata for a discovered Python symbol."""

    name: str
    qualified_name: str
    kind: SymbolKind
    file_path: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    signature: str | None = None
    docstring: str | None = None
    decorators: list[str] = Field(default_factory=list)


class DependencyEdge(BaseModel):
    """Directed relationship between modules or symbols."""

    source: str
    target: str
    kind: str = "imports"


class FileEntry(BaseModel):
    """Indexed metadata for a single repository file."""

    path: str
    size_bytes: int = Field(ge=0)
    is_test: bool = False
    imports: list[str] = Field(default_factory=list)
    symbols: list[SymbolInfo] = Field(default_factory=list)


class TestTarget(BaseModel):
    """Discovered executable test target."""

    node_id: str
    file_path: str
    name: str


class RepoMap(BaseModel):
    """Structured architectural snapshot of a target Python repository."""

    root_path: str
    total_files: int = Field(ge=0)
    python_files: int = Field(ge=0)
    test_files: int = Field(ge=0)
    files: list[FileEntry] = Field(default_factory=list)
    dependencies: list[DependencyEdge] = Field(default_factory=list)
    test_targets: list[TestTarget] = Field(default_factory=list)
    summary: str = ""
