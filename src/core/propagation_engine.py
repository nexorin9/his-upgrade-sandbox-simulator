"""M2: Impact propagation engine — compute failure impact radius and affected modules."""

from __future__ import annotations

from collections import deque
from typing import Any


class ImpactPropagationEngine:
    """Compute impact of a module failure on the HIS dependency graph."""

    def __init__(self):
        self._graph = None

    def set_graph(self, graph: Any) -> "ImpactPropagationEngine":
        """Set the graph to analyze.

        Args:
            graph: NetworkX DiGraph

        Returns:
            self for chaining
        """
        self._graph = graph
        return self

    def compute_impact_radius(self, module_id: str) -> int:
        """Compute impact radius via reverse BFS from module_id.

        Counts how many modules would be affected if `module_id` failed.
        Uses reverse edges (predecessors) to find upstream impact.

        Args:
            module_id: starting module ID (the one that failed)

        Returns:
            Number of reachable upstream modules
        """
        if self._graph is None or module_id not in self._graph:
            return 0

        visited: set[str] = set()
        queue: deque[str] = deque()

        # Reverse BFS: start from module_id, go to predecessors (modules that depend on it)
        queue.append(module_id)
        visited.add(module_id)

        while queue:
            current = queue.popleft()
            for predecessor in self._graph.predecessors(current):
                if predecessor not in visited:
                    visited.add(predecessor)
                    queue.append(predecessor)

        # Subtract the starting module itself
        return len(visited) - 1

    def compute_impact_set(self, module_id: str) -> set[str]:
        """Return all modules affected if module_id fails.

        Args:
            module_id: starting module ID (the one that failed)

        Returns:
            Set of all affected module IDs (excluding the starting module)
        """
        if self._graph is None or module_id not in self._graph:
            return set()

        visited: set[str] = set()
        queue: deque[str] = deque()

        queue.append(module_id)
        visited.add(module_id)

        while queue:
            current = queue.popleft()
            for predecessor in self._graph.predecessors(current):
                if predecessor not in visited:
                    visited.add(predecessor)
                    queue.append(predecessor)

        visited.discard(module_id)
        return visited

    def compute_impact_path(self, module_id: str) -> list[dict[str, Any]]:
        """Return impact propagation paths from module_id to all affected modules.

        Each path entry contains: from_module, to_module, path_nodes.

        Args:
            module_id: starting module ID (the one that failed)

        Returns:
            List of dicts with keys: from_module, to_module, path_nodes
        """
        if self._graph is None or module_id not in self._graph:
            return []

        affected = self.compute_impact_set(module_id)
        if not affected:
            return []

        paths: list[dict[str, Any]] = []
        seen_edges: set[tuple[str, str]] = set()
        for target in sorted(affected):
            # BFS to find shortest path from module_id to target (reverse direction)
            path = self._find_reverse_path(module_id, target)
            if path and len(path) >= 2:
                for i in range(len(path) - 1):
                    edge = (path[i], path[i + 1])
                    if edge not in seen_edges:
                        seen_edges.add(edge)
                        paths.append({
                            "from_module": path[i],
                            "to_module": path[i + 1],
                            "path_nodes": path,
                        })

        return paths

    def _find_reverse_path(self, start: str, end: str) -> list[str] | None:
        """Find shortest path from start to end following reverse edges.

        Args:
            start: starting module ID
            end: target module ID

        Returns:
            List of module IDs from start to end, or None if unreachable
        """
        if self._graph is None:
            return None

        visited: dict[str, str | None] = {start: None}
        queue: deque[str] = deque([start])

        while queue:
            current = queue.popleft()
            if current == end:
                # Reconstruct path
                path = []
                node = end
                while node is not None:
                    path.append(node)
                    node = visited[node]
                path.reverse()
                return path

            for predecessor in self._graph.predecessors(current):
                if predecessor not in visited:
                    visited[predecessor] = current
                    queue.append(predecessor)

        return None

    def compute_propagation_depth(self, module_id: str) -> int:
        """Compute maximum propagation depth from module_id to leaf nodes.

        Measures the longest chain of dependencies from the failed module
        to the furthest affected module.

        Args:
            module_id: starting module ID (the one that failed)

        Returns:
            Maximum depth (number of edges) from module_id to furthest affected module
        """
        if self._graph is None or module_id not in self._graph:
            return 0

        affected = self.compute_impact_set(module_id)
        if not affected:
            return 0

        max_depth = 0
        for target in affected:
            path = self._find_reverse_path(module_id, target)
            if path:
                max_depth = max(max_depth, len(path) - 1)

        return max_depth


class ImpactColorClassifier:
    """Classify modules by impact radius into color-coded risk levels."""

    # Default thresholds: green=0-1, yellow=2-3, red=4+
    DEFAULT_GREEN_MAX = 1
    DEFAULT_YELLOW_MAX = 3

    def __init__(
        self,
        green_max: int | None = None,
        yellow_max: int | None = None,
    ):
        """Initialize classifier with custom thresholds.

        Args:
            green_max: upper bound (inclusive) for green. Default 1.
            yellow_max: upper bound (inclusive) for yellow. Default 3.
        """
        self._green_max = green_max if green_max is not None else self.DEFAULT_GREEN_MAX
        self._yellow_max = yellow_max if yellow_max is not None else self.DEFAULT_YELLOW_MAX

    def classify_module(self, module_id: str, impact_radius: int) -> str:
        """Classify a single module by its impact radius.

        Args:
            module_id: module identifier (for error messages)
            impact_radius: computed impact radius

        Returns:
            'green', 'yellow', or 'red'
        """
        if impact_radius <= self._green_max:
            return "green"
        elif impact_radius <= self._yellow_max:
            return "yellow"
        else:
            return "red"

    def classify_all_modules(
        self,
        graph: Any,
        modules: list[Any],
    ) -> dict[str, dict[str, Any]]:
        """Classify all modules by impact radius.

        Args:
            graph: NetworkX DiGraph
            modules: list of ModuleInfo objects

        Returns:
            Dict keyed by module_id, each value has:
                impact_radius (int), color (str), module_info (ModuleInfo)
        """
        import networkx as nx

        engine = ImpactPropagationEngine()
        engine.set_graph(graph)

        result: dict[str, dict[str, Any]] = {}
        for mod in modules:
            radius = engine.compute_impact_radius(mod.id)
            color = self.classify_module(mod.id, radius)
            result[mod.id] = {
                "impact_radius": radius,
                "color": color,
                "module_info": mod,
            }
        return result

    def get_color_description(self, color: str) -> str:
        """Return business-language description of a color classification.

        Args:
            color: 'green', 'yellow', or 'red'

        Returns:
            Human-readable description
        """
        descriptions = {
            "green": "低风险 — 该模块故障影响范围有限，可灰度发布或独立上线",
            "yellow": "中风险 — 该模块故障会波及多个子系统，建议在业务低峰期上线",
            "red": "高风险 — 该模块故障将导致大面积业务中断，必须全量评估后上线",
        }
        return descriptions.get(color, "未知风险等级")


class GrayScaleBoundaryMarker:
    """Mark modules as CAN_GRAY / MUST_FULL / RISKY for upgrade decisions."""

    def __init__(self, green_max: int = 1, yellow_max: int = 3):
        """Initialize boundary marker with color thresholds.

        Args:
            green_max: upper bound (inclusive) for green/can-gray. Default 1.
            yellow_max: upper bound (inclusive) for yellow/risky. Default 3.
        """
        self._green_max = green_max
        self._yellow_max = yellow_max

    def mark_boundaries(
        self,
        graph: Any,
        modules: list[Any],
        classifications: dict[str, dict[str, Any]],
        config: dict[str, Any] | None = None,
    ) -> dict[str, str]:
        """Mark each module's gray-scale upgrade boundary decision.

        Args:
            graph: NetworkX DiGraph
            modules: list of ModuleInfo objects
            classifications: dict from ImpactColorClassifier.classify_all_modules
            config: optional config dict (currently unused, reserved for future thresholds)

        Returns:
            Dict keyed by module_id → one of CAN_GRAY / MUST_FULL / RISKY
        """
        result: dict[str, str] = {}
        for mod in modules:
            radius = 0
            if mod.id in classifications:
                radius = classifications[mod.id].get("impact_radius", 0)

            if radius <= self._green_max:
                result[mod.id] = "CAN_GRAY"
            elif radius <= self._yellow_max:
                result[mod.id] = "RISKY"
            else:
                result[mod.id] = "MUST_FULL"

        return result

    def get_upgrade_priority_score(
        self,
        module_id: str,
        impact_radius: int,
        downstream_count: int,
    ) -> float:
        """Compute upgrade priority score for a module.

        Lower score = higher upgrade priority (should be upgraded sooner).

        Score = impact_radius * 0.6 + downstream_count * 0.4.
        Modules with low impact radius and few downstream dependents are
        upgraded first to minimise blast radius.

        Args:
            module_id: module identifier (for reference)
            impact_radius: how many modules would be affected if this module fails
            downstream_count: number of direct downstream dependencies

        Returns:
            Priority score (float, lower = higher priority)
        """
        return impact_radius * 0.6 + downstream_count * 0.4


class SandboxStateMachine:
    """Sandbox state machine for simulating multi-module failure sequences."""

    def __init__(self, graph, initial_state=None):
        """Initialize sandbox state machine.

        Args:
            graph: NetworkX DiGraph representing module dependencies
            initial_state: optional dict mapping module_id -> True (failed)
        """
        self._graph = graph
        self._failed_modules: set[str] = set(initial_state.keys()) if initial_state else set()
        self._history: list[set[str]] = []

    def apply_module_failure(self, module_id: str):
        """Mark module_id as failed in current state.

        Args:
            module_id: ID of the module to mark as failed
        """
        if module_id not in self._graph:
            return
        self._history.append(set(self._failed_modules))
        self._failed_modules.add(module_id)

    def revert_module_failure(self, module_id: str):
        """Undo a module failure, restoring to state before last failure.

        Args:
            module_id: ID of the module to restore
        """
        if module_id not in self._failed_modules:
            return
        if self._history:
            self._failed_modules = self._history.pop()
        else:
            self._failed_modules.discard(module_id)

    def get_current_state(self) -> dict[str, bool]:
        """Return current failure state snapshot.

        Returns:
            Dict mapping module_id -> True for failed modules
        """
        return {mid: True for mid in self._failed_modules}

    def get_affected_modules(self) -> set[str]:
        """Get all modules affected by current failures.

        A module is affected if it is downstream from any failed module.
        Uses reverse BFS to find all upstream modules that depend on failed ones.

        Returns:
            Set of affected module IDs (excluding the failed modules themselves)
        """
        affected: set[str] = set()
        engine = ImpactPropagationEngine()
        engine.set_graph(self._graph)
        for failed_id in self._failed_modules:
            affected.update(engine.compute_impact_set(failed_id))
        return affected


class HeatmapGenerator:
    """Generate self-contained HTML heatmap for HIS module impact visualization."""

    def __init__(self, green_max: int = 1, yellow_max: int = 3):
        """Initialize generator with color thresholds.

        Args:
            green_max: upper bound (inclusive) for green. Default 1.
            yellow_max: upper bound (inclusive) for yellow. Default 3.
        """
        self._green_max = green_max
        self._yellow_max = yellow_max

    def classify_radius(self, radius: int) -> str:
        """Classify radius into color name.

        Args:
            radius: impact radius value

        Returns:
            'green', 'yellow', or 'red'
        """
        if radius <= self._green_max:
            return "green"
        elif radius <= self._yellow_max:
            return "yellow"
        else:
            return "red"

    def render_color_bar(self, radius: int) -> str:
        """Generate HTML color bar for given impact radius.

        Args:
            radius: impact radius value

        Returns:
            HTML string for a colored bar indicating risk level
        """
        color = self.classify_radius(radius)
        color_map = {
            "green": "#22c55e",
            "yellow": "#eab308",
            "red": "#ef4444",
        }
        bg_color = color_map.get(color, "#9ca3af")
        width_pct = min(radius * 10, 100) if radius > 0 else 5

        return (
            f'<div class="color-bar-container">'
            f'<div class="color-bar" style="width:{width_pct}%;background-color:{bg_color};"></div>'
            f'</div>'
        )

    def _render_row(
        self,
        module_id: str,
        module_name: str,
        category: str,
        radius: int,
        color: str,
        suggestion: str,
    ) -> str:
        """Render a single table row for one module.

        Args:
            module_id: module identifier
            module_name: display name
            category: module category
            radius: impact radius
            color: risk color name
            suggestion: upgrade suggestion text

        Returns:
            HTML table row string
        """
        color_bar_html = self.render_color_bar(radius)
        color_map = {
            "green": "#22c55e",
            "yellow": "#eab308",
            "red": "#ef4444",
        }
        row_color = color_map.get(color, "#9ca3af")

        return (
            f'<tr class="heatmap-row">'
            f'<td class="module-id">{module_id}</td>'
            f'<td class="module-name">{module_name}</td>'
            f'<td class="module-category">{category}</td>'
            f'<td class="impact-radius">{radius}</td>'
            f'<td class="color-indicator"><span class="color-dot" style="background-color:{row_color};"></span></td>'
            f'<td class="color-bar-cell">{color_bar_html}</td>'
            f'<td class="suggestion">{suggestion}</td>'
            f'</tr>'
        )

    def _build_html_header(self) -> str:
        """Build HTML head with embedded CSS."""
        return """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>HIS模块影响热力图</title>
<style>
* { box-sizing: border-box; margin: 0; padding: 0; }
body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; background: #f8fafc; padding: 20px; }
h1 { color: #1e293b; margin-bottom: 20px; font-size: 1.5rem; }
.heatmap-container { background: white; border-radius: 8px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); overflow: hidden; }
table { width: 100%; border-collapse: collapse; }
thead { background: #f1f5f9; }
th { padding: 12px 8px; text-align: left; font-size: 0.875rem; color: #475569; font-weight: 600; border-bottom: 2px solid #e2e8f0; }
td { padding: 10px 8px; font-size: 0.875rem; color: #334155; border-bottom: 1px solid #f1f5f9; }
.heatmap-row:hover { background: #f8fafc; }
.module-id { font-family: monospace; color: #64748b; }
.module-name { font-weight: 500; }
.module-category { color: #64748b; font-size: 0.8rem; }
.impact-radius { font-weight: 700; text-align: center; }
.color-indicator { width: 20px; }
.color-dot { display: inline-block; width: 12px; height: 12px; border-radius: 50%; }
.color-bar-cell { width: 120px; }
.color-bar-container { width: 100%; height: 20px; background: #e2e8f0; border-radius: 4px; overflow: hidden; }
.color-bar { height: 100%; border-radius: 4px; transition: width 0.3s ease; }
.suggestion { font-size: 0.8rem; color: #475569; max-width: 300px; }
.legend { display: flex; gap: 20px; margin-top: 16px; padding: 12px; background: #f8fafc; border-radius: 6px; }
.legend-item { display: flex; align-items: center; gap: 6px; font-size: 0.8rem; color: #475569; }
.legend-dot { width: 12px; height: 12px; border-radius: 50%; }
.legend-bar { width: 40px; height: 12px; border-radius: 3px; }
</style>
</head>
"""

    def _build_html_body(self, rows_html: str) -> str:
        """Build HTML body with table."""
        legend = """<div class="legend">
<div class="legend-item"><span class="legend-dot" style="background-color:#22c55e;"></span>绿色-低风险 (影响0-1个模块)</div>
<div class="legend-item"><span class="legend-dot" style="background-color:#eab308;"></span>黄色-中风险 (影响2-3个模块)</div>
<div class="legend-item"><span class="legend-dot" style="background-color:#ef4444;"></span>红色-高风险 (影响4+个模块)</div>
</div>"""
        return f"""<body>
<h1>HIS模块升级影响热力图</h1>
<div class="heatmap-container">
<table>
<thead>
<tr>
<th>模块ID</th>
<th>模块名称</th>
<th>类别</th>
<th>影响半径</th>
<th>颜色</th>
<th>影响范围</th>
<th>上线建议</th>
</tr>
</thead>
<tbody>
{rows_html}
</tbody>
</table>
</div>
{legend}
</body>
"""

    def _build_html_footer(self) -> str:
        """Build HTML closing tags."""
        return """</html>"""

    def generate_heatmap_html(
        self,
        modules: list,
        classifications: dict[str, dict],
    ) -> str:
        """Generate self-contained HTML heatmap from modules and classifications.

        Args:
            modules: list of ModuleInfo objects
            classifications: dict keyed by module_id, each value has:
                impact_radius (int), color (str), module_info (ModuleInfo)

        Returns:
            Complete self-contained HTML string
        """
        classifier = ImpactColorClassifier()
        rows = []

        for mod in modules:
            if mod.id not in classifications:
                continue
            cls = classifications[mod.id]
            radius = cls.get("impact_radius", 0)
            color = cls.get("color", "green")
            color_bar = self.render_color_bar(radius)
            suggestion = classifier.get_color_description(color)

            rows.append(self._render_row(
                module_id=mod.id,
                module_name=mod.name,
                category=mod.category,
                radius=radius,
                color=color,
                suggestion=suggestion,
            ))

        rows_html = "\n".join(rows)

        html_parts = [
            self._build_html_header(),
            self._build_html_body(rows_html),
            self._build_html_footer(),
        ]
        return "".join(html_parts)