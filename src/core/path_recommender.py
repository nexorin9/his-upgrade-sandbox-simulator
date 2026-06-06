"""M3: Path recommender — compute safe upgrade order for HIS modules."""

from __future__ import annotations

import json
from collections import deque
from typing import Any


class TopologicalPathCalculator:
    """Topological path calculator for HIS module dependency graphs."""

    def get_topological_order(self, graph: Any) -> list[str]:
        """Kahn's algorithm topological sort.

        Returns nodes in order such that every edge goes from earlier to later —
        i.e., dependencies come before dependents.

        Args:
            graph: NetworkX DiGraph

        Returns:
            List of module IDs in topological order
        """
        if graph is None:
            return []

        in_degree = {n: graph.in_degree(n) for n in graph.nodes()}
        queue: deque[str] = deque([n for n, d in in_degree.items() if d == 0])
        result: list[str] = []

        while queue:
            node = queue.popleft()
            result.append(node)
            for successor in graph.successors(node):
                in_degree[successor] -= 1
                if in_degree[successor] == 0:
                    queue.append(successor)

        if len(result) != len(graph.nodes()):
            return []  # cycle detected

        return result

    def get_reverse_topological_order(self, graph: Any) -> list[str]:
        """Reverse topological order — dependents before dependencies.

        Modules that are depended upon are placed later so they get upgraded
        first (i.e. reverse of get_topological_order).

        Args:
            graph: NetworkX DiGraph

        Returns:
            List of module IDs in reverse topological order
        """
        return list(reversed(self.get_topological_order(graph)))

    def get_minimal_critical_path(self, graph: Any, target_module: str) -> list[str]:
        """Find shortest dependency chain from any entry point to target_module.

        Uses BFS to find the path with fewest hops from an independent module
        (in-degree 0) to the target.

        Args:
            graph: NetworkX DiGraph
            target_module: destination module ID

        Returns:
            List of module IDs from entry to target_module (inclusive),
            or empty list if target not in graph or no path exists
        """
        if graph is None or target_module not in graph:
            return []

        # BFS from independent modules toward target
        entry_points = [n for n in graph.nodes() if graph.in_degree(n) == 0]
        if not entry_points:
            entry_points = list(graph.nodes())

        predecessors: dict[str, str | None] = {n: None for n in graph.nodes()}
        visited: set[str] = set()

        queue: deque[str] = deque(entry_points)
        for n in entry_points:
            visited.add(n)

        while queue:
            current = queue.popleft()
            if current == target_module:
                break
            for successor in graph.successors(current):
                if successor not in visited:
                    visited.add(successor)
                    predecessors[successor] = current
                    queue.append(successor)

        if predecessors[target_module] is None and target_module not in entry_points:
            return []

        # Reconstruct path
        path: list[str] = []
        node: str | None = target_module
        while node is not None:
            path.append(node)
            node = predecessors[node]
        path.reverse()
        return path

    def detect_independent_modules(self, graph: Any) -> list[str]:
        """Find modules with no upstream dependencies (in-degree 0).

        These modules can be upgraded in parallel since nothing depends on them
        being upgraded first.

        Args:
            graph: NetworkX DiGraph

        Returns:
            List of module IDs with no upstream dependencies
        """
        if graph is None:
            return []
        return [n for n in graph.nodes() if graph.in_degree(n) == 0]


class PathRecommender:
    """Recommend minimal-risk upgrade order for HIS modules based on impact analysis."""

    def __init__(self):
        self._graph = None
        self._classifications: dict[str, dict[str, Any]] = {}
        self._modules: list[Any] = []

    def set_context(
        self,
        graph: Any,
        modules: list[Any],
        classifications: dict[str, dict[str, Any]],
    ) -> "PathRecommender":
        """Set analysis context.

        Args:
            graph: NetworkX DiGraph
            modules: list of ModuleInfo objects
            classifications: dict from ImpactColorClassifier.classify_all_modules

        Returns:
            self for chaining
        """
        self._graph = graph
        self._modules = modules
        self._classifications = classifications
        return self

    def get_module_priority(self, module_id: str) -> float:
        """Compute comprehensive priority score for a module.

        Lower score = higher upgrade priority (should be upgraded sooner).
        Score = impact_radius * 0.6 + downstream_count * 0.4.
        Modules with low impact radius and few downstream dependents are
        upgraded first to minimise blast radius.

        Args:
            module_id: module identifier

        Returns:
            Priority score (float, lower = higher priority)
        """
        radius = 0
        if module_id in self._classifications:
            radius = self._classifications[module_id].get("impact_radius", 0)

        downstream_count = 0
        if self._graph is not None and module_id in self._graph:
            downstream_count = self._graph.out_degree(module_id)

        return radius * 0.6 + downstream_count * 0.4

    def compute_safe_upgrade_order(
        self,
        graph: Any | None = None,
        modules: list[Any] | None = None,
        classifications: dict[str, dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        """Compute safe upgrade order — minimal-risk module switchover sequence.

        Algorithm:
          1. Compute priority score for each module
          2. Apply topological constraint: modules that are depended upon must be
             upgraded BEFORE their dependents (reverse topological order)
          3. Within each dependency tier, sort by priority score (lower = earlier)

        Args:
            graph: NetworkX DiGraph (uses self._graph if None)
            modules: list of ModuleInfo (uses self._modules if None)
            classifications: dict from ImpactColorClassifier (uses self._classifications if None)

        Returns:
            List of dicts, each with keys: module_id, name, priority_score,
            impact_radius, color, can_gray, reason
        """
        g = graph if graph is not None else self._graph
        mods = modules if modules is not None else self._modules
        clsf = classifications if classifications is not None else self._classifications

        if g is None or not mods:
            return []

        # Compute priority scores for all modules
        priority_map: dict[str, float] = {}
        for mod in mods:
            priority_map[mod.id] = self.get_module_priority(mod.id)

        # Topological sort — Kahn's algorithm
        in_degree = {n: g.in_degree(n) for n in g.nodes()}
        queue: list[str] = [n for n, d in in_degree.items() if d == 0]
        tiers: list[set[str]] = []

        while queue:
            tier: set[str] = set(queue)
            tiers.append(tier)
            new_queue: list[str] = []
            for node in queue:
                for successor in g.successors(node):
                    in_degree[successor] -= 1
                    if in_degree[successor] == 0:
                        new_queue.append(successor)
            queue = new_queue

        # Build ordered list: reverse topological order (modules with no dependents first)
        # Within each tier, sort by priority score ascending
        ordered: list[dict[str, Any]] = []

        for tier in reversed(tiers):
            tier_list = sorted(tier, key=lambda mid: priority_map.get(mid, 999.0))
            for mid in tier_list:
                radius = 0
                color = "unknown"
                if mid in clsf:
                    radius = clsf[mid].get("impact_radius", 0)
                    color = clsf[mid].get("color", "unknown")

                can_gray = "CAN_GRAY" if radius <= 1 else ("RISKY" if radius <= 3 else "MUST_FULL")
                reason = self._get_upgrade_reason(mid, radius, color, g)

                ordered.append({
                    "module_id": mid,
                    "name": next((m.name for m in mods if m.id == mid), mid),
                    "priority_score": round(priority_map.get(mid, 0.0), 3),
                    "impact_radius": radius,
                    "color": color,
                    "can_gray": can_gray,
                    "reason": reason,
                })

        return ordered

    def _get_upgrade_reason(
        self,
        module_id: str,
        impact_radius: int,
        color: str,
        graph: Any,
    ) -> str:
        """Generate human-readable upgrade reason for a module.

        Args:
            module_id: module identifier
            impact_radius: computed impact radius
            color: risk color
            graph: NetworkX DiGraph

        Returns:
            Chinese-language reason string
        """
        upstream_count = 0
        downstream_count = 0
        if graph is not None and module_id in graph:
            upstream_count = graph.in_degree(module_id)
            downstream_count = graph.out_degree(module_id)

        if color == "green":
            return (
                f"低风险模块，影响半径{impact_radius}，无或极少下游依赖，可优先灰度上线。"
                f"（上游依赖{upstream_count}个，下游{downstream_count}个）"
            )
        elif color == "yellow":
            return (
                f"中风险模块，影响半径{impact_radius}，建议在业务低峰期上线，"
                f"提前通知下游科室做好准备。（上游依赖{upstream_count}个，下游{downstream_count}个）"
            )
        else:
            return (
                f"高风险模块，影响半径{impact_radius}，必须完成全量评估后方可上线，"
                f"建议组织多部门会签。（上游依赖{upstream_count}个，下游{downstream_count}个）"
            )

    def format_recommendation_result(
        self,
        recommended_order: list[dict[str, Any]],
        modules: list[Any],
        classifications: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        """Format recommendation result into a structured dict.

        Args:
            recommended_order: list from compute_safe_upgrade_order
            modules: list of ModuleInfo objects
            classifications: dict from ImpactColorClassifier.classify_all_modules

        Returns:
            Dict with keys: sequence (list), summary (dict), generated_at (str)
        """
        sequence: list[dict[str, Any]] = []
        for rank, entry in enumerate(recommended_order, start=1):
            module_id = entry["module_id"]
            cls = classifications.get(module_id, {})
            sequence.append({
                "rank": rank,
                "module_id": module_id,
                "name": entry.get("name", module_id),
                "score": entry.get("priority_score", 0.0),
                "reason": entry.get("reason", ""),
                "can_gray": entry.get("can_gray", "RISKY"),
                "impact_radius": entry.get("impact_radius", 0),
                "color": entry.get("color", "unknown"),
                "upstream_count": entry.get("upstream_count", 0),
                "downstream_count": entry.get("downstream_count", 0),
            })

        total = len(recommended_order)
        green_count = sum(1 for e in recommended_order if e.get("color") == "green")
        yellow_count = sum(1 for e in recommended_order if e.get("color") == "yellow")
        red_count = sum(1 for e in recommended_order if e.get("color") == "red")

        summary: dict[str, Any] = {
            "total_modules": total,
            "green_count": green_count,
            "yellow_count": yellow_count,
            "red_count": red_count,
            "can_gray_count": sum(1 for e in recommended_order if e.get("can_gray") == "CAN_GRAY"),
            "risky_count": sum(1 for e in recommended_order if e.get("can_gray") == "RISKY"),
            "must_full_count": sum(1 for e in recommended_order if e.get("can_gray") == "MUST_FULL"),
        }

        from datetime import datetime, timezone
        generated_at = datetime.now(timezone.utc).isoformat()

        return {
            "sequence": sequence,
            "summary": summary,
            "generated_at": generated_at,
        }

    def get_path_explanation(self, module_id: str, reason: str) -> str:
        """Generate natural-language explanation for a module's upgrade path.

        Args:
            module_id: module identifier
            reason: existing reason string from _get_upgrade_reason

        Returns:
            Chinese-language explanation string
        """
        if not reason:
            return f"模块{module_id}，暂无足够数据生成解释，建议人工评估后决定上线顺序。"

        return f"【{module_id}】{reason}。综合考虑影响半径与依赖关系，建议优先处理低风险模块，逐步推进至高风险模块，以确保业务连续性。"

    def export_to_json(self, result: dict[str, Any]) -> str:
        """Export recommendation result to formatted JSON string.

        Args:
            result: dict from format_recommendation_result

        Returns:
            JSON string with indent=2
        """
        return json.dumps(result, ensure_ascii=False, indent=2)