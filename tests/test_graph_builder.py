"""Tests for graph_builder module (M1-A)."""

import json
from pathlib import Path

import pytest

from src.core.graph_builder import (
    CircularDependencyDetector,
    DependencyEdge,
    DependencyParser,
    HisDiGraphBuilder,
    ModuleConfigValidator,
    ModuleGraphParser,
    ModuleInfo,
    generate_default_graph,
    validate_module_ids,
)


class TestModuleInfo:
    def test_dataclass_fields(self):
        m = ModuleInfo(id="reg", name="挂号", category="outpatient", status="active", impact_radius=2)
        assert m.id == "reg"
        assert m.name == "挂号"
        assert m.category == "outpatient"
        assert m.status == "active"
        assert m.impact_radius == 2
        assert m.metadata == {}

    def test_default_values(self):
        m = ModuleInfo(id="reg", name="挂号", category="outpatient")
        assert m.status == "active"
        assert m.impact_radius == 0
        assert m.metadata == {}


class TestDependencyEdge:
    def test_dataclass_fields(self):
        e = DependencyEdge(from_module_id="a", to_module_id="b", delay_ms=100, criticality="high")
        assert e.from_module_id == "a"
        assert e.to_module_id == "b"
        assert e.delay_ms == 100
        assert e.criticality == "high"

    def test_default_values(self):
        e = DependencyEdge(from_module_id="a", to_module_id="b")
        assert e.delay_ms == 0
        assert e.criticality == "normal"


class TestModuleGraphParser:
    def test_parse_dict(self):
        data = {
            "modules": [
                {"id": "m1", "name": "模块1", "category": "outpatient"},
                {"id": "m2", "name": "模块2", "category": "inpatient"},
            ]
        }
        modules = ModuleGraphParser().parse(data)
        assert len(modules) == 2
        assert modules[0].id == "m1"
        assert modules[1].id == "m2"

    def test_parse_json_string(self):
        json_str = json.dumps({
            "modules": [{"id": "m1", "name": "挂号", "category": "outpatient"}]
        })
        modules = ModuleGraphParser().parse(json_str)
        assert len(modules) == 1
        assert modules[0].name == "挂号"

    def test_parse_file_path(self, tmp_path):
        path = tmp_path / "modules.json"
        path.write_text(json.dumps({
            "modules": [{"id": "reg", "name": "挂号", "category": "outpatient"}]
        }), encoding="utf-8")
        modules = ModuleGraphParser().parse(path)
        assert len(modules) == 1
        assert modules[0].id == "reg"

    def test_parse_missing_fields_uses_defaults(self):
        data = {"modules": [{"id": "m1"}]}
        modules = ModuleGraphParser().parse(data)
        m = modules[0]
        assert m.name == "m1"
        assert m.category == "unknown"
        assert m.status == "active"
        assert m.impact_radius == 0

    def test_parse_sorted_by_id(self):
        data = {
            "modules": [
                {"id": "z_module"},
                {"id": "a_module"},
                {"id": "m_module"},
            ]
        }
        modules = ModuleGraphParser().parse(data)
        ids = [m.id for m in modules]
        assert ids == ["a_module", "m_module", "z_module"]


class TestDependencyParser:
    def test_parse_dict(self):
        data = {
            "dependencies": [
                {"from": "a", "to": "b", "delay_ms": 50, "criticality": "high"}
            ]
        }
        edges = DependencyParser().parse(data)
        assert len(edges) == 1
        assert edges[0].from_module_id == "a"
        assert edges[0].to_module_id == "b"
        assert edges[0].delay_ms == 50
        assert edges[0].criticality == "high"

    def test_parse_json_string(self):
        json_str = json.dumps({
            "dependencies": [{"from": "x", "to": "y"}]
        })
        edges = DependencyParser().parse(json_str)
        assert len(edges) == 1
        assert edges[0].delay_ms == 0
        assert edges[0].criticality == "normal"

    def test_parse_file_path(self, tmp_path):
        path = tmp_path / "deps.json"
        path.write_text(json.dumps({"dependencies": [{"from": "p", "to": "q"}]}), encoding="utf-8")
        edges = DependencyParser().parse(path)
        assert len(edges) == 1
        assert edges[0].from_module_id == "p"

    def test_parse_empty_dependencies(self):
        data = {"dependencies": []}
        edges = DependencyParser().parse(data)
        assert edges == []

    def test_parse_multiple_edges(self):
        data = {
            "dependencies": [
                {"from": "a", "to": "b"},
                {"from": "b", "to": "c"},
                {"from": "a", "to": "c"},
            ]
        }
        edges = DependencyParser().parse(data)
        assert len(edges) == 3


class TestValidateModuleIds:
    def test_valid_all_referenced(self):
        modules = [ModuleInfo(id="a", name="A", category="cat")]
        deps = [DependencyEdge(from_module_id="a", to_module_id="b")]
        unknown = validate_module_ids(modules, deps)
        assert "b" in unknown
        assert "a" not in unknown

    def test_valid_no_unknowns(self):
        modules = [
            ModuleInfo(id="a", name="A", category="cat"),
            ModuleInfo(id="b", name="B", category="cat"),
        ]
        deps = [DependencyEdge(from_module_id="a", to_module_id="b")]
        unknown = validate_module_ids(modules, deps)
        assert unknown == []

    def test_unknown_ids_not_duplicated(self):
        modules = [ModuleInfo(id="a", name="A", category="cat")]
        deps = [
            DependencyEdge(from_module_id="a", to_module_id="b"),
            DependencyEdge(from_module_id="c", to_module_id="b"),
        ]
        unknown = validate_module_ids(modules, deps)
        assert unknown.count("b") == 1
        assert unknown.count("c") == 1


@pytest.fixture
def sample_modules():
    return [
        ModuleInfo(id="a", name="模块A", category="outpatient"),
        ModuleInfo(id="b", name="模块B", category="inpatient"),
        ModuleInfo(id="c", name="模块C", category="pharmacy"),
    ]


@pytest.fixture
def sample_dependencies():
    return [
        DependencyEdge(from_module_id="a", to_module_id="b"),
        DependencyEdge(from_module_id="b", to_module_id="c"),
    ]


@pytest.fixture
def linear_graph(sample_modules, sample_dependencies):
    builder = HisDiGraphBuilder()
    builder.build_graph(sample_modules, sample_dependencies)
    return builder.graph


class TestHisDiGraphBuilder:
    """Tests for HisDiGraphBuilder (M1-B)."""

    def test_build_graph_creates_digraph(self, sample_modules, sample_dependencies):
        builder = HisDiGraphBuilder()
        builder.build_graph(sample_modules, sample_dependencies)
        assert builder.graph is not None
        assert len(builder.graph.nodes()) == 3
        assert len(builder.graph.edges()) == 2

    def test_build_graph_sets_node_attributes(self, sample_modules, sample_dependencies):
        builder = HisDiGraphBuilder()
        builder.build_graph(sample_modules, sample_dependencies)
        attrs = builder.graph.nodes["a"]
        assert attrs["name"] == "模块A"
        assert attrs["category"] == "outpatient"

    def test_build_graph_sets_edge_attributes(self, sample_modules, sample_dependencies):
        builder = HisDiGraphBuilder()
        builder.build_graph(sample_modules, sample_dependencies)
        attrs = builder.graph.edges["a", "b"]
        assert attrs["delay_ms"] == 0
        assert attrs["criticality"] == "normal"

    def test_add_module_creates_isolated_node(self):
        builder = HisDiGraphBuilder()
        builder.build_graph([], [])
        m = ModuleInfo(id="new", name="新模块", category="test")
        builder.add_module(m)
        assert "new" in builder.graph.nodes()
        assert builder.graph.in_degree("new") == 0
        assert builder.graph.out_degree("new") == 0

    def test_add_module_to_empty_graph(self):
        builder = HisDiGraphBuilder()
        m = ModuleInfo(id="alone", name="单独模块", category="test")
        builder.add_module(m)
        assert "alone" in builder.graph.nodes()

    def test_get_dependencies_returns_successors(self, sample_modules, sample_dependencies):
        builder = HisDiGraphBuilder()
        builder.build_graph(sample_modules, sample_dependencies)
        deps = builder.get_dependencies("a")
        assert "b" in deps
        assert len(deps) == 1

    def test_get_dependencies_nonexistent_returns_empty(self, sample_modules, sample_dependencies):
        builder = HisDiGraphBuilder()
        builder.build_graph(sample_modules, sample_dependencies)
        deps = builder.get_dependencies("nonexistent")
        assert deps == []

    def test_get_reverse_dependencies_returns_predecessors(self, sample_modules, sample_dependencies):
        builder = HisDiGraphBuilder()
        builder.build_graph(sample_modules, sample_dependencies)
        rdeps = builder.get_reverse_dependencies("b")
        assert "a" in rdeps
        assert len(rdeps) == 1

    def test_get_reverse_dependencies_leaf_has_none(self, sample_modules, sample_dependencies):
        builder = HisDiGraphBuilder()
        builder.build_graph(sample_modules, sample_dependencies)
        rdeps = builder.get_reverse_dependencies("a")
        assert rdeps == []

    def test_get_all_downstream_returns_descendants(self, sample_modules, sample_dependencies):
        builder = HisDiGraphBuilder()
        builder.build_graph(sample_modules, sample_dependencies)
        downstream = builder.get_all_downstream("a")
        assert "b" in downstream
        assert "c" in downstream

    def test_get_all_downstream_leaf_returns_empty_set(self, sample_modules, sample_dependencies):
        builder = HisDiGraphBuilder()
        builder.build_graph(sample_modules, sample_dependencies)
        downstream = builder.get_all_downstream("c")
        assert downstream == set()

    def test_to_dot_export_contains_nodes_and_edges(self, sample_modules, sample_dependencies):
        builder = HisDiGraphBuilder()
        builder.build_graph(sample_modules, sample_dependencies)
        dot = builder.to_dot_export()
        assert "digraph HIS {" in dot
        assert '"a"' in dot
        assert '"a" -> "b"' in dot

    def test_to_dot_export_empty_graph(self):
        builder = HisDiGraphBuilder()
        dot = builder.to_dot_export()
        assert 'digraph HIS { }' in dot

    def test_build_graph_unknown_modules_auto_added(self):
        modules = [ModuleInfo(id="a", name="模块A", category="outpatient")]
        deps = [
            DependencyEdge(from_module_id="a", to_module_id="unknown"),
            DependencyEdge(from_module_id="unknown", to_module_id="c"),
        ]
        builder = HisDiGraphBuilder()
        builder.build_graph(modules, deps)
        assert "unknown" in builder.graph.nodes()
        assert "c" in builder.graph.nodes()


class TestModuleConfigValidator:
    """Tests for ModuleConfigValidator (M1-C)."""

    @pytest.fixture
    def linear_graph(self, sample_modules, sample_dependencies):
        builder = HisDiGraphBuilder()
        builder.build_graph(sample_modules, sample_dependencies)
        return builder.graph

    def test_validate_circular_no_cycle(self, linear_graph):
        validator = ModuleConfigValidator().set_graph(linear_graph)
        has_cycle, trapped = validator.validate_circular_dependencies()
        assert has_cycle is False
        assert trapped == []

    def test_validate_circular_detects_cycle(self):
        modules = [
            ModuleInfo(id="a", name="A", category="cat"),
            ModuleInfo(id="b", name="B", category="cat"),
            ModuleInfo(id="c", name="C", category="cat"),
        ]
        deps = [
            DependencyEdge(from_module_id="a", to_module_id="b"),
            DependencyEdge(from_module_id="b", to_module_id="c"),
            DependencyEdge(from_module_id="c", to_module_id="a"),
        ]
        builder = HisDiGraphBuilder()
        builder.build_graph(modules, deps)
        validator = ModuleConfigValidator().set_graph(builder.graph)
        has_cycle, trapped = validator.validate_circular_dependencies()
        assert has_cycle is True

    def test_get_trapped_modules_no_cycle(self, linear_graph):
        validator = ModuleConfigValidator().set_graph(linear_graph)
        assert validator.get_trapped_modules() == []

    def test_get_trapped_modules_with_cycle(self):
        modules = [
            ModuleInfo(id="x", name="X", category="cat"),
            ModuleInfo(id="y", name="Y", category="cat"),
        ]
        deps = [
            DependencyEdge(from_module_id="x", to_module_id="y"),
            DependencyEdge(from_module_id="y", to_module_id="x"),
        ]
        builder = HisDiGraphBuilder()
        builder.build_graph(modules, deps)
        validator = ModuleConfigValidator().set_graph(builder.graph)
        trapped = validator.get_trapped_modules()
        assert "x" in trapped
        assert "y" in trapped

    def test_validator_with_none_graph(self):
        validator = ModuleConfigValidator()
        has_cycle, trapped = validator.validate_circular_dependencies()
        assert has_cycle is False
        assert trapped == []


class TestCircularDependencyDetector:
    """Tests for CircularDependencyDetector (M1-C)."""

    @pytest.fixture
    def diamond_graph(self):
        modules = [
            ModuleInfo(id="top", name="Top", category="test"),
            ModuleInfo(id="a", name="A", category="test"),
            ModuleInfo(id="b", name="B", category="test"),
            ModuleInfo(id="bottom", name="Bottom", category="test"),
        ]
        deps = [
            DependencyEdge(from_module_id="top", to_module_id="a"),
            DependencyEdge(from_module_id="top", to_module_id="b"),
            DependencyEdge(from_module_id="a", to_module_id="bottom"),
            DependencyEdge(from_module_id="b", to_module_id="bottom"),
        ]
        builder = HisDiGraphBuilder()
        builder.build_graph(modules, deps)
        return builder.graph

    def test_has_cycle_false_for_acyclic(self, diamond_graph):
        detector = CircularDependencyDetector().set_graph(diamond_graph)
        assert detector.has_cycle() is False

    def test_has_cycle_true_for_cycle(self):
        modules = [
            ModuleInfo(id="m1", name="M1", category="test"),
            ModuleInfo(id="m2", name="M2", category="test"),
        ]
        deps = [
            DependencyEdge(from_module_id="m1", to_module_id="m2"),
            DependencyEdge(from_module_id="m2", to_module_id="m1"),
        ]
        builder = HisDiGraphBuilder()
        builder.build_graph(modules, deps)
        detector = CircularDependencyDetector().set_graph(builder.graph)
        assert detector.has_cycle() is True

    def test_find_cycles_returns_list(self, diamond_graph):
        detector = CircularDependencyDetector().set_graph(diamond_graph)
        cycles = detector.find_cycles()
        assert isinstance(cycles, list)

    def test_find_cycles_with_cycle(self):
        modules = [
            ModuleInfo(id="p", name="P", category="test"),
            ModuleInfo(id="q", name="Q", category="test"),
            ModuleInfo(id="r", name="R", category="test"),
        ]
        deps = [
            DependencyEdge(from_module_id="p", to_module_id="q"),
            DependencyEdge(from_module_id="q", to_module_id="r"),
            DependencyEdge(from_module_id="r", to_module_id="p"),
        ]
        builder = HisDiGraphBuilder()
        builder.build_graph(modules, deps)
        detector = CircularDependencyDetector().set_graph(builder.graph)
        cycles = detector.find_cycles()
        assert len(cycles) > 0

    def test_get_trapped_nodes_empty_for_acyclic(self, diamond_graph):
        detector = CircularDependencyDetector().set_graph(diamond_graph)
        assert detector.get_trapped_nodes() == []

    def test_get_trapped_nodes_returns_nodes_in_cycle(self):
        modules = [
            ModuleInfo(id="s", name="S", category="test"),
            ModuleInfo(id="t", name="T", category="test"),
        ]
        deps = [
            DependencyEdge(from_module_id="s", to_module_id="t"),
            DependencyEdge(from_module_id="t", to_module_id="s"),
        ]
        builder = HisDiGraphBuilder()
        builder.build_graph(modules, deps)
        detector = CircularDependencyDetector().set_graph(builder.graph)
        trapped = detector.get_trapped_nodes()
        assert "s" in trapped
        assert "t" in trapped

    def test_detector_with_none_graph(self):
        detector = CircularDependencyDetector()
        assert detector.has_cycle() is False
        assert detector.find_cycles() == []
        assert detector.get_trapped_nodes() == []


class TestGenerateDefaultGraph:
    """Tests for generate_default_graph (M1-C)."""

    def test_generate_default_graph_returns_tuples(self):
        result = generate_default_graph()
        assert isinstance(result, tuple)
        assert len(result) == 2

    def test_generate_default_graph_module_count(self):
        modules, dependencies = generate_default_graph()
        assert len(modules) >= 10

    def test_generate_default_graph_all_have_ids(self):
        modules, _ = generate_default_graph()
        for m in modules:
            assert hasattr(m, "id")
            assert hasattr(m, "name")
            assert hasattr(m, "category")

    def test_generate_default_graph_no_cycles(self):
        modules, dependencies = generate_default_graph()
        builder = HisDiGraphBuilder()
        builder.build_graph(modules, dependencies)
        detector = CircularDependencyDetector().set_graph(builder.graph)
        assert detector.has_cycle() is False

    def test_generate_default_graph_dependencies_valid(self):
        modules, dependencies = generate_default_graph()
        unknown = validate_module_ids(modules, dependencies)
        assert unknown == []