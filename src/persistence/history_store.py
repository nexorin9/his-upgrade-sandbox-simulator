"""M7: SQLite persistence layer — simulation history store."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any


def get_db_path() -> str:
    """Return the SQLite database path."""
    return os.getenv("DB_PATH", "./data/sandbox_history.db")


def init_db() -> None:
    """Create the simulations table if it doesn't exist."""
    db_path = get_db_path()
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS simulations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            module_snapshot TEXT NOT NULL,
            deps_snapshot TEXT NOT NULL,
            graph_snapshot TEXT NOT NULL,
            result_json TEXT NOT NULL,
            published_html TEXT
        )
    """)
    conn.commit()
    conn.close()


def save_simulation(
    module_snapshot: list[dict[str, Any]],
    deps_snapshot: list[dict[str, Any]],
    graph_snapshot: dict[str, Any],
    result_json: dict[str, Any],
    published_html: str | None = None,
) -> int:
    """Save a simulation record; returns the simulation_id."""
    init_db()
    conn = sqlite3.connect(get_db_path())
    cursor = conn.execute(
        """
        INSERT INTO simulations (created_at, module_snapshot, deps_snapshot, graph_snapshot, result_json, published_html)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            datetime.utcnow().isoformat(),
            json.dumps(module_snapshot, ensure_ascii=False),
            json.dumps(deps_snapshot, ensure_ascii=False),
            json.dumps(graph_snapshot, ensure_ascii=False),
            json.dumps(result_json, ensure_ascii=False),
            published_html,
        ),
    )
    sim_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return sim_id


def get_simulation(sim_id: int) -> dict[str, Any] | None:
    """Fetch a single simulation by id; returns None if not found."""
    init_db()
    conn = sqlite3.connect(get_db_path())
    cursor = conn.execute(
        "SELECT id, created_at, module_snapshot, deps_snapshot, graph_snapshot, result_json, published_html "
        "FROM simulations WHERE id = ?",
        (sim_id,),
    )
    row = cursor.fetchone()
    conn.close()
    if row is None:
        return None
    return {
        "simulation_id": row[0],
        "created_at": row[1],
        "module_snapshot": json.loads(row[2]),
        "deps_snapshot": json.loads(row[3]),
        "graph_snapshot": json.loads(row[4]),
        "result_json": json.loads(row[5]),
        "published_html": row[6],
    }


def list_simulations(
    limit: int = 50,
    offset: int = 0,
    module_filter: str | None = None,
) -> list[dict[str, Any]]:
    """List simulations with pagination and optional module filter."""
    init_db()
    conn = sqlite3.connect(get_db_path())
    if module_filter:
        cursor = conn.execute(
            """
            SELECT id, created_at, module_snapshot, deps_snapshot, result_json, published_html
            FROM simulations
            WHERE module_snapshot LIKE ?
            ORDER BY id DESC
            LIMIT ? OFFSET ?
            """,
            (f"%{module_filter}%", limit, offset),
        )
    else:
        cursor = conn.execute(
            """
            SELECT id, created_at, module_snapshot, deps_snapshot, result_json, published_html
            FROM simulations
            ORDER BY id DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        )
    rows = cursor.fetchall()
    conn.close()
    results = []
    for row in rows:
        module_snapshot = json.loads(row[2])
        result_json = json.loads(row[4])
        results.append(
            {
                "simulation_id": row[0],
                "created_at": row[1],
                "module_count": len(module_snapshot),
                "result_summary": result_json.get("color_class", "unknown") if isinstance(result_json, dict) else "unknown",
                "has_published_html": row[5] is not None,
            }
        )
    return results


def update_published_html(sim_id: int, published_html: str) -> bool:
    """Update the published_html field for a simulation."""
    init_db()
    conn = sqlite3.connect(get_db_path())
    cursor = conn.execute(
        "UPDATE simulations SET published_html = ? WHERE id = ?",
        (published_html, sim_id),
    )
    conn.commit()
    updated = cursor.rowcount > 0
    conn.close()
    return updated


def compare_simulations(sim_id_a: int, sim_id_b: int) -> dict[str, Any]:
    """Compare two simulations and return impact differences."""
    sim_a = get_simulation(sim_id_a)
    sim_b = get_simulation(sim_id_b)
    if not sim_a or not sim_b:
        return {"error": "One or both simulations not found"}

    result_a = sim_a.get("result_json", {})
    result_b = sim_b.get("result_json", {})

    diff = {
        "sim_id_a": sim_id_a,
        "sim_id_b": sim_id_b,
        "impact_radius_a": result_a.get("impact_radius", 0),
        "impact_radius_b": result_b.get("impact_radius", 0),
        "affected_modules_a": result_a.get("affected_modules", []),
        "affected_modules_b": result_b.get("affected_modules", []),
        "color_class_a": result_a.get("color_class", "unknown"),
        "color_class_b": result_b.get("color_class", "unknown"),
    }

    # Compute symmetric differences
    set_a = set(result_a.get("affected_modules", []))
    set_b = set(result_b.get("affected_modules", []))
    diff["gained_modules"] = sorted(set_b - set_a)
    diff["lost_modules"] = sorted(set_a - set_b)
    diff["impact_radius_delta"] = diff["impact_radius_b"] - diff["impact_radius_a"]

    return diff


def get_module_impact_diff(sim_id_a: int, sim_id_b: int) -> dict[str, Any]:
    """Compare module-level impact results between two simulations.

    Returns per-module impact radius differences and color class changes.
    """
    sim_a = get_simulation(sim_id_a)
    sim_b = get_simulation(sim_id_b)
    if not sim_a or not sim_b:
        return {"error": "One or both simulations not found"}

    # Extract per-module impact from result_json
    # result_json may contain 'module_impacts': [{'module_id': ..., 'impact_radius': ..., 'color_class': ...}, ...]
    impacts_a = _extract_module_impacts(sim_a.get("result_json", {}))
    impacts_b = _extract_module_impacts(sim_b.get("result_json", {}))

    all_modules = set(impacts_a.keys()) | set(impacts_b.keys())
    diffs = {}
    for mod_id in sorted(all_modules):
        radius_a = impacts_a.get(mod_id, {}).get("impact_radius", 0)
        radius_b = impacts_b.get(mod_id, {}).get("impact_radius", 0)
        color_a = impacts_a.get(mod_id, {}).get("color_class", "unknown")
        color_b = impacts_b.get(mod_id, {}).get("color_class", "unknown")
        diffs[mod_id] = {
            "impact_radius_a": radius_a,
            "impact_radius_b": radius_b,
            "radius_delta": radius_b - radius_a,
            "color_class_a": color_a,
            "color_class_b": color_b,
            "color_changed": color_a != color_b,
        }
    return {
        "sim_id_a": sim_id_a,
        "sim_id_b": sim_id_b,
        "module_diffs": diffs,
        "total_modules_affected_a": len([m for m, v in impacts_a.items() if v.get("impact_radius", 0) > 0]),
        "total_modules_affected_b": len([m for m, v in impacts_b.items() if v.get("impact_radius", 0) > 0]),
    }


def get_changed_modules(sim_id_a: int, sim_id_b: int) -> list[str]:
    """Return list of module IDs whose impact radius or color class changed between two simulations."""
    diff = get_module_impact_diff(sim_id_a, sim_id_b)
    if "error" in diff:
        return []

    changed = []
    for mod_id, info in diff.get("module_diffs", {}).items():
        if info["radius_delta"] != 0 or info["color_changed"]:
            changed.append(mod_id)
    return sorted(changed)


def _extract_module_impacts(result_json: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Extract per-module impact dict from a result_json blob."""
    impacts = {}
    # Direct 'module_impacts' key
    if "module_impacts" in result_json:
        for entry in result_json["module_impacts"]:
            if isinstance(entry, dict) and "module_id" in entry:
                impacts[entry["module_id"]] = entry
    # Fallback: top-level single-module result
    if not impacts and "module_id" in result_json:
        impacts[result_json["module_id"]] = result_json
    return impacts


def export_history_jsonl(
    module_filter: str | None = None,
    output_path: str | None = None,
) -> int:
    """Export simulation history as JSONL for audit/compliance.

    Each line contains: timestamp, simulation_id, modules, deps, impact_results, recommended_order.

    Args:
        module_filter: optional substring filter on module_snapshot
        output_path: if provided, write to file; otherwise return count only

    Returns:
        Number of records exported.
    """
    init_db()
    conn = sqlite3.connect(get_db_path())

    if module_filter:
        cursor = conn.execute(
            """
            SELECT id, created_at, module_snapshot, deps_snapshot, result_json, graph_snapshot
            FROM simulations
            WHERE module_snapshot LIKE ?
            ORDER BY id ASC
            """,
            (f"%{module_filter}%",),
        )
    else:
        cursor = conn.execute(
            """
            SELECT id, created_at, module_snapshot, deps_snapshot, result_json, graph_snapshot
            FROM simulations
            ORDER BY id ASC
            """
        )

    rows = cursor.fetchall()
    conn.close()

    records_written = 0
    lines = []
    for row in rows:
        sim_id, created_at, module_snapshot, deps_snapshot, result_json, graph_snapshot = row

        modules = json.loads(module_snapshot)
        deps = json.loads(deps_snapshot)
        result = json.loads(result_json)
        graph = json.loads(graph_snapshot)

        # Extract recommended_order from result_json if present
        recommended_order = result.get("recommended_order", [])
        impact_results = {
            "impact_radius": result.get("impact_radius", 0),
            "affected_modules": result.get("affected_modules", []),
            "color_class": result.get("color_class", "unknown"),
            "impact_paths": result.get("impact_paths", []),
        }

        record = {
            "timestamp": created_at,
            "simulation_id": sim_id,
            "modules": modules,
            "deps": deps,
            "impact_results": impact_results,
            "recommended_order": recommended_order,
            "graph_node_count": len(graph.get("nodes", [])) if isinstance(graph, dict) else 0,
        }

        line = json.dumps(record, ensure_ascii=False)
        lines.append(line)
        records_written += 1

    if output_path:
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            for line in lines:
                f.write(line + "\n")

    return records_written


def get_audit_summary(sim_id: int) -> dict[str, Any]:
    """Generate a compliance/audit summary for a simulation.

    Returns a structured dict suitable for 等保 (information security compliance) audit.

    Includes: simulation metadata, module snapshot summary, impact assessment,
    recommended upgrade path, and audit trail timestamps.
    """
    sim = get_simulation(sim_id)
    if not sim:
        return {"error": f"Simulation {sim_id} not found"}

    modules = sim["module_snapshot"]
    deps = sim["deps_snapshot"]
    result = sim["result_json"]
    created_at = sim["created_at"]

    # Count modules by category if available
    category_counts = {}
    for m in modules:
        cat = m.get("category", "unknown")
        category_counts[cat] = category_counts.get(cat, 0) + 1

    # Count dependency types
    critical_deps = sum(1 for d in deps if d.get("criticality") == "critical")
    high_deps = sum(1 for d in deps if d.get("criticality") == "high")

    # Build audit summary
    summary = {
        "audit_id": f"AUD-{sim_id:06d}",
        "simulation_id": sim_id,
        "audit_timestamp": datetime.utcnow().isoformat(),
        "simulation_created_at": created_at,
        "module_summary": {
            "total_module_count": len(modules),
            "category_distribution": category_counts,
            "total_dependency_count": len(deps),
            "critical_dependency_count": critical_deps,
            "high_dependency_count": high_deps,
        },
        "impact_assessment": {
            "primary_module_id": result.get("module_id", "unknown"),
            "impact_radius": result.get("impact_radius", 0),
            "color_class": result.get("color_class", "unknown"),
            "affected_module_count": len(result.get("affected_modules", [])),
            "affected_modules": result.get("affected_modules", []),
        },
        "upgrade_recommendation": {
            "recommended_order": result.get("recommended_order", []),
            "can_gray_modules": [
                m.get("module_id") for m in result.get("recommended_order", [])
                if m.get("can_gray") is True
            ],
            "must_full_modules": [
                m.get("module_id") for m in result.get("recommended_order", [])
                if m.get("can_gray") is False
            ],
        },
        "audit_trail": {
            "db_record_created": created_at,
            "audit_generated_at": datetime.utcnow().isoformat(),
        },
    }

    return summary