"""Python AST parser for symbols, imports, static calls, and test discovery."""

import ast
from dataclasses import dataclass, field
from pathlib import Path

from faultline.models.repository import (
    DependencyEdge,
    FileEntry,
    SymbolInfo,
    SymbolKind,
    TestTarget,
)


@dataclass(frozen=True)
class ReferenceHit:
    """Static AST reference to an identifier or attribute."""

    symbol_name: str
    file_path: str
    line: int
    context_symbol: str


@dataclass
class ParsedModule:
    """Structured AST extraction result for a single Python source file."""

    module_name: str
    file_entry: FileEntry
    call_edges: list[DependencyEdge] = field(default_factory=list)
    import_edges: list[DependencyEdge] = field(default_factory=list)
    test_targets: list[TestTarget] = field(default_factory=list)
    references: list[ReferenceHit] = field(default_factory=list)
    parse_error: str | None = None


def module_name_from_path(rel_path: str, *, strip_src_prefix: bool = True) -> str:
    """Convert a POSIX relative file path into a dotted Python module name."""
    posix = rel_path.removesuffix(".py")
    parts = posix.split("/")
    if strip_src_prefix and len(parts) > 1 and parts[0] == "src":
        parts = parts[1:]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts) if parts else "__root__"


def _format_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Build a readable function signature string from AST nodes."""
    prefix = "async def " if isinstance(node, ast.AsyncFunctionDef) else "def "
    args_str = ast.unparse(node.args)
    ret_str = f" -> {ast.unparse(node.returns)}" if node.returns is not None else ""
    return f"{prefix}{node.name}({args_str}){ret_str}"


def _resolve_relative_import(
    current_module: str,
    is_package_init: bool,
    target_module: str | None,
    level: int,
) -> str:
    """Resolve a relative Python import against current_module."""
    if level == 0:
        return target_module or ""
    parts = current_module.split(".") if current_module != "__root__" else []
    package_parts = parts if is_package_init else parts[:-1]
    climb = level - 1
    base_parts = package_parts[: max(0, len(package_parts) - climb)]
    if target_module:
        base_parts.extend(target_module.split("."))
    return ".".join(base_parts)


def _call_target_name(func_node: ast.expr) -> str | None:
    """Extract a readable callee name from an ast.Call.func expression."""
    if isinstance(func_node, ast.Name):
        return func_node.id
    if isinstance(func_node, ast.Attribute):
        owner = _call_target_name(func_node.value)
        return f"{owner}.{func_node.attr}" if owner else func_node.attr
    return None


def _collect_body_calls_and_refs(
    body: list[ast.stmt],
    caller_qname: str,
    file_path: str,
) -> tuple[list[DependencyEdge], list[ReferenceHit]]:
    """Walk direct statements inside a function/method without descending into nested defs."""
    calls: list[DependencyEdge] = []
    refs: list[ReferenceHit] = []
    seen_calls: set[str] = set()

    stack: list[ast.AST] = list(body)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(node, ast.Call):
            callee = _call_target_name(node.func)
            if callee and callee not in seen_calls:
                seen_calls.add(callee)
                calls.append(DependencyEdge(source=caller_qname, target=callee, kind="calls"))
        elif isinstance(node, ast.Name):
            refs.append(
                ReferenceHit(
                    symbol_name=node.id,
                    file_path=file_path,
                    line=node.lineno,
                    context_symbol=caller_qname,
                )
            )
        elif isinstance(node, ast.Attribute):
            refs.append(
                ReferenceHit(
                    symbol_name=node.attr,
                    file_path=file_path,
                    line=node.lineno,
                    context_symbol=caller_qname,
                )
            )
        stack.extend(ast.iter_child_nodes(node))

    return calls, refs


def _extract_function_symbol(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    *,
    kind: SymbolKind,
    parent_qname: str,
    file_path: str,
) -> SymbolInfo:
    """Build SymbolInfo for a function or method AST node."""
    qname = f"{parent_qname}.{node.name}"
    return SymbolInfo(
        name=node.name,
        qualified_name=qname,
        kind=kind,
        file_path=file_path,
        start_line=node.lineno,
        end_line=node.end_lineno or node.lineno,
        signature=_format_signature(node),
        docstring=ast.get_docstring(node),
        decorators=[ast.unparse(dec) for dec in node.decorator_list],
    )


def parse_python_file(
    absolute_path: Path,
    relative_path: str,
    size_bytes: int,
    *,
    is_test: bool,
) -> ParsedModule:
    """Parse a Python file into symbols, imports, call edges, and test targets."""
    module_name = module_name_from_path(relative_path)
    is_pkg_init = relative_path.endswith("__init__.py")

    try:
        source = absolute_path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(source, filename=relative_path)
    except SyntaxError as exc:
        return ParsedModule(
            module_name=module_name,
            file_entry=FileEntry(path=relative_path, size_bytes=size_bytes, is_test=is_test),
            parse_error=f"SyntaxError at line {exc.lineno}: {exc.msg}",
        )

    imports: list[str] = []
    import_edges: list[DependencyEdge] = []
    symbols: list[SymbolInfo] = []
    call_edges: list[DependencyEdge] = []
    test_targets: list[TestTarget] = []
    references: list[ReferenceHit] = []

    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
                import_edges.append(
                    DependencyEdge(source=module_name, target=alias.name, kind="imports")
                )
        elif isinstance(node, ast.ImportFrom):
            resolved = _resolve_relative_import(
                module_name, is_pkg_init, node.module, node.level
            )
            if resolved:
                imports.append(resolved)
                import_edges.append(
                    DependencyEdge(source=module_name, target=resolved, kind="imports")
                )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fn_sym = _extract_function_symbol(
                node, kind=SymbolKind.FUNCTION, parent_qname=module_name, file_path=relative_path
            )
            symbols.append(fn_sym)
            fn_calls, fn_refs = _collect_body_calls_and_refs(
                node.body, fn_sym.qualified_name, relative_path
            )
            call_edges.extend(fn_calls)
            references.extend(fn_refs)
            if is_test and node.name.startswith("test_"):
                test_targets.append(
                    TestTarget(
                        node_id=f"{relative_path}::{node.name}",
                        file_path=relative_path,
                        name=node.name,
                    )
                )
        elif isinstance(node, ast.ClassDef):
            cls_qname = f"{module_name}.{node.name}"
            symbols.append(
                SymbolInfo(
                    name=node.name,
                    qualified_name=cls_qname,
                    kind=SymbolKind.CLASS,
                    file_path=relative_path,
                    start_line=node.lineno,
                    end_line=node.end_lineno or node.lineno,
                    docstring=ast.get_docstring(node),
                    decorators=[ast.unparse(dec) for dec in node.decorator_list],
                )
            )
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    method_sym = _extract_function_symbol(
                        item,
                        kind=SymbolKind.METHOD,
                        parent_qname=cls_qname,
                        file_path=relative_path,
                    )
                    symbols.append(method_sym)
                    m_calls, m_refs = _collect_body_calls_and_refs(
                        item.body, method_sym.qualified_name, relative_path
                    )
                    call_edges.extend(m_calls)
                    references.extend(m_refs)
                    if is_test and node.name.startswith("Test") and item.name.startswith("test_"):
                        test_targets.append(
                            TestTarget(
                                node_id=f"{relative_path}::{node.name}::{item.name}",
                                file_path=relative_path,
                                name=f"{node.name}.{item.name}",
                            )
                        )

    return ParsedModule(
        module_name=module_name,
        file_entry=FileEntry(
            path=relative_path,
            size_bytes=size_bytes,
            is_test=is_test,
            imports=sorted(set(imports)),
            symbols=symbols,
        ),
        call_edges=call_edges,
        import_edges=import_edges,
        test_targets=test_targets,
        references=references,
    )
