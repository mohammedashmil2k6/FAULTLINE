"""NetworkX-backed module import and function call graphs."""

import networkx as nx

from faultline.models.repository import DependencyEdge


class RepositoryGraph:
    """Directed dependency graphs over discovered Python modules and symbols."""

    def __init__(self, internal_modules: set[str]) -> None:
        self.internal_modules = internal_modules
        self.import_graph: nx.DiGraph[str] = nx.DiGraph()
        self.call_graph: nx.DiGraph[str] = nx.DiGraph()
        for mod in sorted(internal_modules):
            self.import_graph.add_node(mod, internal=True)

    def _ensure_import_node(self, node: str) -> None:
        if node not in self.import_graph:
            self.import_graph.add_node(node, internal=node in self.internal_modules)

    def add_import_edges(self, edges: list[DependencyEdge]) -> None:
        """Insert module import edges into the import graph."""
        for edge in edges:
            self._ensure_import_node(edge.source)
            self._ensure_import_node(edge.target)
            self.import_graph.add_edge(edge.source, edge.target, kind=edge.kind)

    def add_call_edges(self, edges: list[DependencyEdge]) -> None:
        """Insert function/method call edges into the call graph."""
        for edge in edges:
            self.call_graph.add_edge(edge.source, edge.target, kind=edge.kind)

    def module_dependencies(self, module_name: str, *, internal_only: bool = True) -> list[str]:
        """Return modules imported by module_name."""
        if module_name not in self.import_graph:
            return []
        targets = list(self.import_graph.successors(module_name))
        if internal_only:
            targets = [t for t in targets if t in self.internal_modules]
        return sorted(targets)

    def module_dependents(self, module_name: str) -> list[str]:
        """Return internal modules that import module_name."""
        if module_name not in self.import_graph:
            return []
        return sorted(
            src
            for src in self.import_graph.predecessors(module_name)
            if src in self.internal_modules
        )

    def callees_of(self, qualified_name: str) -> list[str]:
        """Return statically discovered call targets from qualified_name."""
        if qualified_name not in self.call_graph:
            return []
        return sorted(self.call_graph.successors(qualified_name))

    def callers_of(self, symbol_name: str) -> list[str]:
        """Return functions/methods that statically call symbol_name or suffix .symbol_name."""
        callers: set[str] = set()
        suffix = f".{symbol_name}"
        for target in self.call_graph.nodes:
            if target == symbol_name or target.endswith(suffix):
                callers.update(self.call_graph.predecessors(target))
        return sorted(callers)
