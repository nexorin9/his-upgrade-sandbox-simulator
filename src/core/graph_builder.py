"""M1: Module dependency graph builder — JSON parsing layer."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ModuleInfo:
    """HIS module metadata."""

    id: str
    name: str
    category: str
    status: str = "active"
    impact_radius: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class DependencyEdge:
    """Directed edge between two HIS modules."""

    from_module_id: str
    to_module_id: str
    delay_ms: int = 0
    criticality: str = "normal"


class ModuleGraphParser:
    """Parse modules.json into a list of ModuleInfo objects."""

    def parse(self, modules_json: str | Path | dict) -> list[ModuleInfo]:
        """Parse modules JSON source into ModuleInfo list.

        Args:
            modules_json: file path, JSON string, or already-parsed dict

        Returns:
            List[ModuleInfo] sorted by module id for determinism
        """
        data = self._load(modules_json)
        modules = data.get("modules", [])
        result = []
        for m in modules:
            result.append(
                ModuleInfo(
                    id=str(m["id"]),
                    name=str(m.get("name", m["id"])),
                    category=str(m.get("category", "unknown")),
                    status=str(m.get("status", "active")),
                    impact_radius=int(m.get("impact_radius", 0)),
                    metadata=m.get("metadata", {}),
                )
            )
        result.sort(key=lambda x: x.id)
        return result

    def _load(self, source: str | Path | dict) -> dict:
        if isinstance(source, dict):
            return source
        path = Path(source)
        if path.exists():
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        return json.loads(str(source))


class DependencyParser:
    """Parse dependencies.json into a list of DependencyEdge objects."""

    def parse(self, deps_json: str | Path | dict) -> list[DependencyEdge]:
        """Parse dependencies JSON source into DependencyEdge list.

        Args:
            deps_json: file path, JSON string, or already-parsed dict

        Returns:
            List[DependencyEdge] in parse order
        """
        data = self._load(deps_json)
        dependencies = data.get("dependencies", [])
        result = []
        for d in dependencies:
            result.append(
                DependencyEdge(
                    from_module_id=str(d["from"]),
                    to_module_id=str(d["to"]),
                    delay_ms=int(d.get("delay_ms", 0)),
                    criticality=str(d.get("criticality", "normal")),
                )
            )
        return result

    def _load(self, source: str | Path | dict) -> dict:
        if isinstance(source, dict):
            return source
        path = Path(source)
        if path.exists():
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        return json.loads(str(source))


def validate_module_ids(
    modules: list[ModuleInfo], dependencies: list[DependencyEdge]
) -> list[str]:
    """Return list of module IDs referenced in dependencies but not defined.

    Args:
        modules: list of defined ModuleInfo
        dependencies: list of DependencyEdge

    Returns:
        List of unknown module IDs (empty means valid)
    """
    known = {m.id for m in modules}
    unknown = []
    for dep in dependencies:
        for mid in (dep.from_module_id, dep.to_module_id):
            if mid not in known and mid not in unknown:
                unknown.append(mid)
    return unknown


class HisDiGraphBuilder:
    """Build and manipulate NetworkX DiGraph from HIS module data."""

    def __init__(self):
        self._graph = None
        self._module_info: dict[str, ModuleInfo] = {}

    def build_graph(
        self,
        modules: list[ModuleInfo],
        dependencies: list[DependencyEdge],
    ) -> "HisDiGraphBuilder":
        """Build NetworkX DiGraph from modules and dependency edges.

        Args:
            modules: list of ModuleInfo objects
            dependencies: list of DependencyEdge objects

        Returns:
            self for chaining
        """
        import networkx as nx

        self._module_info = {m.id: m for m in modules}
        self._graph = nx.DiGraph()

        for m in modules:
            self._graph.add_node(m.id, **{
                "name": m.name,
                "category": m.category,
                "status": m.status,
                "impact_radius": m.impact_radius,
            })

        for dep in dependencies:
            self._graph.add_edge(
                dep.from_module_id,
                dep.to_module_id,
                delay_ms=dep.delay_ms,
                criticality=dep.criticality,
            )
            if dep.from_module_id not in self._module_info:
                self._module_info[dep.from_module_id] = ModuleInfo(
                    id=dep.from_module_id, name=dep.from_module_id, category="unknown"
                )
            if dep.to_module_id not in self._module_info:
                self._module_info[dep.to_module_id] = ModuleInfo(
                    id=dep.to_module_id, name=dep.to_module_id, category="unknown"
                )

        return self

    @property
    def graph(self):
        """Get the underlying NetworkX DiGraph."""
        return self._graph

    def add_module(self, module: ModuleInfo) -> "HisDiGraphBuilder":
        """Incrementally add a module; if not in graph, create isolated node.

        Args:
            module: ModuleInfo to add

        Returns:
            self for chaining
        """
        if self._graph is None:
            import networkx as nx

            self._graph = nx.DiGraph()
        self._module_info[module.id] = module
        if module.id not in self._graph:
            self._graph.add_node(
                module.id,
                name=module.name,
                category=module.category,
                status=module.status,
                impact_radius=module.impact_radius,
            )
        return self

    def get_dependencies(self, module_id: str) -> list[str]:
        """Get direct downstream dependencies (modules this module depends on).

        Args:
            module_id: source module ID

        Returns:
            List of module IDs this module depends on (outgoing edges)
        """
        if self._graph is None or module_id not in self._graph:
            return []
        return list(self._graph.successors(module_id))

    def get_reverse_dependencies(self, module_id: str) -> list[str]:
        """Get direct upstream dependencies (modules that depend on this one).

        Args:
            module_id: target module ID

        Returns:
            List of module IDs that depend on this module (incoming edges)
        """
        if self._graph is None or module_id not in self._graph:
            return []
        return list(self._graph.predecessors(module_id))

    def get_all_downstream(self, module_id: str) -> set[str]:
        """Recursively get all downstream modules reachable from this module.

        Args:
            module_id: starting module ID

        Returns:
            Set of all reachable module IDs (descendants)
        """
        import networkx as nx

        if self._graph is None or module_id not in self._graph:
            return set()
        return set(nx.descendants(self._graph, module_id))

    def to_dot_export(self) -> str:
        """Export graph to DOT format for visualization.

        Returns:
            DOT-formatted string
        """
        if self._graph is None:
            return "digraph HIS { }"

        lines = ["digraph HIS {"]
        for node in self._graph.nodes():
            attrs = self._graph.nodes[node]
            label = attrs.get("name", node)
            color = attrs.get("category", "unknown")
            lines.append(f'    "{node}" [label="{label}", color="{color}"];')
        for edge in self._graph.edges():
            delay = self._graph.edges[edge].get("delay_ms", 0)
            lines.append(f'    "{edge[0]}" -> "{edge[1]}" [delay_ms={delay}];')
        lines.append("}")
        return "\n".join(lines)


class ModuleConfigValidator:
    """Validate HIS module configuration for structural issues."""

    def __init__(self, graph: Any | None = None):
        self._graph = graph

    def set_graph(self, graph: Any) -> "ModuleConfigValidator":
        """Set the graph to validate.

        Args:
            graph: NetworkX DiGraph

        Returns:
            self for chaining
        """
        self._graph = graph
        return self

    def validate_circular_dependencies(self) -> tuple[bool, list[str]]:
        """Check for circular dependencies using topological sort.

        Returns:
            (has_cycle, trapped_nodes) — has_cycle is True if a cycle exists,
            trapped_nodes lists modules involved in the cycle
        """
        if self._graph is None:
            return False, []

        import networkx as nx

        try:
            nx.find_cycle(self._graph, orientation="original")
            return True, []
        except nx.NetworkXNoCycle:
            return False, []

    def get_trapped_modules(self) -> list[str]:
        """Return list of modules that are part of a cycle.

        Returns:
            List of module IDs trapped in circular dependencies
        """
        if self._graph is None:
            return []

        import networkx as nx

        try:
            cycle_edges = nx.find_cycle(self._graph, orientation="original")
            trapped = set()
            for edge in cycle_edges:
                trapped.add(str(edge[0]))
                trapped.add(str(edge[1]))
            return sorted(trapped)
        except nx.NetworkXNoCycle:
            return []


class CircularDependencyDetector:
    """Detect circular dependencies in HIS module dependency graph."""

    def __init__(self, graph: Any | None = None):
        self._graph = graph

    def set_graph(self, graph: Any) -> "CircularDependencyDetector":
        """Set the graph to analyze.

        Args:
            graph: NetworkX DiGraph

        Returns:
            self for chaining
        """
        self._graph = graph
        return self

    def has_cycle(self) -> bool:
        """Return True if the graph contains at least one cycle.

        Returns:
            True if circular dependency exists
        """
        if self._graph is None:
            return False

        import networkx as nx

        try:
            nx.find_cycle(self._graph, orientation="original")
            return True
        except nx.NetworkXNoCycle:
            return False

    def find_cycles(self) -> list[list[str]]:
        """Find all cycles in the dependency graph.

        Returns:
            List of cycles, each cycle is a list of module IDs forming a cycle
        """
        if self._graph is None:
            return []

        import networkx as nx

        cycles = []
        try:
            for cycle in nx.simple_cycles(self._graph):
                if len(cycle) > 0:
                    cycles.append(cycle)
        except nx.NetworkXNoCycle:
            pass
        return cycles

    def get_trapped_nodes(self) -> list[str]:
        """Return all nodes involved in any cycle.

        Returns:
            Sorted list of unique module IDs that appear in cycles
        """
        if self._graph is None:
            return []

        import networkx as nx

        trapped: set[str] = set()
        try:
            for cycle in nx.simple_cycles(self._graph):
                for node in cycle:
                    trapped.add(str(node))
        except nx.NetworkXNoCycle:
            pass
        return sorted(trapped)


def generate_default_graph() -> tuple[list[ModuleInfo], list[DependencyEdge]]:
    """Generate built-in synthetic HIS module dependency matrix.

    Returns:
        (modules, dependencies) — tuple of ModuleInfo list and DependencyEdge list
    """
    modules = [
        ModuleInfo(id="registration", name="挂号", category="outpatient"),
        ModuleInfo(id="triage", name="分诊", category="outpatient"),
        ModuleInfo(id="consultation", name="门诊接诊", category="outpatient"),
        ModuleInfo(id="prescription", name="处方开立", category="clinical"),
        ModuleInfo(id="pharmacy", name="药房管理", category="pharmacy"),
        ModuleInfo(id="lab", name="检验管理", category="clinical"),
        ModuleInfo(id="imaging", name="影像检查", category="clinical"),
        ModuleInfo(id="billing", name="计费", category="financial"),
        ModuleInfo(id="emr", name="电子病历", category="clinical"),
        ModuleInfo(id="surgery", name="手术麻醉", category="clinical"),
        ModuleInfo(id="icu", name="重症ICU", category="clinical"),
        ModuleInfo(id="blood", name="输血管理", category="clinical"),
        ModuleInfo(id="medical_record", name="病案管理", category="administrative"),
        ModuleInfo(id="insurance", name="医保结算", category="financial"),
    ]

    dependencies = [
        DependencyEdge(from_module_id="registration", to_module_id="triage"),
        DependencyEdge(from_module_id="triage", to_module_id="consultation"),
        DependencyEdge(from_module_id="consultation", to_module_id="prescription"),
        DependencyEdge(from_module_id="prescription", to_module_id="pharmacy"),
        DependencyEdge(from_module_id="consultation", to_module_id="lab"),
        DependencyEdge(from_module_id="consultation", to_module_id="imaging"),
        DependencyEdge(from_module_id="prescription", to_module_id="billing"),
        DependencyEdge(from_module_id="lab", to_module_id="billing"),
        DependencyEdge(from_module_id="imaging", to_module_id="billing"),
        DependencyEdge(from_module_id="consultation", to_module_id="emr"),
        DependencyEdge(from_module_id="surgery", to_module_id="emr"),
        DependencyEdge(from_module_id="icu", to_module_id="emr"),
        DependencyEdge(from_module_id="blood", to_module_id="emr"),
        DependencyEdge(from_module_id="emr", to_module_id="medical_record"),
        DependencyEdge(from_module_id="billing", to_module_id="insurance"),
        DependencyEdge(from_module_id="surgery", to_module_id="icu"),
        DependencyEdge(from_module_id="icu", to_module_id="blood"),
    ]

    return modules, dependencies