"""Searchable repository index, relevance scoring, and concise summaries."""

import re
from pathlib import Path

from pydantic import BaseModel, Field

from faultline.models.repository import DependencyEdge, RepoMap, SymbolInfo, TestTarget
from faultline.repo_intel.ast_parser import (
    ParsedModule,
    ReferenceHit,
    module_name_from_path,
    parse_python_file,
)
from faultline.repo_intel.graph import RepositoryGraph
from faultline.repo_intel.scanner import scan_repository

_STOP_WORDS: frozenset[str] = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "when",
        "after",
        "before",
        "into",
        "only",
        "error",
        "bug",
        "issue",
        "fails",
        "failing",
        "failed",
        "does",
        "not",
        "are",
        "was",
        "were",
    }
)


class RelevantCandidate(BaseModel):
    """Ranked repository file potentially relevant to a bug report."""

    file_path: str
    score: float = Field(ge=0.0)
    matched_terms: list[str] = Field(default_factory=list)
    matched_symbols: list[str] = Field(default_factory=list)
    is_test: bool = False


class RepoAnalysisReport(BaseModel):
    """Complete deterministic Phase 1 repository analysis report."""

    repo_map: RepoMap
    parse_errors: dict[str, str] = Field(default_factory=dict)
    skipped_paths: list[str] = Field(default_factory=list)
    relevant_candidates: list[RelevantCandidate] = Field(default_factory=list)


def tokenize_query(text: str) -> list[str]:
    """Extract normalized search tokens including snake_case and CamelCase parts."""
    raw_tokens = re.findall(r"[A-Za-z0-9_]+", text)
    terms: list[str] = []
    seen: set[str] = set()
    for raw in raw_tokens:
        # Split CamelCase before lowercasing so identifiers like CartService yield cart, service.
        parts = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", raw).lower().split("_")
        for candidate in [raw.lower(), *parts]:
            if len(candidate) >= 3 and candidate not in _STOP_WORDS and candidate not in seen:
                seen.add(candidate)
                terms.append(candidate)
    return terms


class RepositoryIndex:
    """In-memory structured index over a parsed Python repository."""

    def __init__(
        self,
        repo_map: RepoMap,
        parsed_modules: list[ParsedModule],
        graph: RepositoryGraph,
    ) -> None:
        self.repo_map = repo_map
        self.graph = graph
        self._modules_by_path: dict[str, ParsedModule] = {
            m.file_entry.path: m for m in parsed_modules
        }
        self._path_by_module: dict[str, str] = {
            m.module_name: m.file_entry.path for m in parsed_modules
        }
        self._all_symbols: list[SymbolInfo] = [
            sym for m in parsed_modules for sym in m.file_entry.symbols
        ]
        self._all_references: list[ReferenceHit] = [
            ref for m in parsed_modules for ref in m.references
        ]

    def find_symbol(self, query: str) -> list[SymbolInfo]:
        """Find symbols matching exact name, qualified name, or case-insensitive substring."""
        q_lower = query.lower()
        exact = [
            s
            for s in self._all_symbols
            if s.name.lower() == q_lower or s.qualified_name.lower() == q_lower
        ]
        if exact:
            return exact
        return [
            s
            for s in self._all_symbols
            if q_lower in s.name.lower() or q_lower in s.qualified_name.lower()
        ]

    def find_references(self, symbol_name: str) -> list[ReferenceHit]:
        """Find AST references matching symbol_name."""
        return [ref for ref in self._all_references if ref.symbol_name == symbol_name]

    def find_related_tests(self, file_path: str) -> list[TestTarget]:
        """Return test targets in modules that import file_path's module or match its stem."""
        mod_name = module_name_from_path(file_path)
        stem = Path(file_path).stem.lower()
        dependent_modules = set(self.graph.module_dependents(mod_name))

        related: list[TestTarget] = []
        seen_ids: set[str] = set()
        for parsed in self._modules_by_path.values():
            if not parsed.file_entry.is_test:
                continue
            matches_import = parsed.module_name in dependent_modules or any(
                imp == mod_name or imp.startswith(f"{mod_name}.")
                for imp in parsed.file_entry.imports
            )
            matches_name = stem in Path(parsed.file_entry.path).stem.lower()
            if matches_import or matches_name:
                for target in parsed.test_targets:
                    if target.node_id not in seen_ids:
                        seen_ids.add(target.node_id)
                        related.append(target)
        return related

    def detect_relevant_code(
        self,
        bug_description: str,
        *,
        limit: int = 8,
    ) -> list[RelevantCandidate]:
        """Score repository files deterministically against bug_description."""
        terms = tokenize_query(bug_description)
        if not terms:
            return []

        candidates: dict[str, RelevantCandidate] = {}
        for path, parsed in self._modules_by_path.items():
            path_lower = path.lower()
            matched_terms: set[str] = set()
            matched_symbols: list[str] = []
            score = 0.0

            for term in terms:
                if term in path_lower:
                    score += 3.0
                    matched_terms.add(term)

            for sym in parsed.file_entry.symbols:
                sym_blob = f"{sym.name} {sym.docstring or ''}".lower()
                sym_hits = [term for term in terms if term in sym_blob]
                if sym_hits:
                    score += 2.0 * len(sym_hits)
                    matched_terms.update(sym_hits)
                    matched_symbols.append(sym.qualified_name)

            if score > 0.0:
                # Slightly prefer implementation modules over tests when scores tie.
                if parsed.file_entry.is_test:
                    score *= 0.85
                candidates[path] = RelevantCandidate(
                    file_path=path,
                    score=round(score, 2),
                    matched_terms=sorted(matched_terms),
                    matched_symbols=sorted(set(matched_symbols)),
                    is_test=parsed.file_entry.is_test,
                )

        # Boost direct dependents (often tests or callers) of top-scoring non-test modules.
        top_non_test = [c for c in candidates.values() if not c.is_test]
        for item in sorted(top_non_test, key=lambda c: c.score, reverse=True)[:3]:
            mod_name = module_name_from_path(item.file_path)
            for dep_mod in self.graph.module_dependents(mod_name):
                dep_path = self._path_by_module.get(dep_mod)
                if dep_path and dep_path not in candidates:
                    parsed_dep = self._modules_by_path[dep_path]
                    candidates[dep_path] = RelevantCandidate(
                        file_path=dep_path,
                        score=round(item.score * 0.4, 2),
                        matched_terms=[f"depends_on:{mod_name}"],
                        is_test=parsed_dep.file_entry.is_test,
                    )

        ranked = sorted(
            candidates.values(),
            key=lambda c: (-c.score, c.file_path),
        )
        return ranked[:limit]


def _build_summary(
    root_path: Path,
    total_files: int,
    parsed_modules: list[ParsedModule],
    test_targets: list[TestTarget],
) -> str:
    """Create a concise deterministic architectural summary."""
    py_count = len(parsed_modules)
    test_file_count = sum(1 for m in parsed_modules if m.file_entry.is_test)
    symbol_count = sum(len(m.file_entry.symbols) for m in parsed_modules)
    top_modules = [
        f"{m.file_entry.path} ({len(m.file_entry.symbols)} symbols)"
        for m in sorted(
            (m for m in parsed_modules if not m.file_entry.is_test),
            key=lambda x: len(x.file_entry.symbols),
            reverse=True,
        )[:5]
    ]
    top_str = ", ".join(top_modules) if top_modules else "none"
    return (
        f"Repository '{root_path.name}': {total_files} total files, {py_count} Python files "
        f"({test_file_count} test files, {len(test_targets)} test targets), "
        f"{symbol_count} symbols. Key source files: {top_str}."
    )


def analyze_repository(
    repo_path: Path,
    *,
    query: str | None = None,
    max_file_bytes: int = 1_000_000,
) -> tuple[RepoAnalysisReport, RepositoryIndex]:
    """Scan, parse, graph, and index a Python repository deterministically."""
    scan = scan_repository(repo_path, max_file_bytes=max_file_bytes)
    parsed_modules: list[ParsedModule] = []
    parse_errors: dict[str, str] = {}

    for scanned in scan.python_files:
        parsed = parse_python_file(
            scanned.absolute_path,
            scanned.relative_path,
            scanned.size_bytes,
            is_test=scanned.is_test,
        )
        parsed_modules.append(parsed)
        if parsed.parse_error:
            parse_errors[scanned.relative_path] = parsed.parse_error

    internal_modules = {m.module_name for m in parsed_modules}
    graph = RepositoryGraph(internal_modules)
    all_edges: list[DependencyEdge] = []
    all_tests: list[TestTarget] = []

    for parsed in parsed_modules:
        graph.add_import_edges(parsed.import_edges)
        graph.add_call_edges(parsed.call_edges)
        all_edges.extend(parsed.import_edges)
        all_edges.extend(parsed.call_edges)
        all_tests.extend(parsed.test_targets)

    repo_map = RepoMap(
        root_path=str(scan.root_path),
        total_files=scan.total_files,
        python_files=len(parsed_modules),
        test_files=sum(1 for m in parsed_modules if m.file_entry.is_test),
        files=[m.file_entry for m in parsed_modules],
        dependencies=all_edges,
        test_targets=all_tests,
        summary=_build_summary(scan.root_path, scan.total_files, parsed_modules, all_tests),
    )

    index = RepositoryIndex(repo_map, parsed_modules, graph)
    relevant = index.detect_relevant_code(query) if query else []
    report = RepoAnalysisReport(
        repo_map=repo_map,
        parse_errors=parse_errors,
        skipped_paths=scan.skipped_paths,
        relevant_candidates=relevant,
    )
    return report, index
