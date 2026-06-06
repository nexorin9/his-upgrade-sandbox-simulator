"""Tests for M7 SQLite persistence layer (history_store)."""

from __future__ import annotations

import os
import tempfile

import pytest

from src.persistence.history_store import (
    compare_simulations,
    export_history_jsonl,
    get_audit_summary,
    get_changed_modules,
    get_db_path,
    get_module_impact_diff,
    get_simulation,
    init_db,
    list_simulations,
    save_simulation,
    update_published_html,
)


@pytest.fixture
def temp_db(monkeypatch):
    """Use a temporary DB for each test."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    monkeypatch.setenv("DB_PATH", db_path)
    init_db()
    yield db_path
    if os.path.exists(db_path):
        os.remove(db_path)


def test_init_db_creates_table(temp_db):
    """init_db() creates simulations table without error."""
    # init_db() already called by fixture
    assert os.path.exists(temp_db)


def test_save_and_get_simulation(temp_db):
    """save_simulation returns an id; get_simulation retrieves it."""
    sim_id = save_simulation(
        module_snapshot=[{"id": "挂号", "name": "挂号模块"}],
        deps_snapshot=[{"from_module_id": "挂号", "to_module_id": "收费"}],
        graph_snapshot={"nodes": ["挂号", "收费"]},
        result_json={"impact_radius": 3, "color_class": "yellow"},
    )
    assert sim_id == 1
    rec = get_simulation(sim_id)
    assert rec is not None
    assert rec["simulation_id"] == 1
    assert rec["module_snapshot"][0]["id"] == "挂号"
    assert rec["result_json"]["color_class"] == "yellow"


def test_get_simulation_not_found(temp_db):
    """get_simulation returns None for unknown id."""
    rec = get_simulation(9999)
    assert rec is None


def test_list_simulations_pagination(temp_db):
    """list_simulations returns paginated results."""
    for i in range(5):
        save_simulation(
            module_snapshot=[{"id": f"模块{i}"}],
            deps_snapshot=[],
            graph_snapshot={},
            result_json={"impact_radius": i},
        )
    # First page
    items = list_simulations(limit=3, offset=0)
    assert len(items) == 3
    # Second page
    items = list_simulations(limit=3, offset=3)
    assert len(items) == 2


def test_list_simulations_module_filter(temp_db):
    """list_simulations filters by module name."""
    save_simulation(
        module_snapshot=[{"id": "挂号", "name": "挂号模块"}],
        deps_snapshot=[],
        graph_snapshot={},
        result_json={"impact_radius": 1},
    )
    save_simulation(
        module_snapshot=[{"id": "收费", "name": "收费模块"}],
        deps_snapshot=[],
        graph_snapshot={},
        result_json={"impact_radius": 2},
    )
    items = list_simulations(module_filter="挂号")
    assert len(items) == 1
    assert items[0]["module_count"] == 1


def test_update_published_html(temp_db):
    """update_published_html updates the published_html field."""
    sim_id = save_simulation(
        module_snapshot=[],
        deps_snapshot=[],
        graph_snapshot={},
        result_json={},
    )
    updated = update_published_html(sim_id, "<html>test</html>")
    assert updated is True
    rec = get_simulation(sim_id)
    assert rec["published_html"] == "<html>test</html>"


def test_compare_simulations(temp_db):
    """compare_simulations returns impact differences between two sims."""
    sim_a = save_simulation(
        module_snapshot=[{"id": "A"}],
        deps_snapshot=[],
        graph_snapshot={},
        result_json={"impact_radius": 2, "affected_modules": ["B", "C"]},
    )
    sim_b = save_simulation(
        module_snapshot=[{"id": "A"}],
        deps_snapshot=[],
        graph_snapshot={},
        result_json={"impact_radius": 4, "affected_modules": ["B", "C", "D"]},
    )
    diff = compare_simulations(sim_a, sim_b)
    assert diff["sim_id_a"] == sim_a
    assert diff["sim_id_b"] == sim_b
    assert diff["impact_radius_a"] == 2
    assert diff["impact_radius_b"] == 4
    assert diff["gained_modules"] == ["D"]
    assert diff["lost_modules"] == []
    assert diff["impact_radius_delta"] == 2


def test_compare_simulations_lost_modules(temp_db):
    """compare_simulations correctly reports lost modules."""
    sim_a = save_simulation(
        module_snapshot=[{"id": "A"}],
        deps_snapshot=[],
        graph_snapshot={},
        result_json={"impact_radius": 5, "affected_modules": ["B", "C", "D"]},
    )
    sim_b = save_simulation(
        module_snapshot=[{"id": "A"}],
        deps_snapshot=[],
        graph_snapshot={},
        result_json={"impact_radius": 2, "affected_modules": ["B"]},
    )
    diff = compare_simulations(sim_a, sim_b)
    assert diff["gained_modules"] == []
    assert diff["lost_modules"] == ["C", "D"]
    assert diff["impact_radius_delta"] == -3


def test_get_module_impact_diff(temp_db):
    """get_module_impact_diff returns per-module comparison."""
    sim_a = save_simulation(
        module_snapshot=[{"id": "挂号"}],
        deps_snapshot=[],
        graph_snapshot={},
        result_json={
            "module_impacts": [
                {"module_id": "挂号", "impact_radius": 2, "color_class": "yellow"},
                {"module_id": "收费", "impact_radius": 1, "color_class": "green"},
            ]
        },
    )
    sim_b = save_simulation(
        module_snapshot=[{"id": "挂号"}],
        deps_snapshot=[],
        graph_snapshot={},
        result_json={
            "module_impacts": [
                {"module_id": "挂号", "impact_radius": 4, "color_class": "red"},
                {"module_id": "收费", "impact_radius": 1, "color_class": "green"},
                {"module_id": "药房", "impact_radius": 3, "color_class": "yellow"},
            ]
        },
    )
    diff = get_module_impact_diff(sim_a, sim_b)
    assert diff["sim_id_a"] == sim_a
    assert diff["sim_id_b"] == sim_b
    assert diff["module_diffs"]["挂号"]["radius_delta"] == 2
    assert diff["module_diffs"]["挂号"]["color_changed"] is True
    assert diff["module_diffs"]["收费"]["radius_delta"] == 0
    assert diff["module_diffs"]["收费"]["color_changed"] is False
    assert diff["module_diffs"]["药房"]["impact_radius_a"] == 0
    assert diff["module_diffs"]["药房"]["impact_radius_b"] == 3


def test_get_module_impact_diff_not_found(temp_db):
    """get_module_impact_diff returns error dict for unknown sim ids."""
    diff = get_module_impact_diff(9999, 9998)
    assert "error" in diff


def test_get_changed_modules(temp_db):
    """get_changed_modules returns modules with changed impact."""
    sim_a = save_simulation(
        module_snapshot=[{"id": "A"}],
        deps_snapshot=[],
        graph_snapshot={},
        result_json={
            "module_impacts": [
                {"module_id": "挂号", "impact_radius": 1, "color_class": "green"},
                {"module_id": "收费", "impact_radius": 2, "color_class": "yellow"},
            ]
        },
    )
    sim_b = save_simulation(
        module_snapshot=[{"id": "A"}],
        deps_snapshot=[],
        graph_snapshot={},
        result_json={
            "module_impacts": [
                {"module_id": "挂号", "impact_radius": 3, "color_class": "yellow"},
                {"module_id": "收费", "impact_radius": 2, "color_class": "yellow"},
                {"module_id": "药房", "impact_radius": 1, "color_class": "green"},
            ]
        },
    )
    changed = get_changed_modules(sim_a, sim_b)
    assert "挂号" in changed
    assert "药房" in changed
    assert "收费" not in changed  # unchanged


def test_get_changed_modules_empty(temp_db):
    """get_changed_modules returns empty list when no changes."""
    sim_a = save_simulation(
        module_snapshot=[{"id": "A"}],
        deps_snapshot=[],
        graph_snapshot={},
        result_json={
            "module_impacts": [
                {"module_id": "挂号", "impact_radius": 2, "color_class": "yellow"},
            ]
        },
    )
    sim_b = save_simulation(
        module_snapshot=[{"id": "A"}],
        deps_snapshot=[],
        graph_snapshot={},
        result_json={
            "module_impacts": [
                {"module_id": "挂号", "impact_radius": 2, "color_class": "yellow"},
            ]
        },
    )
    changed = get_changed_modules(sim_a, sim_b)
    assert changed == []


def test_export_history_jsonl_no_filter(temp_db):
    """export_history_jsonl exports all records as valid JSONL."""
    for i in range(3):
        save_simulation(
            module_snapshot=[{"id": f"模块{i}", "category": "HIS"}],
            deps_snapshot=[{"from_module_id": "A", "to_module_id": "B", "criticality": "high"}],
            graph_snapshot={"nodes": ["A", "B"]},
            result_json={
                "impact_radius": i + 1,
                "color_class": "yellow",
                "affected_modules": ["B"],
                "recommended_order": [{"module_id": "模块0", "rank": 1}],
            },
        )

    count = export_history_jsonl(output_path=None)
    assert count == 3


def test_export_history_jsonl_to_file(temp_db):
    """export_history_jsonl writes a valid JSONL file."""
    save_simulation(
        module_snapshot=[{"id": "挂号", "category": "门诊"}],
        deps_snapshot=[{"from_module_id": "挂号", "to_module_id": "收费", "criticality": "critical"}],
        graph_snapshot={"nodes": ["挂号", "收费"]},
        result_json={
            "impact_radius": 3,
            "color_class": "yellow",
            "affected_modules": ["收费", "药房"],
            "impact_paths": [{"from": "挂号", "to": "收费"}],
            "recommended_order": [
                {"module_id": "挂号", "rank": 1, "score": 9.5, "can_gray": False},
            ],
        },
    )

    with tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False) as f:
        out_path = f.name

    try:
        count = export_history_jsonl(output_path=out_path)
        assert count == 1

        with open(out_path, encoding="utf-8") as f:
            lines = f.readlines()
        assert len(lines) == 1

        # Each line must be valid JSON
        import json
        record = json.loads(lines[0])
        assert record["simulation_id"] == 1
        assert record["modules"][0]["id"] == "挂号"
        assert record["deps"][0]["criticality"] == "critical"
        assert record["impact_results"]["impact_radius"] == 3
        assert record["recommended_order"][0]["module_id"] == "挂号"
    finally:
        os.remove(out_path)


def test_export_history_jsonl_module_filter(temp_db):
    """export_history_jsonl filters by module name."""
    save_simulation(
        module_snapshot=[{"id": "挂号", "name": "挂号模块"}],
        deps_snapshot=[],
        graph_snapshot={},
        result_json={"impact_radius": 1},
    )
    save_simulation(
        module_snapshot=[{"id": "收费", "name": "收费模块"}],
        deps_snapshot=[],
        graph_snapshot={},
        result_json={"impact_radius": 2},
    )

    count = export_history_jsonl(module_filter="挂号")
    assert count == 1


def test_get_audit_summary(temp_db):
    """get_audit_summary returns a structured compliance summary."""
    sim_id = save_simulation(
        module_snapshot=[
            {"id": "挂号", "category": "门诊"},
            {"id": "收费", "category": "门诊"},
        ],
        deps_snapshot=[
            {"from_module_id": "挂号", "to_module_id": "收费", "criticality": "critical"},
            {"from_module_id": "挂号", "to_module_id": "药房", "criticality": "high"},
        ],
        graph_snapshot={"nodes": ["挂号", "收费", "药房"]},
        result_json={
            "module_id": "挂号",
            "impact_radius": 4,
            "color_class": "red",
            "affected_modules": ["收费", "药房"],
            "recommended_order": [
                {"module_id": "挂号", "rank": 1, "score": 8.0, "can_gray": False},
                {"module_id": "收费", "rank": 2, "score": 6.0, "can_gray": True},
            ],
        },
    )

    summary = get_audit_summary(sim_id)
    assert summary["simulation_id"] == sim_id
    assert summary["audit_id"] == f"AUD-{sim_id:06d}"
    assert summary["module_summary"]["total_module_count"] == 2
    assert summary["module_summary"]["critical_dependency_count"] == 1
    assert summary["module_summary"]["high_dependency_count"] == 1
    assert summary["impact_assessment"]["impact_radius"] == 4
    assert summary["impact_assessment"]["color_class"] == "red"
    assert summary["upgrade_recommendation"]["must_full_modules"] == ["挂号"]
    assert summary["upgrade_recommendation"]["can_gray_modules"] == ["收费"]


def test_get_audit_summary_not_found(temp_db):
    """get_audit_summary returns error dict for unknown simulation."""
    summary = get_audit_summary(9999)
    assert "error" in summary
