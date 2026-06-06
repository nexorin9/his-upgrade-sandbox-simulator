"""Tests for M3 path recommender."""

import json
import pytest
import networkx as nx

from src.core.graph_builder import (
    HisDiGraphBuilder,
    ModuleInfo,
    DependencyEdge,
    generate_default_graph,
)
from src.core.propagation_engine import ImpactColorClassifier
from src.core.path_recommender import PathRecommender, TopologicalPathCalculator


class TestPathRecommender:
    """Test PathRecommender compute_safe_upgrade_order."""

    @pytest.fixture
    def linear_chain_graph(self):
        """A -> B -> C -> D linear chain: each depends on the previous."""
        modules = [
            ModuleInfo(id="A", name="模块A", category="test"),
            ModuleInfo(id="B", name="模块B", category="test"),
            ModuleInfo(id="C", name="模块C", category="test"),
            ModuleInfo(id="D", name="模块D", category="test"),
        ]
        dependencies = [
            DependencyEdge(from_module_id="A", to_module_id="B"),
            DependencyEdge(from_module_id="B", to_module_id="C"),
            DependencyEdge(from_module_id="C", to_module_id="D"),
        ]
        builder = HisDiGraphBuilder()
        graph = builder.build_graph(modules, dependencies).graph
        return graph, modules

    @pytest.fixture
    def star_graph(self):
        """Central hub with multiple leaves: hub depends on leaf1/leaf2/leaf3."""
        modules = [
            ModuleInfo(id="hub", name="Hub", category="test"),
            ModuleInfo(id="leaf1", name="Leaf1", category="test"),
            ModuleInfo(id="leaf2", name="Leaf2", category="test"),
            ModuleInfo(id="leaf3", name="Leaf3", category="test"),
        ]
        dependencies = [
            DependencyEdge(from_module_id="hub", to_module_id="leaf1"),
            DependencyEdge(from_module_id="hub", to_module_id="leaf2"),
            DependencyEdge(from_module_id="hub", to_module_id="leaf3"),
        ]
        builder = HisDiGraphBuilder()
        graph = builder.build_graph(modules, dependencies).graph
        return graph, modules

    @pytest.fixture
    def default_graph_setup(self):
        """Full default HIS graph with 14 modules."""
        modules, dependencies = generate_default_graph()
        builder = HisDiGraphBuilder()
        graph = builder.build_graph(modules, dependencies).graph

        classifier = ImpactColorClassifier()
        classifications = classifier.classify_all_modules(graph, modules)
        return graph, modules, classifications

    def test_compute_safe_upgrade_order_linear_chain(self, linear_chain_graph):
        """In a linear chain A->B->C->D, D should be upgraded first (no dependents)."""
        graph, modules = linear_chain_graph
        recommender = PathRecommender()
        recommender.set_context(graph, modules, {})

        order = recommender.compute_safe_upgrade_order()

        assert len(order) == 4
        # D (no dependents) should come before C, B, A
        d_pos = next(i for i, e in enumerate(order) if e["module_id"] == "D")
        c_pos = next(i for i, e in enumerate(order) if e["module_id"] == "C")
        assert d_pos < c_pos, "D should be upgraded before C"

    def test_compute_safe_upgrade_order_star_graph(self, star_graph):
        """In hub depends on leaf1/leaf2/leaf3, leaves upgraded first, hub last."""
        graph, modules = star_graph
        recommender = PathRecommender()
        recommender.set_context(graph, modules, {})

        order = recommender.compute_safe_upgrade_order()

        hub_pos = next(i for i, e in enumerate(order) if e["module_id"] == "hub")
        leaf_pos = next(i for i, e in enumerate(order) if e["module_id"] == "leaf1")
        assert hub_pos > leaf_pos, "Hub (dependent) should be upgraded after leaf1 (dependency)"

    def test_compute_safe_upgrade_order_all_modules_accounted(self, default_graph_setup):
        """All modules from the default graph appear exactly once in the order."""
        graph, modules, classifications = default_graph_setup
        recommender = PathRecommender()
        recommender.set_context(graph, modules, classifications)

        order = recommender.compute_safe_upgrade_order()
        module_ids = [e["module_id"] for e in order]

        assert len(order) == len(modules), "Every module must appear exactly once"
        assert sorted(module_ids) == sorted(m.id for m in modules)

    def test_compute_safe_upgrade_order_has_required_keys(self, default_graph_setup):
        """Each result entry has all required keys."""
        graph, modules, classifications = default_graph_setup
        recommender = PathRecommender()
        recommender.set_context(graph, modules, classifications)

        order = recommender.compute_safe_upgrade_order()

        for entry in order:
            assert "module_id" in entry
            assert "name" in entry
            assert "priority_score" in entry
            assert "impact_radius" in entry
            assert "color" in entry
            assert "can_gray" in entry
            assert "reason" in entry

    def test_compute_safe_upgrade_order_can_gray_values(self, default_graph_setup):
        """can_gray is CAN_GRAY for radius<=1, RISKY for 2-3, MUST_FULL for 4+."""
        graph, modules, classifications = default_graph_setup
        recommender = PathRecommender()
        recommender.set_context(graph, modules, classifications)

        order = recommender.compute_safe_upgrade_order()

        for entry in order:
            radius = entry["impact_radius"]
            can_gray = entry["can_gray"]
            if radius <= 1:
                assert can_gray == "CAN_GRAY"
            elif radius <= 3:
                assert can_gray == "RISKY"
            else:
                assert can_gray == "MUST_FULL"

    def test_compute_safe_upgrade_order_respects_topological_constraint(self, star_graph):
        """No module appears after any of its dependencies (dependents must follow)."""
        graph, modules = star_graph
        recommender = PathRecommender()
        recommender.set_context(graph, modules, {})

        order = recommender.compute_safe_upgrade_order()
        module_ids = [e["module_id"] for e in order]

        for i, mid in enumerate(module_ids):
            for succ in graph.successors(mid):
                if succ in module_ids:
                    succ_pos = module_ids.index(succ)
                    assert i > succ_pos, f"{mid} (dependent) must appear after {succ} (dependency)"

    def test_get_module_priority_returns_float(self, default_graph_setup):
        """get_module_priority returns a numeric score."""
        graph, modules, classifications = default_graph_setup
        recommender = PathRecommender()
        recommender.set_context(graph, modules, classifications)

        score = recommender.get_module_priority(modules[0].id)
        assert isinstance(score, (int, float))
        assert score >= 0.0

    def test_get_module_priority_lower_for_smaller_impact(self, default_graph_setup):
        """Modules with smaller impact radius get lower (better) priority scores."""
        graph, modules, classifications = default_graph_setup
        recommender = PathRecommender()
        recommender.set_context(graph, modules, classifications)

        scores = {m.id: recommender.get_module_priority(m.id) for m in modules}
        radius_scores = {
            mid: classifications[mid]["impact_radius"]
            for mid in classifications
        }

        # High-impact modules should not score better than low-impact ones
        high_impact_modules = [mid for mid, r in radius_scores.items() if r >= 4]
        low_impact_modules = [mid for mid, r in radius_scores.items() if r <= 1]

        if high_impact_modules and low_impact_modules:
            avg_high = sum(scores[m] for m in high_impact_modules) / len(high_impact_modules)
            avg_low = sum(scores[m] for m in low_impact_modules) / len(low_impact_modules)
            assert avg_low <= avg_high, "Low-impact modules should have equal or better priority"

    def test_compute_safe_upgrade_order_with_empty_classifications(self, linear_chain_graph):
        """Works even when classifications is empty (all default to green/radius=0)."""
        graph, modules = linear_chain_graph
        recommender = PathRecommender()
        recommender.set_context(graph, modules, {})

        order = recommender.compute_safe_upgrade_order()
        assert len(order) == 4
        for entry in order:
            assert entry["impact_radius"] == 0
            assert entry["color"] == "unknown"

    def test_compute_safe_upgrade_order_with_none_context(self):
        """Returns empty list when called with no graph/modules."""
        recommender = PathRecommender()
        order = recommender.compute_safe_upgrade_order()
        assert order == []

    def test_safe_upgrade_order_no_cycle_in_dependency_order(self, default_graph_setup):
        """Verify dependents appear after their dependencies."""
        graph, modules, classifications = default_graph_setup
        recommender = PathRecommender()
        recommender.set_context(graph, modules, classifications)

        order = recommender.compute_safe_upgrade_order()
        module_ids = [e["module_id"] for e in order]

        for mid in module_ids:
            for succ in graph.successors(mid):
                if succ in module_ids:
                    mid_pos = module_ids.index(mid)
                    succ_pos = module_ids.index(succ)
                    assert mid_pos > succ_pos, f"{mid} (dependent) must appear after {succ} (dependency)"

    def test_format_recommendation_result_has_required_keys(self, default_graph_setup):
        """format_recommendation_result returns dict with sequence, summary, generated_at."""
        graph, modules, classifications = default_graph_setup
        recommender = PathRecommender()
        recommender.set_context(graph, modules, classifications)

        order = recommender.compute_safe_upgrade_order()
        result = recommender.format_recommendation_result(order, modules, classifications)

        assert "sequence" in result
        assert "summary" in result
        assert "generated_at" in result
        assert isinstance(result["sequence"], list)
        assert isinstance(result["summary"], dict)

    def test_format_recommendation_result_sequence_ranks(self, default_graph_setup):
        """Sequence entries contain rank, module_id, score, reason, can_gray."""
        graph, modules, classifications = default_graph_setup
        recommender = PathRecommender()
        recommender.set_context(graph, modules, classifications)

        order = recommender.compute_safe_upgrade_order()
        result = recommender.format_recommendation_result(order, modules, classifications)

        for rank, entry in enumerate(result["sequence"], start=1):
            assert entry["rank"] == rank
            assert "module_id" in entry
            assert "name" in entry
            assert "score" in entry
            assert "reason" in entry
            assert "can_gray" in entry
            assert "impact_radius" in entry
            assert "color" in entry

    def test_format_recommendation_result_summary_counts(self, default_graph_setup):
        """Summary contains green/yellow/red counts and can_gray breakdown."""
        graph, modules, classifications = default_graph_setup
        recommender = PathRecommender()
        recommender.set_context(graph, modules, classifications)

        order = recommender.compute_safe_upgrade_order()
        result = recommender.format_recommendation_result(order, modules, classifications)
        summary = result["summary"]

        assert "total_modules" in summary
        assert "green_count" in summary
        assert "yellow_count" in summary
        assert "red_count" in summary
        assert "can_gray_count" in summary
        assert "risky_count" in summary
        assert "must_full_count" in summary
        assert summary["total_modules"] == len(modules)
        assert summary["green_count"] + summary["yellow_count"] + summary["red_count"] == summary["total_modules"]

    def test_get_path_explanation_returns_string(self, default_graph_setup):
        """get_path_explanation returns a non-empty string."""
        graph, modules, classifications = default_graph_setup
        recommender = PathRecommender()
        recommender.set_context(graph, modules, classifications)

        order = recommender.compute_safe_upgrade_order()
        reason = order[0]["reason"] if order else ""
        module_id = order[0]["module_id"] if order else "test"

        explanation = recommender.get_path_explanation(module_id, reason)

        assert isinstance(explanation, str)
        assert len(explanation) > 0
        assert module_id in explanation

    def test_get_path_explanation_with_empty_reason(self, default_graph_setup):
        """get_path_explanation handles empty reason gracefully."""
        graph, modules, classifications = default_graph_setup
        recommender = PathRecommender()

        explanation = recommender.get_path_explanation("挂号", "")

        assert isinstance(explanation, str)
        assert len(explanation) > 0
        assert "挂号" in explanation

    def test_export_to_json_returns_valid_json(self, default_graph_setup):
        """export_to_json returns a valid JSON string."""
        graph, modules, classifications = default_graph_setup
        recommender = PathRecommender()
        recommender.set_context(graph, modules, classifications)

        order = recommender.compute_safe_upgrade_order()
        result = recommender.format_recommendation_result(order, modules, classifications)
        json_str = recommender.export_to_json(result)

        assert isinstance(json_str, str)
        parsed = json.loads(json_str)
        assert parsed == result

    def test_export_to_json_contains_chinese_characters(self, default_graph_setup):
        """export_to_json preserves Chinese characters in output."""
        graph, modules, classifications = default_graph_setup
        recommender = PathRecommender()
        recommender.set_context(graph, modules, classifications)

        order = recommender.compute_safe_upgrade_order()
        result = recommender.format_recommendation_result(order, modules, classifications)
        json_str = recommender.export_to_json(result)

        assert "模块" in json_str or "影响" in json_str or "风险" in json_str


class TestTopologicalPathCalculator:
    """Tests for TopologicalPathCalculator."""

    @pytest.fixture
    def linear_chain_graph(self):
        """A -> B -> C -> D linear chain."""
        modules = [
            ModuleInfo(id="A", name="模块A", category="test"),
            ModuleInfo(id="B", name="模块B", category="test"),
            ModuleInfo(id="C", name="模块C", category="test"),
            ModuleInfo(id="D", name="模块D", category="test"),
        ]
        dependencies = [
            DependencyEdge(from_module_id="A", to_module_id="B"),
            DependencyEdge(from_module_id="B", to_module_id="C"),
            DependencyEdge(from_module_id="C", to_module_id="D"),
        ]
        builder = HisDiGraphBuilder()
        graph = builder.build_graph(modules, dependencies).graph
        return graph, modules

    @pytest.fixture
    def diamond_graph(self):
        """A -> B, A -> C, B -> D, C -> D (diamond)."""
        modules = [
            ModuleInfo(id="A", name="模块A", category="test"),
            ModuleInfo(id="B", name="模块B", category="test"),
            ModuleInfo(id="C", name="模块C", category="test"),
            ModuleInfo(id="D", name="模块D", category="test"),
        ]
        dependencies = [
            DependencyEdge(from_module_id="A", to_module_id="B"),
            DependencyEdge(from_module_id="A", to_module_id="C"),
            DependencyEdge(from_module_id="B", to_module_id="D"),
            DependencyEdge(from_module_id="C", to_module_id="D"),
        ]
        builder = HisDiGraphBuilder()
        graph = builder.build_graph(modules, dependencies).graph
        return graph, modules

    @pytest.fixture
    def default_graph_setup(self):
        """Full default HIS graph."""
        modules, dependencies = generate_default_graph()
        builder = HisDiGraphBuilder()
        graph = builder.build_graph(modules, dependencies).graph
        return graph, modules

    def test_get_topological_order_linear_chain(self, linear_chain_graph):
        """Topological order places A before B, B before C, C before D."""
        graph, modules = linear_chain_graph
        calc = TopologicalPathCalculator()
        order = calc.get_topological_order(graph)

        assert len(order) == 4
        a_pos = order.index("A")
        b_pos = order.index("B")
        c_pos = order.index("C")
        d_pos = order.index("D")
        assert a_pos < b_pos < c_pos < d_pos, "A must appear before B before C before D"

    def test_get_topological_order_diamond(self, diamond_graph):
        """In diamond A->B->D and A->C->D, A must appear before B and C; D last."""
        graph, modules = diamond_graph
        calc = TopologicalPathCalculator()
        order = calc.get_topological_order(graph)

        assert len(order) == 4
        assert order.index("A") < order.index("B")
        assert order.index("A") < order.index("C")
        assert order.index("B") < order.index("D")
        assert order.index("C") < order.index("D")

    def test_get_topological_order_with_cycle_returns_empty(self):
        """A graph with a cycle returns empty list (cycle detected)."""
        modules = [
            ModuleInfo(id="X", name="模块X", category="test"),
            ModuleInfo(id="Y", name="模块Y", category="test"),
        ]
        dependencies = [
            DependencyEdge(from_module_id="X", to_module_id="Y"),
            DependencyEdge(from_module_id="Y", to_module_id="X"),
        ]
        builder = HisDiGraphBuilder()
        graph = builder.build_graph(modules, dependencies).graph
        calc = TopologicalPathCalculator()
        order = calc.get_topological_order(graph)
        assert order == [], "Cycle must result in empty list"

    def test_get_topological_order_none_graph(self):
        """None graph returns empty list."""
        calc = TopologicalPathCalculator()
        assert calc.get_topological_order(None) == []

    def test_get_reverse_topological_order_linear(self, linear_chain_graph):
        """Reverse order places D before C, C before B, B before A."""
        graph, modules = linear_chain_graph
        calc = TopologicalPathCalculator()
        order = calc.get_reverse_topological_order(graph)

        assert len(order) == 4
        d_pos = order.index("D")
        c_pos = order.index("C")
        b_pos = order.index("B")
        a_pos = order.index("A")
        assert d_pos < c_pos < b_pos < a_pos, "D should be first (can be upgraded first)"

    def test_get_reverse_topological_order_diamond(self, diamond_graph):
        """Reverse order in diamond places D first."""
        graph, modules = diamond_graph
        calc = TopologicalPathCalculator()
        order = calc.get_reverse_topological_order(graph)

        assert order[0] == "D", "D (depended upon by both) should be first in reverse order"

    def test_get_minimal_critical_path_linear_chain(self, linear_chain_graph):
        """Shortest path from A to D is A->B->C->D."""
        graph, modules = linear_chain_graph
        calc = TopologicalPathCalculator()
        path = calc.get_minimal_critical_path(graph, "D")

        assert path == ["A", "B", "C", "D"], "BFS path from entry to D"

    def test_get_minimal_critical_path_diamond(self, diamond_graph):
        """Shortest path from A to D can be A->B->D or A->C->D."""
        graph, modules = diamond_graph
        calc = TopologicalPathCalculator()
        path = calc.get_minimal_critical_path(graph, "D")

        assert path[0] == "A"
        assert path[-1] == "D"
        assert len(path) == 3, "Shortest path has 3 hops"

    def test_get_minimal_critical_path_target_not_in_graph(self, linear_chain_graph):
        """Target not in graph returns empty list."""
        graph, modules = linear_chain_graph
        calc = TopologicalPathCalculator()
        path = calc.get_minimal_critical_path(graph, "nonexistent")
        assert path == []

    def test_get_minimal_critical_path_none_graph(self, linear_chain_graph):
        """None graph returns empty list."""
        calc = TopologicalPathCalculator()
        path = calc.get_minimal_critical_path(None, "D")
        assert path == []

    def test_detect_independent_modules_linear(self, linear_chain_graph):
        """In A->B->C->D, only A has in-degree 0."""
        graph, modules = linear_chain_graph
        calc = TopologicalPathCalculator()
        indep = calc.detect_independent_modules(graph)

        assert indep == ["A"], "Only A (the entry point) has no upstream dependencies"

    def test_detect_independent_modules_diamond(self, diamond_graph):
        """In diamond A->B,D and A->C,D, only A has in-degree 0."""
        graph, modules = diamond_graph
        calc = TopologicalPathCalculator()
        indep = calc.detect_independent_modules(graph)

        assert indep == ["A"], "Only A is independent in the diamond"

    def test_detect_independent_modules_none(self):
        """None graph returns empty list."""
        calc = TopologicalPathCalculator()
        assert calc.detect_independent_modules(None) == []

    def test_detect_independent_modules_default_graph(self, default_graph_setup):
        """Default graph returns list with at least one independent module."""
        graph, modules = default_graph_setup
        calc = TopologicalPathCalculator()
        indep = calc.detect_independent_modules(graph)

        assert len(indep) >= 1
        for mid in indep:
            assert graph.in_degree(mid) == 0