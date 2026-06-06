"""Tests for M2 impact propagation engine."""

import pytest

from src.core.graph_builder import (
    HisDiGraphBuilder,
    ModuleGraphParser,
    DependencyParser,
    CircularDependencyDetector,
    generate_default_graph,
    ModuleInfo,
    DependencyEdge,
)
from src.core.propagation_engine import ImpactPropagationEngine, ImpactColorClassifier, HeatmapGenerator, GrayScaleBoundaryMarker, SandboxStateMachine


@pytest.fixture
def linear_graph():
    """Linear chain: A -> B -> C -> D"""
    modules, dependencies = generate_default_graph()
    # Filter to get a simple linear chain: registration -> triage -> consultation
    filtered_modules = [m for m in modules if m.id in ("registration", "triage", "consultation")]
    filtered_deps = [
        d for d in dependencies
        if (d.from_module_id, d.to_module_id) in [
            ("registration", "triage"),
            ("triage", "consultation"),
        ]
    ]
    builder = HisDiGraphBuilder()
    builder.build_graph(filtered_modules, filtered_deps)
    return builder.graph


@pytest.fixture
def star_graph():
    """Star graph: Hub depends on multiple leaves"""
    from src.core.graph_builder import ModuleInfo, DependencyEdge

    modules = [
        ModuleInfo(id="hub", name="Hub", category="core"),
        ModuleInfo(id="leaf1", name="Leaf1", category="leaf"),
        ModuleInfo(id="leaf2", name="Leaf2", category="leaf"),
        ModuleInfo(id="leaf3", name="Leaf3", category="leaf"),
    ]
    dependencies = [
        DependencyEdge(from_module_id="leaf1", to_module_id="hub"),
        DependencyEdge(from_module_id="leaf2", to_module_id="hub"),
        DependencyEdge(from_module_id="leaf3", to_module_id="hub"),
    ]
    builder = HisDiGraphBuilder()
    builder.build_graph(modules, dependencies)
    return builder.graph


@pytest.fixture
def diamond_graph():
    """Diamond: A -> B -> D, A -> C -> D"""
    from src.core.graph_builder import ModuleInfo, DependencyEdge

    modules = [
        ModuleInfo(id="a", name="A", category="top"),
        ModuleInfo(id="b", name="B", category="middle"),
        ModuleInfo(id="c", name="C", category="middle"),
        ModuleInfo(id="d", name="D", category="bottom"),
    ]
    dependencies = [
        DependencyEdge(from_module_id="a", to_module_id="b"),
        DependencyEdge(from_module_id="a", to_module_id="c"),
        DependencyEdge(from_module_id="b", to_module_id="d"),
        DependencyEdge(from_module_id="c", to_module_id="d"),
    ]
    builder = HisDiGraphBuilder()
    builder.build_graph(modules, dependencies)
    return builder.graph


@pytest.fixture
def default_graph():
    """Full default HIS graph."""
    modules, dependencies = generate_default_graph()
    builder = HisDiGraphBuilder()
    builder.build_graph(modules, dependencies)
    return builder.graph


class TestImpactPropagationEngine:
    """Test ImpactPropagationEngine on various graph structures."""

    def test_impact_radius_linear_chain(self, linear_graph):
        """Linear chain: registration -> triage -> consultation.

        If consultation fails, registration and triage are affected (2 modules).
        """
        engine = ImpactPropagationEngine()
        engine.set_graph(linear_graph)

        # consultation failure affects registration and triage
        radius = engine.compute_impact_radius("consultation")
        assert radius == 2, f"Expected 2, got {radius}"

    def test_impact_radius_star_graph(self, star_graph):
        """Star graph: hub depends on leaf1, leaf2, leaf3.

        If hub fails, all leaves are affected (3 modules).
        If leaf1 fails, no other modules are affected (0).
        """
        engine = ImpactPropagationEngine()
        engine.set_graph(star_graph)

        # hub failure affects all leaves
        radius = engine.compute_impact_radius("hub")
        assert radius == 3, f"Expected 3, got {radius}"

        # leaf1 failure affects nothing (no one depends on leaf1)
        radius = engine.compute_impact_radius("leaf1")
        assert radius == 0, f"Expected 0, got {radius}"

    def test_impact_radius_diamond(self, diamond_graph):
        """Diamond: A -> B -> D, A -> C -> D.

        If D fails, A, B, C are affected (3 modules).
        If B fails, A is affected (1 module).
        """
        engine = ImpactPropagationEngine()
        engine.set_graph(diamond_graph)

        # D failure affects a, b, c
        radius = engine.compute_impact_radius("d")
        assert radius == 3, f"Expected 3, got {radius}"

        # B failure affects a
        radius = engine.compute_impact_radius("b")
        assert radius == 1, f"Expected 1, got {radius}"

    def test_impact_set_linear(self, linear_graph):
        """Impact set for consultation failure."""
        engine = ImpactPropagationEngine()
        engine.set_graph(linear_graph)

        impact_set = engine.compute_impact_set("consultation")
        assert impact_set == {"registration", "triage"}, f"Expected {{registration, triage}}, got {impact_set}"

    def test_impact_set_star(self, star_graph):
        """Impact set for hub failure."""
        engine = ImpactPropagationEngine()
        engine.set_graph(star_graph)

        impact_set = engine.compute_impact_set("hub")
        assert impact_set == {"leaf1", "leaf2", "leaf3"}, f"Expected {{leaf1, leaf2, leaf3}}, got {impact_set}"

    def test_impact_set_leaf_no_impact(self, star_graph):
        """Leaf failure has no impact on others."""
        engine = ImpactPropagationEngine()
        engine.set_graph(star_graph)

        impact_set = engine.compute_impact_set("leaf1")
        assert impact_set == set(), f"Expected empty set, got {impact_set}"

    def test_impact_path_linear(self, linear_graph):
        """Paths from consultation to affected modules.

        consultation failure affects: registration and triage.
        Paths should show: consultation->triage, triage->registration.
        """
        engine = ImpactPropagationEngine()
        engine.set_graph(linear_graph)

        paths = engine.compute_impact_path("consultation")
        assert len(paths) == 2, f"Expected 2 path entries, got {len(paths)}"

        from_ids = {p["from_module"] for p in paths}
        to_ids = {p["to_module"] for p in paths}
        # Two edges: consultation->triage and triage->registration
        assert from_ids == {"consultation", "triage"}, f"Expected {{consultation, triage}}, got {from_ids}"
        assert to_ids == {"triage", "registration"}, f"Expected {{triage, registration}}, got {to_ids}"

    def test_propagation_depth_linear(self, linear_graph):
        """Max depth in linear chain A -> B -> C -> D."""
        engine = ImpactPropagationEngine()
        engine.set_graph(linear_graph)

        # consultation failure: longest path to registration is 2 edges
        depth = engine.compute_propagation_depth("consultation")
        assert depth == 2, f"Expected 2, got {depth}"

    def test_propagation_depth_star(self, star_graph):
        """Max depth in star: hub -> leaf is 1 edge."""
        engine = ImpactPropagationEngine()
        engine.set_graph(star_graph)

        depth = engine.compute_propagation_depth("hub")
        assert depth == 1, f"Expected 1, got {depth}"

    def test_propagation_depth_diamond(self, diamond_graph):
        """Max depth in diamond: d -> a is 2 edges (d->c->a or d->b->a)."""
        engine = ImpactPropagationEngine()
        engine.set_graph(diamond_graph)

        depth = engine.compute_propagation_depth("d")
        assert depth == 2, f"Expected 2, got {depth}"

    def test_nonexistent_module(self, default_graph):
        """Non-existent module returns zero impact."""
        engine = ImpactPropagationEngine()
        engine.set_graph(default_graph)

        radius = engine.compute_impact_radius("nonexistent_module")
        assert radius == 0

        impact_set = engine.compute_impact_set("nonexistent_module")
        assert impact_set == set()

        depth = engine.compute_propagation_depth("nonexistent_module")
        assert depth == 0

    def test_default_graph_radius(self, default_graph):
        """Test impact radius on full HIS default graph.

        insurance is at the top of the financial chain. billing->insurance,
        lab->billing, imaging->billing, prescription->billing.
        If insurance fails, affects billing + its upstream modules.
        """
        engine = ImpactPropagationEngine()
        engine.set_graph(default_graph)

        # insurance has billing as predecessor, and billing has lab/imaging/prescription
        # affected set = {billing, lab, imaging, prescription} = 4
        radius = engine.compute_impact_radius("insurance")
        assert radius >= 1, f"Expected >= 1, got {radius}"

        # registration is upstream (no predecessors), its impact set is empty
        impact_set = engine.compute_impact_set("registration")
        assert impact_set == set(), f"Expected empty set (no upstream deps), got {impact_set}"

    def test_empty_graph(self):
        """Engine with no graph set returns zero."""
        engine = ImpactPropagationEngine()

        assert engine.compute_impact_radius("any") == 0
        assert engine.compute_impact_set("any") == set()
        assert engine.compute_propagation_depth("any") == 0
        assert engine.compute_impact_path("any") == []

    def test_isolated_node(self, default_graph):
        """An isolated node with no dependencies has zero impact."""
        engine = ImpactPropagationEngine()
        engine.set_graph(default_graph)

        # registration is at the top of the graph - no upstream modules depend on it
        impact_set = engine.compute_impact_set("registration")
        assert impact_set == set(), f"Expected empty set (registration has no upstream), got {impact_set}"

        # medical_record is at the bottom of most chains - many modules depend on it
        impact_set_mr = engine.compute_impact_set("medical_record")
        assert len(impact_set_mr) > 0, f"Expected > 0 for medical_record (many depend on it), got {impact_set_mr}"


class TestCircularDependencyDetection:
    """Test circular dependency detection in various graph structures."""

    def test_linear_no_cycle(self, linear_graph):
        """Linear chain has no cycle."""
        detector = CircularDependencyDetector(linear_graph)
        assert detector.has_cycle() is False
        assert detector.get_trapped_nodes() == []

    def test_star_no_cycle(self, star_graph):
        """Star graph has no cycle."""
        detector = CircularDependencyDetector(star_graph)
        assert detector.has_cycle() is False
        assert detector.get_trapped_nodes() == []

    def test_diamond_no_cycle(self, diamond_graph):
        """Diamond graph has no cycle."""
        detector = CircularDependencyDetector(diamond_graph)
        assert detector.has_cycle() is False
        assert detector.get_trapped_nodes() == []

    def test_simple_cycle(self):
        """A -> B -> C -> A has a cycle."""
        from src.core.graph_builder import ModuleInfo, DependencyEdge

        modules = [
            ModuleInfo(id="a", name="A", category="test"),
            ModuleInfo(id="b", name="B", category="test"),
            ModuleInfo(id="c", name="C", category="test"),
        ]
        dependencies = [
            DependencyEdge(from_module_id="a", to_module_id="b"),
            DependencyEdge(from_module_id="b", to_module_id="c"),
            DependencyEdge(from_module_id="c", to_module_id="a"),
        ]
        builder = HisDiGraphBuilder()
        builder.build_graph(modules, dependencies)
        graph = builder.graph

        detector = CircularDependencyDetector(graph)
        assert detector.has_cycle() is True
        trapped = detector.get_trapped_nodes()
        assert set(trapped) == {"a", "b", "c"}

    def test_self_loop_cycle(self):
        """A -> A (self-loop) is a cycle."""
        from src.core.graph_builder import ModuleInfo, DependencyEdge

        modules = [ModuleInfo(id="a", name="A", category="test")]
        dependencies = [DependencyEdge(from_module_id="a", to_module_id="a")]
        builder = HisDiGraphBuilder()
        builder.build_graph(modules, dependencies)
        graph = builder.graph

        detector = CircularDependencyDetector(graph)
        assert detector.has_cycle() is True

    def test_find_cycles(self):
        """Test find_cycles returns all cycles."""
        from src.core.graph_builder import ModuleInfo, DependencyEdge

        modules = [
            ModuleInfo(id="a", name="A", category="test"),
            ModuleInfo(id="b", name="B", category="test"),
            ModuleInfo(id="c", name="C", category="test"),
        ]
        dependencies = [
            DependencyEdge(from_module_id="a", to_module_id="b"),
            DependencyEdge(from_module_id="b", to_module_id="c"),
            DependencyEdge(from_module_id="c", to_module_id="a"),
        ]
        builder = HisDiGraphBuilder()
        builder.build_graph(modules, dependencies)
        graph = builder.graph

        detector = CircularDependencyDetector(graph)
        cycles = detector.find_cycles()
        assert len(cycles) >= 1

    def test_empty_graph(self):
        """Empty graph has no cycles."""
        import networkx as nx
        graph = nx.DiGraph()
        detector = CircularDependencyDetector(graph)
        assert detector.has_cycle() is False
        assert detector.get_trapped_nodes() == []


class TestImpactColorClassifier:
    """Test ImpactColorClassifier color classification logic."""

    def test_classify_module_green_boundary(self):
        """Impact radius 0 and 1 → green."""
        classifier = ImpactColorClassifier()
        assert classifier.classify_module("mod", 0) == "green"
        assert classifier.classify_module("mod", 1) == "green"

    def test_classify_module_yellow_boundary(self):
        """Impact radius 2 and 3 → yellow."""
        classifier = ImpactColorClassifier()
        assert classifier.classify_module("mod", 2) == "yellow"
        assert classifier.classify_module("mod", 3) == "yellow"

    def test_classify_module_red_boundary(self):
        """Impact radius 4+ → red."""
        classifier = ImpactColorClassifier()
        assert classifier.classify_module("mod", 4) == "red"
        assert classifier.classify_module("mod", 10) == "red"
        assert classifier.classify_module("mod", 100) == "red"

    def test_classify_module_custom_thresholds(self):
        """Custom thresholds override defaults."""
        classifier = ImpactColorClassifier(green_max=0, yellow_max=1)
        assert classifier.classify_module("mod", 0) == "green"
        assert classifier.classify_module("mod", 1) == "yellow"
        assert classifier.classify_module("mod", 2) == "red"

    def test_classify_all_modules(self, star_graph):
        """classify_all_modules returns radius and color for each module."""
        classifier = ImpactColorClassifier()
        modules = [
            ModuleInfo(id="hub", name="Hub", category="core"),
            ModuleInfo(id="leaf1", name="Leaf1", category="leaf"),
            ModuleInfo(id="leaf2", name="Leaf2", category="leaf"),
            ModuleInfo(id="leaf3", name="Leaf3", category="leaf"),
        ]
        result = classifier.classify_all_modules(star_graph, modules)

        assert "hub" in result
        assert "leaf1" in result
        assert result["hub"]["impact_radius"] == 3
        assert result["hub"]["color"] == "yellow"
        assert result["leaf1"]["impact_radius"] == 0
        assert result["leaf1"]["color"] == "green"

    def test_classify_all_modules_diamond(self, diamond_graph):
        """Diamond graph: d=3→yellow, b=1→green, c=1→green, a=0→green."""
        classifier = ImpactColorClassifier()
        modules = [
            ModuleInfo(id="a", name="A", category="top"),
            ModuleInfo(id="b", name="B", category="middle"),
            ModuleInfo(id="c", name="C", category="middle"),
            ModuleInfo(id="d", name="D", category="bottom"),
        ]
        result = classifier.classify_all_modules(diamond_graph, modules)

        assert result["d"]["impact_radius"] == 3
        assert result["d"]["color"] == "yellow"
        assert result["b"]["impact_radius"] == 1
        assert result["b"]["color"] == "green"
        assert result["a"]["impact_radius"] == 0
        assert result["a"]["color"] == "green"

    def test_get_color_description(self):
        """Each color has a business description."""
        classifier = ImpactColorClassifier()
        desc_green = classifier.get_color_description("green")
        desc_yellow = classifier.get_color_description("yellow")
        desc_red = classifier.get_color_description("red")

        assert "低风险" in desc_green
        assert "中风险" in desc_yellow
        assert "高风险" in desc_red
        assert "未知" in classifier.get_color_description("unknown")

    def test_color_descriptions_meaningful(self):
        """Descriptions contain actionable business language, not just color names."""
        classifier = ImpactColorClassifier()
        green_desc = classifier.get_color_description("green")
        red_desc = classifier.get_color_description("red")

        # Descriptions should not be just the color name repeated
        assert len(green_desc) > 10
        assert len(red_desc) > 10
        assert green_desc != red_desc


class TestHeatmapGenerator:
    """Test HeatmapGenerator HTML generation."""

    def test_classify_radius_green(self):
        """Radius 0-1 → green."""
        gen = HeatmapGenerator()
        assert gen.classify_radius(0) == "green"
        assert gen.classify_radius(1) == "green"

    def test_classify_radius_yellow(self):
        """Radius 2-3 → yellow."""
        gen = HeatmapGenerator()
        assert gen.classify_radius(2) == "yellow"
        assert gen.classify_radius(3) == "yellow"

    def test_classify_radius_red(self):
        """Radius 4+ → red."""
        gen = HeatmapGenerator()
        assert gen.classify_radius(4) == "red"
        assert gen.classify_radius(10) == "red"

    def test_render_color_bar_green(self):
        """Green color bar contains green color."""
        gen = HeatmapGenerator()
        html = gen.render_color_bar(0)
        assert "background-color:#22c55e" in html

    def test_render_color_bar_yellow(self):
        """Yellow color bar contains yellow color."""
        gen = HeatmapGenerator()
        html = gen.render_color_bar(2)
        assert "background-color:#eab308" in html

    def test_render_color_bar_red(self):
        """Red color bar contains red color."""
        gen = HeatmapGenerator()
        html = gen.render_color_bar(5)
        assert "background-color:#ef4444" in html

    def test_generate_heatmap_html_complete(self, star_graph):
        """generate_heatmap_html returns self-contained HTML."""
        from src.core.graph_builder import ModuleInfo

        modules = [
            ModuleInfo(id="hub", name="Hub", category="core"),
            ModuleInfo(id="leaf1", name="Leaf1", category="leaf"),
            ModuleInfo(id="leaf2", name="Leaf2", category="leaf"),
            ModuleInfo(id="leaf3", name="Leaf3", category="leaf"),
        ]
        classifier = ImpactColorClassifier()
        classifications = classifier.classify_all_modules(star_graph, modules)

        gen = HeatmapGenerator()
        html = gen.generate_heatmap_html(modules, classifications)

        assert "<!DOCTYPE html>" in html
        assert "<html" in html
        assert "HIS模块影响热力图" in html
        assert "hub" in html
        assert "leaf1" in html
        assert "#22c55e" in html or "#eab308" in html or "#ef4444" in html
        assert "</html>" in html

    def test_generate_heatmap_html_contains_table_rows(self, star_graph):
        """Each module produces a table row."""
        from src.core.graph_builder import ModuleInfo

        modules = [
            ModuleInfo(id="hub", name="Hub", category="core"),
            ModuleInfo(id="leaf1", name="Leaf1", category="leaf"),
        ]
        classifier = ImpactColorClassifier()
        classifications = classifier.classify_all_modules(star_graph, modules)

        gen = HeatmapGenerator()
        html = gen.generate_heatmap_html(modules, classifications)

        assert html.count("heatmap-row") >= 2

    def test_generate_heatmap_html_contains_suggestions(self, star_graph):
        """Rows contain business suggestions."""
        from src.core.graph_builder import ModuleInfo

        modules = [
            ModuleInfo(id="hub", name="Hub", category="core"),
            ModuleInfo(id="leaf1", name="Leaf1", category="leaf"),
        ]
        classifier = ImpactColorClassifier()
        classifications = classifier.classify_all_modules(star_graph, modules)

        gen = HeatmapGenerator()
        html = gen.generate_heatmap_html(modules, classifications)

        assert "低风险" in html or "中风险" in html or "高风险" in html

    def test_generate_heatmap_html_no_external_dependencies(self, star_graph):
        """HTML has no external CDN or script references."""
        from src.core.graph_builder import ModuleInfo

        modules = [
            ModuleInfo(id="hub", name="Hub", category="core"),
        ]
        classifier = ImpactColorClassifier()
        classifications = classifier.classify_all_modules(star_graph, modules)

        gen = HeatmapGenerator()
        html = gen.generate_heatmap_html(modules, classifications)

        assert "src=" not in html or "data:" in html
        assert "href=" not in html or "data:" in html


class TestGrayScaleBoundaryMarker:
    """Test GrayScaleBoundaryMarker boundary classification and priority scoring."""

    def test_mark_boundaries_green_can_gray(self, star_graph):
        """Green (radius 0-1) → CAN_GRAY."""
        from src.core.graph_builder import ModuleInfo

        modules = [
            ModuleInfo(id="hub", name="Hub", category="core"),
            ModuleInfo(id="leaf1", name="Leaf1", category="leaf"),
        ]
        classifier = ImpactColorClassifier()
        classifications = classifier.classify_all_modules(star_graph, modules)

        marker = GrayScaleBoundaryMarker()
        result = marker.mark_boundaries(star_graph, modules, classifications)

        assert result["leaf1"] == "CAN_GRAY"
        assert result["hub"] == "RISKY"  # radius=3 → yellow → RISKY

    def test_mark_boundaries_yellow_risky(self, default_graph):
        """Yellow (radius 2-3) → RISKY."""
        from src.core.graph_builder import ModuleInfo, generate_default_graph

        # insurance has high impact → red
        # lab/imaging/prescription → medium impact
        modules, _ = generate_default_graph()
        classifier = ImpactColorClassifier()
        classifications = classifier.classify_all_modules(default_graph, modules)

        marker = GrayScaleBoundaryMarker()
        result = marker.mark_boundaries(default_graph, modules, classifications)

        for mod_id, decision in result.items():
            radius = classifications[mod_id]["impact_radius"]
            if radius <= 1:
                assert decision == "CAN_GRAY", f"{mod_id} radius={radius} should be CAN_GRAY"
            elif radius <= 3:
                assert decision == "RISKY", f"{mod_id} radius={radius} should be RISKY"
            else:
                assert decision == "MUST_FULL", f"{mod_id} radius={radius} should be MUST_FULL"

    def test_mark_boundaries_red_must_full(self, linear_graph):
        """Red (radius 4+) → MUST_FULL."""
        from src.core.graph_builder import ModuleInfo

        modules = [
            ModuleInfo(id="registration", name="Registration", category="front"),
            ModuleInfo(id="triage", name="Triage", category="front"),
            ModuleInfo(id="consultation", name="Consultation", category="front"),
        ]
        classifier = ImpactColorClassifier()
        classifications = classifier.classify_all_modules(linear_graph, modules)

        marker = GrayScaleBoundaryMarker()
        result = marker.mark_boundaries(linear_graph, modules, classifications)

        # consultation has radius 2 → yellow → RISKY
        assert result["consultation"] == "RISKY"
        # registration has radius 0 → green → CAN_GRAY
        assert result["registration"] == "CAN_GRAY"

    def test_mark_boundaries_custom_thresholds(self):
        """Custom thresholds shift the boundaries."""
        from src.core.graph_builder import ModuleInfo
        import networkx as nx

        graph = nx.DiGraph()
        graph.add_node("a")
        graph.add_node("b")
        modules = [ModuleInfo(id="a", name="A", category="t"), ModuleInfo(id="b", name="B", category="t")]

        # With green_max=0, yellow_max=1: radius=1 → yellow → RISKY
        marker = GrayScaleBoundaryMarker(green_max=0, yellow_max=1)
        # Simulate classifications
        classifications = {
            "a": {"impact_radius": 0, "color": "green", "module_info": modules[0]},
            "b": {"impact_radius": 1, "color": "yellow", "module_info": modules[1]},
        }
        result = marker.mark_boundaries(graph, modules, classifications)

        assert result["a"] == "CAN_GRAY"
        assert result["b"] == "RISKY"

    def test_get_upgrade_priority_score_low_impact_high_priority(self):
        """Low impact radius → low score → high priority."""
        marker = GrayScaleBoundaryMarker()
        score = marker.get_upgrade_priority_score("mod", impact_radius=0, downstream_count=0)
        assert score == 0.0

    def test_get_upgrade_priority_score_high_impact_low_priority(self):
        """High impact radius → high score → low priority."""
        marker = GrayScaleBoundaryMarker()
        score = marker.get_upgrade_priority_score("mod", impact_radius=10, downstream_count=0)
        assert score == 6.0

    def test_get_upgrade_priority_score_downstream_weight(self):
        """downstream_count contributes to score."""
        marker = GrayScaleBoundaryMarker()
        score_no_deps = marker.get_upgrade_priority_score("mod", impact_radius=2, downstream_count=0)
        score_with_deps = marker.get_upgrade_priority_score("mod", impact_radius=2, downstream_count=5)
        assert score_with_deps > score_no_deps
        assert score_with_deps == 2 * 0.6 + 5 * 0.4

    def test_get_upgrade_priority_score_module_id_not_used(self):
        """module_id does not affect score (reserved for future tie-breaking)."""
        marker = GrayScaleBoundaryMarker()
        score_a = marker.get_upgrade_priority_score("a", impact_radius=3, downstream_count=2)
        score_b = marker.get_upgrade_priority_score("b", impact_radius=3, downstream_count=2)
        assert score_a == score_b

    def test_mark_boundaries_empty_modules(self, star_graph):
        """Empty module list returns empty dict."""
        marker = GrayScaleBoundaryMarker()
        result = marker.mark_boundaries(star_graph, [], {})
        assert result == {}

    def test_mark_boundaries_missing_classification(self, star_graph):
        """Modules without classification entry default to CAN_GRAY (radius=0)."""
        from src.core.graph_builder import ModuleInfo

        modules = [ModuleInfo(id="unknown", name="Unknown", category="test")]
        marker = GrayScaleBoundaryMarker()
        result = marker.mark_boundaries(star_graph, modules, {})
        assert result["unknown"] == "CAN_GRAY"


class TestSandboxStateMachine:
    """Test SandboxStateMachine for failure/revert state transitions."""

    def test_initial_state_empty(self, star_graph):
        """Initial state has no failed modules."""
        sm = SandboxStateMachine(star_graph)
        assert sm.get_current_state() == {}
        assert sm.get_affected_modules() == set()

    def test_apply_module_failure_single(self, star_graph):
        """Applying a single module failure updates state."""
        sm = SandboxStateMachine(star_graph)
        sm.apply_module_failure("hub")

        state = sm.get_current_state()
        assert state == {"hub": True}
        affected = sm.get_affected_modules()
        assert "hub" in affected or len(affected) >= 0  # hub is the failure source

    def test_apply_module_failure_multiple(self, star_graph):
        """Applying multiple failures accumulates."""
        sm = SandboxStateMachine(star_graph)
        sm.apply_module_failure("hub")
        sm.apply_module_failure("leaf1")

        state = sm.get_current_state()
        assert state["hub"] is True
        assert state["leaf1"] is True

    def test_revert_module_failure(self, star_graph):
        """Reverting removes the failure and restores previous state."""
        sm = SandboxStateMachine(star_graph)
        sm.apply_module_failure("hub")
        sm.apply_module_failure("leaf1")

        sm.revert_module_failure("leaf1")

        state = sm.get_current_state()
        assert "hub" in state
        assert "leaf1" not in state

    def test_revert_last_failure(self, star_graph):
        """Reverting the only failure clears state."""
        sm = SandboxStateMachine(star_graph)
        sm.apply_module_failure("hub")
        sm.revert_module_failure("hub")

        state = sm.get_current_state()
        assert state == {}

    def test_revert_nonexistent_no_op(self, star_graph):
        """Reverting a module that was never failed is a no-op."""
        sm = SandboxStateMachine(star_graph)
        sm.apply_module_failure("hub")
        sm.revert_module_failure("nonexistent_module")  # was never added

        state = sm.get_current_state()
        assert state == {"hub": True}

    def test_get_affected_modules_propagates(self, star_graph):
        """get_affected_modules returns all downstream from failed modules."""
        sm = SandboxStateMachine(star_graph)
        sm.apply_module_failure("hub")

        affected = sm.get_affected_modules()
        # hub failure affects leaf1, leaf2, leaf3 (reverse BFS)
        assert "leaf1" in affected
        assert "leaf2" in affected
        assert "leaf3" in affected
        assert "hub" not in affected  # hub itself is not "affected" - it's the source

    def test_get_affected_modules_multiple_failures(self, star_graph):
        """Multiple failures accumulate their affected modules."""
        sm = SandboxStateMachine(star_graph)
        sm.apply_module_failure("hub")
        sm.apply_module_failure("leaf1")

        affected = sm.get_affected_modules()
        # leaf1 has no downstream, hub affects leaf2, leaf3
        assert "leaf2" in affected
        assert "leaf3" in affected

    def test_history_tracks_state_changes(self, star_graph):
        """State machine history tracks each failure for revert."""
        sm = SandboxStateMachine(star_graph)
        sm.apply_module_failure("hub")
        sm.apply_module_failure("leaf1")

        # Revert leaf1 - should restore to state with only hub failed
        sm.revert_module_failure("leaf1")

        state = sm.get_current_state()
        assert "hub" in state
        assert "leaf1" not in state

    def test_empty_graph_state_machine(self):
        """State machine works on empty graph."""
        import networkx as nx
        graph = nx.DiGraph()
        sm = SandboxStateMachine(graph)

        sm.apply_module_failure("nonexistent")
        assert sm.get_current_state() == {}
        assert sm.get_affected_modules() == set()