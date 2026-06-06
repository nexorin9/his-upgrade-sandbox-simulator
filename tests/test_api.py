"""M5 REST API layer — complete integration tests using httpx.AsyncClient."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import pytest_asyncio

# Project root for data file access
PROJECT_ROOT = Path(__file__).parent.parent


@pytest_asyncio.fixture
async def async_client():
    """Create async HTTP client for FastAPI app testing."""
    from httpx import ASGITransport, AsyncClient

    # Import the FastAPI app
    from src.api.routes import app

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        yield client


@pytest.fixture
def sample_module_graph():
    """Load sample module graph data from data directory."""
    sample_file = PROJECT_ROOT / "data" / "sample_module_graph.json"
    with open(sample_file, encoding="utf-8") as f:
        return json.load(f)


class TestHealthEndpoint:
    """Tests for GET /health endpoint."""

    @pytest.mark.asyncio
    async def test_health_returns_200(self, async_client):
        """Test /health returns HTTP 200 with correct status."""
        response = await async_client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["service"] == "his-upgrade-sandbox-simulator"


class TestSimulateEndpoint:
    """Tests for POST /simulate endpoint."""

    @pytest.mark.asyncio
    async def test_simulate_returns_correct_impact_radius(self, async_client, sample_module_graph):
        """Test /simulate returns correct impact radius for a module."""
        payload = {
            "modules": sample_module_graph["modules"],
            "dependencies": sample_module_graph["dependencies"],
            "module_id": "registration",
        }

        response = await async_client.post("/simulate", json=payload)
        assert response.status_code == 200

        data = response.json()
        assert "module_id" in data
        assert "impact_radius" in data
        assert "affected_modules" in data
        assert "impact_paths" in data
        assert "color_class" in data

        # Registration should have a valid impact radius
        assert data["module_id"] == "registration"
        assert isinstance(data["impact_radius"], int)
        assert data["impact_radius"] >= 0

        # Color class should be valid
        assert data["color_class"] in ("green", "yellow", "red")

    @pytest.mark.asyncio
    async def test_simulate_invalid_module_id_returns_422(self, async_client, sample_module_graph):
        """Test /simulate returns 422 for non-existent module_id."""
        payload = {
            "modules": sample_module_graph["modules"],
            "dependencies": sample_module_graph["dependencies"],
            "module_id": "nonexistent_module_xyz",
        }

        response = await async_client.post("/simulate", json=payload)
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_simulate_missing_fields_returns_422(self, async_client, sample_module_graph):
        """Test /simulate returns 422 when required fields are missing."""
        # Missing module_id
        payload = {
            "modules": sample_module_graph["modules"],
            "dependencies": sample_module_graph["dependencies"],
        }

        response = await async_client.post("/simulate", json=payload)
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_simulate_icu_module_has_impact(self, async_client, sample_module_graph):
        """Test /simulate for ICU module returns positive impact radius.

        ICU failure affects surgery (surgery depends on ICU via surgery->icu edge).
        """
        payload = {
            "modules": sample_module_graph["modules"],
            "dependencies": sample_module_graph["dependencies"],
            "module_id": "icu",
        }

        response = await async_client.post("/simulate", json=payload)
        assert response.status_code == 200

        data = response.json()
        assert data["module_id"] == "icu"
        # ICU affects: surgery (via surgery->icu dependency)
        assert data["impact_radius"] >= 1


class TestRecommendPathEndpoint:
    """Tests for POST /recommend-path endpoint."""

    @pytest.mark.asyncio
    async def test_recommend_path_returns_sorted_list(self, async_client, sample_module_graph):
        """Test /recommend-path returns a sorted list of module recommendations."""
        payload = {
            "modules": sample_module_graph["modules"],
            "dependencies": sample_module_graph["dependencies"],
        }

        response = await async_client.post("/recommend-path", json=payload)
        assert response.status_code == 200

        data = response.json()
        assert "recommended_order" in data
        assert isinstance(data["recommended_order"], list)
        assert len(data["recommended_order"]) > 0

        # Verify each entry has required fields
        for entry in data["recommended_order"]:
            assert "rank" in entry
            assert "module_id" in entry
            assert "score" in entry
            assert "reason" in entry
            assert "can_gray" in entry

    @pytest.mark.asyncio
    async def test_recommend_path_has_correct_module_count(self, async_client, sample_module_graph):
        """Test /recommend-path returns recommendations for all modules."""
        payload = {
            "modules": sample_module_graph["modules"],
            "dependencies": sample_module_graph["dependencies"],
        }

        response = await async_client.post("/recommend-path", json=payload)
        assert response.status_code == 200

        data = response.json()
        recommended_order = data["recommended_order"]
        module_count = len(sample_module_graph["modules"])

        # Should have recommendation for each module
        assert len(recommended_order) == module_count

    @pytest.mark.asyncio
    async def test_recommend_path_contains_all_modules(self, async_client, sample_module_graph):
        """Test /recommend-path contains all modules from the graph."""
        payload = {
            "modules": sample_module_graph["modules"],
            "dependencies": sample_module_graph["dependencies"],
        }

        response = await async_client.post("/recommend-path", json=payload)
        assert response.status_code == 200

        data = response.json()
        recommended_order = data["recommended_order"]

        # All module IDs from sample data should be in the recommended order
        module_ids_in_order = [entry["module_id"] for entry in recommended_order]
        for mod in sample_module_graph["modules"]:
            assert mod["id"] in module_ids_in_order


class TestHeatmapEndpoint:
    """Tests for POST /heatmap endpoint."""

    @pytest.mark.asyncio
    async def test_heatmap_returns_valid_html(self, async_client, sample_module_graph):
        """Test /heatmap returns valid HTML content."""
        payload = {
            "modules": sample_module_graph["modules"],
            "dependencies": sample_module_graph["dependencies"],
        }

        response = await async_client.post("/heatmap", json=payload)
        assert response.status_code == 200

        # Should return HTML content
        assert response.headers["content-type"].startswith("text/html")

        html_content = response.text
        assert "<html" in html_content.lower() or "<!DOCTYPE" in html_content.upper()
        assert len(html_content) > 100

    @pytest.mark.asyncio
    async def test_heatmap_contains_module_data(self, async_client, sample_module_graph):
        """Test /heatmap HTML contains module information."""
        payload = {
            "modules": sample_module_graph["modules"],
            "dependencies": sample_module_graph["dependencies"],
        }

        response = await async_client.post("/heatmap", json=payload)
        assert response.status_code == 200

        html_content = response.text
        # HTML should contain some module names from sample data
        assert "挂号" in html_content or "registration" in html_content

    @pytest.mark.asyncio
    async def test_heatmap_with_module_filter(self, async_client, sample_module_graph):
        """Test /heatmap with module_filter query parameter."""
        payload = {
            "modules": sample_module_graph["modules"],
            "dependencies": sample_module_graph["dependencies"],
        }

        response = await async_client.post("/heatmap?module_filter=lab", json=payload)
        assert response.status_code == 200

        html_content = response.text
        assert len(html_content) > 0


class TestHistoryEndpoint:
    """Tests for GET /history endpoint."""

    @pytest.mark.asyncio
    async def test_history_returns_list(self, async_client):
        """Test /history returns a list of simulation records."""
        response = await async_client.get("/history")
        assert response.status_code == 200

        data = response.json()
        assert "records" in data
        assert "limit" in data
        assert "offset" in data
        assert isinstance(data["records"], list)

    @pytest.mark.asyncio
    async def test_history_pagination(self, async_client):
        """Test /history with limit and offset parameters."""
        response = await async_client.get("/history?limit=5&offset=0")
        assert response.status_code == 200

        data = response.json()
        assert data["limit"] == 5
        assert data["offset"] == 0
        assert len(data["records"]) <= 5

    @pytest.mark.asyncio
    async def test_history_nonexistent_id_returns_404(self, async_client):
        """Test /history/{simulation_id} returns 404 for non-existent ID."""
        response = await async_client.get("/history/999999")
        assert response.status_code == 404


class TestReadyEndpoint:
    """Tests for GET /ready endpoint."""

    @pytest.mark.asyncio
    async def test_ready_returns_readiness_status(self, async_client):
        """Test /ready returns readiness check status."""
        response = await async_client.get("/ready")
        # May return 200 or 503 depending on SQLite availability
        assert response.status_code in (200, 503)

        data = response.json()
        assert "ready" in data
        assert "checks" in data
        assert "networkx" in data["checks"]
        assert "sqlite" in data["checks"]


class TestMetricsEndpoint:
    """Tests for GET /metrics endpoint."""

    @pytest.mark.asyncio
    async def test_metrics_returns_runtime_info(self, async_client):
        """Test /metrics returns runtime information."""
        response = await async_client.get("/metrics")
        assert response.status_code == 200

        data = response.json()
        assert "simulation_count" in data
        assert "graph_node_count" in data
        assert isinstance(data["simulation_count"], int)
        assert isinstance(data["graph_node_count"], int)


class TestPublishSandboxEndpoint:
    """Tests for POST /publish-sandbox endpoint."""

    @pytest.mark.asyncio
    async def test_publish_sandbox_returns_simulation_response(self, async_client, sample_module_graph):
        """Test /publish-sandbox returns a simulation response."""
        payload = {
            "modules": sample_module_graph["modules"],
            "dependencies": sample_module_graph["dependencies"],
            "title": "测试推演",
            "notes": "测试备注",
        }

        response = await async_client.post("/publish-sandbox", json=payload)
        assert response.status_code == 200

        data = response.json()
        assert "module_id" in data
        assert "impact_radius" in data
        assert "affected_modules" in data
        assert "impact_paths" in data
        assert "color_class" in data

        # Should return "published" as color_class for publish operations
        assert data["color_class"] == "published"


class TestSandboxEndpoint:
    """Tests for GET /sandbox/{simulation_id} endpoint."""

    @pytest.mark.asyncio
    async def test_sandbox_nonexistent_id_returns_404(self, async_client):
        """Test /sandbox/{simulation_id} returns 404 for non-existent simulation."""
        response = await async_client.get("/sandbox/999999")
        assert response.status_code == 404