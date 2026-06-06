"""M5: REST API layer — FastAPI routes."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any

import networkx as nx
from fastapi import FastAPI, HTTPException, status
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field, ValidationError

from src.api.auth import APIKeyAuthMiddleware, get_api_key

# Pydantic models for /simulate


class ModuleInput(BaseModel):
    """Single module in simulate request."""

    id: str = Field(..., description="模块唯一标识")
    name: str = Field(..., description="模块显示名称")
    category: str = Field(default="unknown", description="模块类别")
    status: str = Field(default="active", description="模块状态")
    impact_radius: int = Field(default=0, description="预设影响半径")
    metadata: dict[str, Any] = Field(default_factory=dict)


class DependencyInput(BaseModel):
    """Single dependency edge in simulate request."""

    from_module_id: str = Field(..., validation_alias="from", description="起始模块ID")
    to_module_id: str = Field(..., validation_alias="to", description="目标模块ID")
    delay_ms: int = Field(default=0, description="延迟毫秒数")
    criticality: str = Field(default="normal", description="关键程度")


class SimulateRequest(BaseModel):
    """Request body for POST /simulate."""

    modules: list[ModuleInput] = Field(..., description="模块列表")
    dependencies: list[DependencyInput] = Field(..., description="依赖关系列表")
    module_id: str = Field(..., description="故障模块ID")


class ImpactPathItem(BaseModel):
    """Single impact path in response."""

    from_module: str
    to_module: str
    path_nodes: list[str]


class SimulateResponse(BaseModel):
    """Response body for POST /simulate."""

    module_id: str
    impact_radius: int
    affected_modules: list[str]
    impact_paths: list[dict[str, Any]]
    color_class: str


# Runtime metrics (in-memory, reset on restart)
_simulation_count = 0
_graph_node_count = 0


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize runtime state on startup."""
    global _simulation_count, _graph_node_count
    _simulation_count = 0
    _graph_node_count = 0
    yield


app = FastAPI(
    title="HIS Upgrade Sandbox Simulator",
    lifespan=lifespan,
)

# Register API key authentication middleware
# If API_KEY is not set, authentication is disabled (development mode)
api_key = get_api_key()
app.add_middleware(APIKeyAuthMiddleware, api_key=api_key)


@app.get("/health")
def health():
    """Health check endpoint."""
    return JSONResponse(
        content={"status": "ok", "service": "his-upgrade-sandbox-simulator"}
    )


@app.get("/ready")
def ready():
    """Readiness check: NetworkX and SQLite availability."""
    checks = {"networkx": False, "sqlite": False}

    # Check NetworkX
    try:
        g = nx.DiGraph()
        g.add_node("__health_check__")
        checks["networkx"] = True
    except Exception:
        pass

    # Check SQLite connection
    db_path = os.getenv("DB_PATH", "./data/sandbox_history.db")
    try:
        import sqlite3

        conn = sqlite3.connect(db_path, timeout=1.0)
        conn.execute("SELECT 1")
        conn.close()
        checks["sqlite"] = True
    except Exception:
        pass

    all_ready = all(checks.values())
    status_code = 200 if all_ready else 503
    return JSONResponse(
        content={"ready": all_ready, "checks": checks}, status_code=status_code
    )


@app.get("/metrics")
def metrics():
    """Runtime metrics: simulation count, graph node count."""
    return JSONResponse(
        content={
            "simulation_count": _simulation_count,
            "graph_node_count": _graph_node_count,
        }
    )


@app.post("/simulate", response_model=SimulateResponse)
def simulate(req: SimulateRequest):
    """Run impact simulation for a given module failure.

    Accepts module list + dependency list + target module_id,
    computes impact radius, affected modules, propagation paths,
    and returns a color-classified risk assessment.
    """
    # Convert request models to core types
    from src.core.graph_builder import (
        DependencyEdge,
        HisDiGraphBuilder,
        ModuleInfo,
    )
    from src.core.propagation_engine import ImpactColorClassifier, ImpactPropagationEngine

    modules = [
        ModuleInfo(
            id=m.id,
            name=m.name,
            category=m.category,
            status=m.status,
            impact_radius=m.impact_radius,
            metadata=m.metadata,
        )
        for m in req.modules
    ]
    dependencies = [
        DependencyEdge(
            from_module_id=d.from_module_id,
            to_module_id=d.to_module_id,
            delay_ms=d.delay_ms,
            criticality=d.criticality,
        )
        for d in req.dependencies
    ]

    # Build graph
    graph_builder = HisDiGraphBuilder()
    graph_builder.build_graph(modules, dependencies)
    graph = graph_builder.graph

    # Validate module_id exists
    if req.module_id not in graph:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"module_id '{req.module_id}' not found in provided modules list",
        )

    # Compute impact
    engine = ImpactPropagationEngine()
    engine.set_graph(graph)

    impact_radius = engine.compute_impact_radius(req.module_id)
    affected_modules = sorted(engine.compute_impact_set(req.module_id))
    impact_paths = engine.compute_impact_path(req.module_id)

    # Classify color
    classifier = ImpactColorClassifier()
    color_class = classifier.classify_module(req.module_id, impact_radius)

    # Update metrics
    global _simulation_count, _graph_node_count
    _simulation_count += 1
    _graph_node_count = graph.number_of_nodes()

    return SimulateResponse(
        module_id=req.module_id,
        impact_radius=impact_radius,
        affected_modules=affected_modules,
        impact_paths=[p for p in impact_paths],
        color_class=color_class,
    )


class RecommendPathRequest(BaseModel):
    """Request body for POST /recommend-path."""

    modules: list[ModuleInput] = Field(..., description="模块列表")
    dependencies: list[DependencyInput] = Field(..., description="依赖关系列表")


class RecommendPathResponse(BaseModel):
    """Response body for POST /recommend-path."""

    recommended_order: list[dict[str, Any]]


@app.post("/recommend-path", response_model=RecommendPathResponse)
def recommend_path(req: RecommendPathRequest):
    """Recommend minimal-risk upgrade order for HIS modules.

    Accepts module list + dependency list, computes impact classification
    for each module, then returns a topologically-sorted upgrade sequence
    with risk colors and gray-scale decisions.
    """
    from src.core.graph_builder import (
        DependencyEdge,
        HisDiGraphBuilder,
        ModuleInfo,
    )
    from src.core.path_recommender import PathRecommender
    from src.core.propagation_engine import ImpactColorClassifier, ImpactPropagationEngine

    modules = [
        ModuleInfo(
            id=m.id,
            name=m.name,
            category=m.category,
            status=m.status,
            impact_radius=m.impact_radius,
            metadata=m.metadata,
        )
        for m in req.modules
    ]
    dependencies = [
        DependencyEdge(
            from_module_id=d.from_module_id,
            to_module_id=d.to_module_id,
            delay_ms=d.delay_ms,
            criticality=d.criticality,
        )
        for d in req.dependencies
    ]

    # Build graph
    graph_builder = HisDiGraphBuilder()
    graph_builder.build_graph(modules, dependencies)
    graph = graph_builder.graph

    # Compute impact classifications for all modules
    engine = ImpactPropagationEngine()
    engine.set_graph(graph)
    classifier = ImpactColorClassifier()
    classifications = classifier.classify_all_modules(graph, modules)

    # Compute safe upgrade order
    recommender = PathRecommender()
    recommender.set_context(graph, modules, classifications)
    ordered = recommender.compute_safe_upgrade_order()

    # Format result
    formatted = recommender.format_recommendation_result(ordered, modules, classifications)

    return RecommendPathResponse(recommended_order=formatted["sequence"])


class HeatmapRequest(BaseModel):
    """Request body for POST /heatmap."""

    modules: list[ModuleInput] = Field(..., description="模块列表")
    dependencies: list[DependencyInput] = Field(..., description="依赖关系列表")


@app.post("/heatmap")
def heatmap(req: HeatmapRequest, module_filter: str | None = None):
    """Generate HTML heatmap for HIS module impacts.

    Accepts module list + dependency list,
    returns self-contained HTML heatmap visualization.
    Optional module_filter restricts output to matching modules.
    """
    from src.core.graph_builder import (
        DependencyEdge,
        HisDiGraphBuilder,
        ModuleInfo,
    )
    from src.core.propagation_engine import HeatmapGenerator, ImpactColorClassifier, ImpactPropagationEngine

    modules = [
        ModuleInfo(
            id=m.id,
            name=m.name,
            category=m.category,
            status=m.status,
            impact_radius=m.impact_radius,
            metadata=m.metadata,
        )
        for m in req.modules
    ]
    dependencies = [
        DependencyEdge(
            from_module_id=d.from_module_id,
            to_module_id=d.to_module_id,
            delay_ms=d.delay_ms,
            criticality=d.criticality,
        )
        for d in req.dependencies
    ]

    # Build graph
    graph_builder = HisDiGraphBuilder()
    graph_builder.build_graph(modules, dependencies)
    graph = graph_builder.graph

    # Compute impact classifications for all modules
    engine = ImpactPropagationEngine()
    engine.set_graph(graph)
    classifier = ImpactColorClassifier()
    classifications = classifier.classify_all_modules(graph, modules)

    # Apply module filter if provided
    if module_filter:
        filtered_modules = [
            mod for mod in modules
            if module_filter.lower() in mod.id.lower() or module_filter.lower() in mod.name.lower()
        ]
    else:
        filtered_modules = modules

    # Generate heatmap HTML
    heatmap_gen = HeatmapGenerator()
    html_content = heatmap_gen.generate_heatmap_html(filtered_modules, classifications)

    return HTMLResponse(content=html_content)


# Internal helpers for other modules to call
def increment_simulation_count():
    """Increment the simulation counter."""
    global _simulation_count
    _simulation_count += 1


def set_graph_node_count(count: int):
    """Set the current graph node count."""
    global _graph_node_count
    _graph_node_count = count


# ---- /history endpoints ----


class HistoryQuery(BaseModel):
    """Query parameters for GET /history."""

    limit: int = Field(default=50, ge=1, le=200)
    offset: int = Field(default=0, ge=0)
    module_filter: str | None = Field(default=None)


@app.get("/history")
def get_history(
    limit: int = 50,
    offset: int = 0,
    module_filter: str | None = None,
):
    """List simulation history records with pagination."""
    from src.persistence.history_store import list_simulations

    records = list_simulations(
        limit=limit,
        offset=offset,
        module_filter=module_filter,
    )
    return JSONResponse(content={"records": records, "limit": limit, "offset": offset})


@app.get("/history/{simulation_id}")
def get_history_detail(simulation_id: int):
    """Fetch a single simulation by id."""
    from src.persistence.history_store import get_simulation

    record = get_simulation(simulation_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"simulation_id {simulation_id} not found",
        )
    return JSONResponse(content=record)


# ---- /publish-sandbox and /sandbox endpoints ----


class PublishSandboxRequest(BaseModel):
    """Request body for POST /publish-sandbox."""

    modules: list[ModuleInput] = Field(..., description="模块列表")
    dependencies: list[DependencyInput] = Field(..., description="依赖关系列表")
    simulation_id: int | None = Field(default=None, description="关联推演ID")
    title: str = Field(default="HIS升级沙盘推演", description="推演标题")
    notes: str = Field(default="", description="备注说明")


@app.post("/publish-sandbox", response_model=SimulateResponse)
def publish_sandbox(req: PublishSandboxRequest):
    """Publish a shareable HTML sandbox page.

    Accepts module list + dependency list, computes impact classification
    for each module, generates a self-contained HTML page, and stores it
    linked to the simulation record.
    """
    from src.core.graph_builder import (
        DependencyEdge,
        HisDiGraphBuilder,
        ModuleInfo,
    )
    from src.core.propagation_engine import HeatmapGenerator, ImpactColorClassifier, ImpactPropagationEngine
    from src.persistence.history_store import get_simulation, save_simulation, update_published_html

    modules = [
        ModuleInfo(
            id=m.id,
            name=m.name,
            category=m.category,
            status=m.status,
            impact_radius=m.impact_radius,
            metadata=m.metadata,
        )
        for m in req.modules
    ]
    dependencies = [
        DependencyEdge(
            from_module_id=d.from_module_id,
            to_module_id=d.to_module_id,
            delay_ms=d.delay_ms,
            criticality=d.criticality,
        )
        for d in req.dependencies
    ]

    # Build graph
    graph_builder = HisDiGraphBuilder()
    graph_builder.build_graph(modules, dependencies)
    graph = graph_builder.graph

    # Compute impact classifications for all modules
    engine = ImpactPropagationEngine()
    engine.set_graph(graph)
    classifier = ImpactColorClassifier()
    classifications = classifier.classify_all_modules(graph, modules)

    # Generate self-contained HTML sandbox page
    heatmap_gen = HeatmapGenerator()
    heatmap_html = heatmap_gen.generate_heatmap_html(modules, classifications)

    # Build the full shareable page
    module_list_html = ""
    for mod in modules:
        cls = classifications.get(mod.id, {})
        color = cls.get("color_class", "unknown")
        radius = cls.get("impact_radius", 0)
        module_list_html += (
            f'<tr><td>{mod.id}</td><td>{mod.name}</td>'
            f'<td>{mod.category}</td><td class="color-{color}">{color}</td>'
            f'<td>{radius}</td></tr>\n'
        )

    published_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>{req.title}</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 2rem; }}
h1 {{ color: #333; }}
table {{ border-collapse: collapse; width: 100%; max-width: 900px; }}
th, td {{ border: 1px solid #ccc; padding: 0.5rem; text-align: left; }}
th {{ background: #f5f5f5; }}
.color-green {{ background: #d4edda; color: #155724; }}
.color-yellow {{ background: #fff3cd; color: #856404; }}
.color-red {{ background: #f8d7da; color: #721c24; }}
.footer {{ margin-top: 2rem; color: #666; font-size: 0.9rem; }}
</style>
</head>
<body>
<h1>{req.title}</h1>
<p><strong>备注：</strong>{req.notes}</p>
<h2>模块影响热力图</h2>
<table>
<thead><tr><th>模块ID</th><th>名称</th><th>类别</th><th>颜色</th><th>影响半径</th></tr></thead>
<tbody>
{module_list_html}
</tbody>
</table>
<h3>详细热力图</h3>
{heatmap_html}
<div class="footer">
<p>生成时间：{datetime.utcnow().isoformat()} | HIS升级沙盘推演模拟器</p>
</div>
</body>
</html>"""

    # Save to SQLite
    result_for_store = {
        "color_class": "published",
        "impact_radius": 0,
        "affected_modules": [],
        "impact_paths": [],
    }
    sim_id = save_simulation(
        module_snapshot=[m.model_dump() for m in req.modules],
        deps_snapshot=[d.model_dump() for d in req.dependencies],
        graph_snapshot={"node_count": graph.number_of_nodes()},
        result_json=result_for_store,
        published_html=published_html,
    )

    # If simulation_id was provided, link the HTML to it
    if req.simulation_id is not None:
        update_published_html(req.simulation_id, published_html)

    return SimulateResponse(
        module_id="published",
        impact_radius=0,
        affected_modules=[],
        impact_paths=[],
        color_class="published",
    )


@app.get("/sandbox/{simulation_id}")
def get_sandbox(simulation_id: int):
    """Fetch the published HTML sandbox for a simulation."""
    from src.persistence.history_store import get_simulation

    record = get_simulation(simulation_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"simulation_id {simulation_id} not found",
        )
    published_html = record.get("published_html")
    if not published_html:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No published sandbox for simulation_id {simulation_id}",
        )
    return HTMLResponse(content=published_html)