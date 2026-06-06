"""M4 CLI integration tests — full end-to-end CLI command tests."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

# Project root for running CLI commands
PROJECT_ROOT = Path(__file__).parent.parent
CLI_MODULE = "src.cli.commands"


def run_cli_command(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    """Run CLI command via python -m and return result.

    Args:
        args: command arguments after 'python -m src.cli.commands'
        cwd: working directory (defaults to PROJECT_ROOT)

    Returns:
        CompletedProcess with returncode, stdout, stderr
    """
    if cwd is None:
        cwd = PROJECT_ROOT

    cmd = [sys.executable, "-m", CLI_MODULE] + args
    result = subprocess.run(
        cmd,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result


class TestSimulateCommand:
    """Tests for the simulate command."""

    def test_simulate_complete_flow(self, tmp_path):
        """Test simulate command with synthetic data completes successfully."""
        # Use sample data from project
        sample_file = PROJECT_ROOT / "data" / "sample_module_graph.json"
        assert sample_file.exists(), f"Sample data not found: {sample_file}"

        # Read sample data
        with open(sample_file, encoding="utf-8") as f:
            sample_data = json.load(f)

        # Write modules and deps as separate files (proper dict format with "modules"/"dependencies" keys)
        modules_file = tmp_path / "modules.json"
        deps_file = tmp_path / "deps.json"
        modules_file.write_text(json.dumps({"modules": sample_data["modules"]}, ensure_ascii=False), encoding="utf-8")
        deps_file.write_text(json.dumps({"dependencies": sample_data["dependencies"]}, ensure_ascii=False), encoding="utf-8")

        output_file = tmp_path / "sim_result.json"

        # Run simulate command
        result = run_cli_command([
            "simulate",
            "--modules-json", str(modules_file),
            "--deps-json", str(deps_file),
            "--output-path", str(output_file),
        ])

        # Verify command succeeded
        assert result.returncode == 0, f"Command failed: {result.stderr}"

        # Verify output file was created
        assert output_file.exists(), "Output file was not created"

        # Verify output is valid JSON
        output_data = json.loads(output_file.read_text(encoding="utf-8"))

        # Verify structure
        assert "simulation_id" in output_data
        assert "total_modules" in output_data
        assert "results" in output_data

        # Verify results contain all modules
        results = output_data["results"]
        assert len(results) == len(sample_data["modules"]), "Not all modules have results"

        # Verify each result has expected fields
        for mod_id, result in results.items():
            assert "module_id" in result
            assert "impact_radius" in result
            assert "color_class" in result
            assert "affected_modules" in result
            assert "affected_count" in result
            # Verify color class is valid
            assert result["color_class"] in ("green", "yellow", "red")

    def test_simulate_single_module(self, tmp_path):
        """Test simulate command with specific module_id."""
        sample_file = PROJECT_ROOT / "data" / "sample_module_graph.json"
        with open(sample_file, encoding="utf-8") as f:
            sample_data = json.load(f)

        modules_file = tmp_path / "modules.json"
        deps_file = tmp_path / "deps.json"
        modules_file.write_text(json.dumps({"modules": sample_data["modules"]}, ensure_ascii=False), encoding="utf-8")
        deps_file.write_text(json.dumps({"dependencies": sample_data["dependencies"]}, ensure_ascii=False), encoding="utf-8")

        output_file = tmp_path / "sim_result.json"

        # Run simulate for single module
        result = run_cli_command([
            "simulate",
            "--modules-json", str(modules_file),
            "--deps-json", str(deps_file),
            "--module-id", "registration",
            "--output-path", str(output_file),
        ])

        assert result.returncode == 0, f"Command failed: {result.stderr}"

        output_data = json.loads(output_file.read_text(encoding="utf-8"))
        results = output_data["results"]

        # Should only have registration module
        assert len(results) == 1
        assert "registration" in results
        assert results["registration"]["impact_radius"] >= 0

    def test_simulate_invalid_module_id(self, tmp_path):
        """Test simulate command with non-existent module_id."""
        sample_file = PROJECT_ROOT / "data" / "sample_module_graph.json"
        with open(sample_file, encoding="utf-8") as f:
            sample_data = json.load(f)

        modules_file = tmp_path / "modules.json"
        deps_file = tmp_path / "deps.json"
        modules_file.write_text(json.dumps({"modules": sample_data["modules"]}, ensure_ascii=False), encoding="utf-8")
        deps_file.write_text(json.dumps({"dependencies": sample_data["dependencies"]}, ensure_ascii=False), encoding="utf-8")

        # Run simulate for non-existent module
        result = run_cli_command([
            "simulate",
            "--modules-json", str(modules_file),
            "--deps-json", str(deps_file),
            "--module-id", "nonexistent_module_xyz",
        ])

        # Should fail with error message
        assert result.returncode != 0
        assert "未找到模块ID" in result.stderr or "错误" in result.stderr


class TestRecommendCommand:
    """Tests for the recommend command."""

    def test_recommend_output_structure(self, tmp_path):
        """Test recommend command outputs correct structure."""
        sample_file = PROJECT_ROOT / "data" / "sample_module_graph.json"
        with open(sample_file, encoding="utf-8") as f:
            sample_data = json.load(f)

        modules_file = tmp_path / "modules.json"
        deps_file = tmp_path / "deps.json"
        modules_file.write_text(json.dumps({"modules": sample_data["modules"]}, ensure_ascii=False), encoding="utf-8")
        deps_file.write_text(json.dumps({"dependencies": sample_data["dependencies"]}, ensure_ascii=False), encoding="utf-8")

        output_file = tmp_path / "recommend_result.json"

        # Run recommend command
        result = run_cli_command([
            "recommend",
            "--modules-json", str(modules_file),
            "--deps-json", str(deps_file),
            "--output-path", str(output_file),
        ])

        assert result.returncode == 0, f"Command failed: {result.stderr}"

        # Verify output is valid JSON
        output_data = json.loads(output_file.read_text(encoding="utf-8"))

        # Verify structure has sequence array
        assert "sequence" in output_data
        assert isinstance(output_data["sequence"], list)
        assert len(output_data["sequence"]) > 0

        # Verify each entry has required fields
        for entry in output_data["sequence"]:
            assert "rank" in entry
            assert "module_id" in entry
            assert "score" in entry
            assert "reason" in entry
            assert "can_gray" in entry
            assert "impact_radius" in entry
            assert "color" in entry

        # Verify summary exists
        assert "summary" in output_data
        summary = output_data["summary"]
        assert "total_modules" in summary
        assert "green_count" in summary
        assert "yellow_count" in summary
        assert "red_count" in summary

    def test_recommend_plain_format(self, tmp_path):
        """Test recommend command with plain text output format."""
        sample_file = PROJECT_ROOT / "data" / "sample_module_graph.json"
        with open(sample_file, encoding="utf-8") as f:
            sample_data = json.load(f)

        modules_file = tmp_path / "modules.json"
        deps_file = tmp_path / "deps.json"
        modules_file.write_text(json.dumps({"modules": sample_data["modules"]}, ensure_ascii=False), encoding="utf-8")
        deps_file.write_text(json.dumps({"dependencies": sample_data["dependencies"]}, ensure_ascii=False), encoding="utf-8")

        output_file = tmp_path / "recommend_plain.txt"

        # Run recommend with plain format
        result = run_cli_command([
            "recommend",
            "--modules-json", str(modules_file),
            "--deps-json", str(deps_file),
            "--format", "plain",
            "--output-path", str(output_file),
        ])

        assert result.returncode == 0, f"Command failed: {result.stderr}"

        # Verify plain text output contains expected content
        content = output_file.read_text(encoding="utf-8")
        assert "推荐上线顺序" in content
        assert "🟢" in content or "🟡" in content or "🔴" in content


class TestHeatmapCommand:
    """Tests for the heatmap command."""

    def test_heatmap_generates_html(self, tmp_path):
        """Test heatmap command generates HTML file."""
        sample_file = PROJECT_ROOT / "data" / "sample_module_graph.json"
        with open(sample_file, encoding="utf-8") as f:
            sample_data = json.load(f)

        modules_file = tmp_path / "modules.json"
        deps_file = tmp_path / "deps.json"
        modules_file.write_text(json.dumps({"modules": sample_data["modules"]}, ensure_ascii=False), encoding="utf-8")
        deps_file.write_text(json.dumps({"dependencies": sample_data["dependencies"]}, ensure_ascii=False), encoding="utf-8")

        output_file = tmp_path / "heatmap.html"

        # Run heatmap command
        result = run_cli_command([
            "heatmap",
            "--modules-json", str(modules_file),
            "--deps-json", str(deps_file),
            "--output-path", str(output_file),
        ])

        assert result.returncode == 0, f"Command failed: {result.stderr}"

        # Verify HTML file was created
        assert output_file.exists(), "Heatmap HTML file was not created"

        # Verify it's a valid HTML file with content
        html_content = output_file.read_text(encoding="utf-8")
        assert len(html_content) > 100, "HTML file is too small"
        assert "<html" in html_content.lower() or "<!DOCTYPE" in html_content.upper()
        assert "模块" in html_content or "module" in html_content.lower()

    def test_heatmap_default_filename(self, tmp_path):
        """Test heatmap uses default filename when not specified."""
        sample_file = PROJECT_ROOT / "data" / "sample_module_graph.json"
        with open(sample_file, encoding="utf-8") as f:
            sample_data = json.load(f)

        modules_file = tmp_path / "modules.json"
        deps_file = tmp_path / "deps.json"
        modules_file.write_text(json.dumps({"modules": sample_data["modules"]}, ensure_ascii=False), encoding="utf-8")
        deps_file.write_text(json.dumps({"dependencies": sample_data["dependencies"]}, ensure_ascii=False), encoding="utf-8")

        # Run heatmap without output path - must run from project root so module is found
        result = run_cli_command([
            "heatmap",
            "--modules-json", str(modules_file),
            "--deps-json", str(deps_file),
        ], cwd=PROJECT_ROOT)

        assert result.returncode == 0, f"Command failed: {result.stderr}"

        # Should create heatmap.html in project root (current working directory)
        default_file = PROJECT_ROOT / "heatmap.html"
        try:
            assert default_file.exists(), "Default heatmap.html was not created"
        finally:
            # Clean up the generated file
            if default_file.exists():
                default_file.unlink()


class TestExportCommand:
    """Tests for the export command."""

    def test_export_generates_jsonl(self, tmp_path):
        """Test export command generates valid JSONL."""
        sample_file = PROJECT_ROOT / "data" / "sample_module_graph.json"
        with open(sample_file, encoding="utf-8") as f:
            sample_data = json.load(f)

        # Create a simulate result JSON first
        sim_result = {
            "simulation_id": "test_sim_001",
            "timestamp": "2026-06-06T10:00:00",
            "total_modules": len(sample_data["modules"]),
            "results": {}
        }

        # Add some test results
        for mod in sample_data["modules"]:
            sim_result["results"][mod["id"]] = {
                "module_id": mod["id"],
                "impact_radius": 3,
                "color_class": "yellow",
                "affected_modules": ["module_a", "module_b"],
                "affected_count": 2,
            }

        result_json = tmp_path / "result.json"
        result_json.write_text(json.dumps(sim_result, ensure_ascii=False), encoding="utf-8")

        output_file = tmp_path / "history.jsonl"

        # Run export command
        result = run_cli_command([
            "export",
            "--result-json", str(result_json),
            "--output-path", str(output_file),
        ])

        assert result.returncode == 0, f"Command failed: {result.stderr}"

        # Verify JSONL file was created
        assert output_file.exists(), "JSONL file was not created"

        # Verify it's valid JSONL (one JSON object per line)
        content = output_file.read_text(encoding="utf-8")
        lines = [line.strip() for line in content.split("\n") if line.strip()]
        assert len(lines) >= 1, "No records in JSONL file"

        for line in lines:
            record = json.loads(line)
            assert "timestamp" in record
            assert "simulation_id" in record

    def test_export_jsonl_format_integrity(self, tmp_path):
        """Test export creates properly formatted JSONL (one record per line)."""
        sample_file = PROJECT_ROOT / "data" / "sample_module_graph.json"
        with open(sample_file, encoding="utf-8") as f:
            sample_data = json.load(f)

        sim_result = {
            "simulation_id": "test_sim_format",
            "timestamp": "2026-06-06T12:00:00",
            "total_modules": 5,
            "results": {"module1": {"impact_radius": 1}},
        }

        result_json = tmp_path / "result.json"
        result_json.write_text(json.dumps(sim_result, ensure_ascii=False), encoding="utf-8")

        output_file = tmp_path / "test_format.jsonl"

        # Run export
        result = run_cli_command([
            "export",
            "--result-json", str(result_json),
            "--output-path", str(output_file),
        ])

        assert result.returncode == 0, f"Command failed: {result.stderr}"

        # Verify each line is valid JSON
        content = output_file.read_text(encoding="utf-8")
        lines = [line.strip() for line in content.split("\n") if line.strip()]

        for i, line in enumerate(lines):
            try:
                json.loads(line)
            except json.JSONDecodeError as e:
                pytest.fail(f"Line {i+1} is not valid JSON: {e}")


class TestErrorHandling:
    """Tests for CLI error handling."""

    def test_nonexistent_modules_file(self, tmp_path):
        """Test CLI handles missing modules file gracefully."""
        nonexistent = str(tmp_path / "nonexistent_modules.json")

        result = run_cli_command([
            "simulate",
            "--modules-json", nonexistent,
            "--deps-json", str(tmp_path / "deps.json"),
        ])

        assert result.returncode != 0
        assert "不存在" in result.stderr or "错误" in result.stderr

    def test_nonexistent_deps_file(self, tmp_path):
        """Test CLI handles missing deps file gracefully."""
        sample_file = PROJECT_ROOT / "data" / "sample_module_graph.json"
        with open(sample_file, encoding="utf-8") as f:
            sample_data = json.load(f)

        modules_file = tmp_path / "modules.json"
        modules_file.write_text(json.dumps(sample_data["modules"], ensure_ascii=False), encoding="utf-8")

        nonexistent = str(tmp_path / "nonexistent_deps.json")

        result = run_cli_command([
            "simulate",
            "--modules-json", str(modules_file),
            "--deps-json", nonexistent,
        ])

        assert result.returncode != 0
        assert "不存在" in result.stderr or "错误" in result.stderr

    def test_invalid_json_format(self, tmp_path):
        """Test CLI handles invalid JSON file gracefully."""
        invalid_file = tmp_path / "invalid.json"
        invalid_file.write_text("{ this is not valid json }", encoding="utf-8")

        result = run_cli_command([
            "simulate",
            "--modules-json", str(invalid_file),
            "--deps-json", str(invalid_file),
        ])

        assert result.returncode != 0
        assert "格式无效" in result.stderr or "错误" in result.stderr

    def test_recommend_missing_file(self, tmp_path):
        """Test recommend command handles missing file gracefully."""
        nonexistent = str(tmp_path / "nonexistent.json")

        result = run_cli_command([
            "recommend",
            "--modules-json", nonexistent,
            "--deps-json", str(tmp_path / "deps.json"),
        ])

        assert result.returncode != 0

    def test_heatmap_missing_file(self, tmp_path):
        """Test heatmap command handles missing file gracefully."""
        nonexistent = str(tmp_path / "nonexistent.json")

        result = run_cli_command([
            "heatmap",
            "--modules-json", nonexistent,
            "--deps-json", str(tmp_path / "deps.json"),
        ])

        assert result.returncode != 0

    def test_export_missing_result_file(self, tmp_path):
        """Test export command handles missing result file gracefully."""
        nonexistent = str(tmp_path / "nonexistent_result.json")

        result = run_cli_command([
            "export",
            "--result-json", nonexistent,
        ])

        assert result.returncode != 0
        assert "不存在" in result.stderr or "错误" in result.stderr


class TestHelpCommand:
    """Tests for CLI help output."""

    def test_simulate_help(self):
        """Test simulate command --help works."""
        result = run_cli_command(["simulate", "--help"])
        assert result.returncode == 0
        assert "--modules-json" in result.stdout
        assert "--deps-json" in result.stdout

    def test_recommend_help(self):
        """Test recommend command --help works."""
        result = run_cli_command(["recommend", "--help"])
        assert result.returncode == 0
        assert "--modules-json" in result.stdout
        assert "--format" in result.stdout

    def test_heatmap_help(self):
        """Test heatmap command --help works."""
        result = run_cli_command(["heatmap", "--help"])
        assert result.returncode == 0
        assert "--modules-json" in result.stdout

    def test_export_help(self):
        """Test export command --help works."""
        result = run_cli_command(["export", "--help"])
        assert result.returncode == 0
        assert "--result-json" in result.stdout

    def test_history_help(self):
        """Test history command --help works."""
        result = run_cli_command(["history", "--help"])
        assert result.returncode == 0
        assert "--limit" in result.stdout