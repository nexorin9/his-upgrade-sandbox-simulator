"""M4: CLI interface layer — Typer CLI commands for HIS upgrade sandbox simulation."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated, Optional

import typer
import networkx as nx

# Import core modules
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from src.core.graph_builder import (
    ModuleGraphParser,
    DependencyParser,
    HisDiGraphBuilder,
)
from src.core.propagation_engine import (
    ImpactPropagationEngine,
    ImpactColorClassifier,
)


app = typer.Typer(
    name="his-upgrade-sandbox",
    help="HIS升级沙盘推演模拟器 — 模拟模块替换的影响传播",
)


def _load_json_file(file_path: str, description: str) -> dict:
    """Load and parse a JSON file with friendly error handling.

    Args:
        file_path: path to JSON file
        description: description for error message (e.g. "modules file")

    Returns:
        Parsed JSON dict

    Raises:
        SystemExit: if file doesn't exist or is invalid JSON
    """
    path = Path(file_path)
    if not path.exists():
        typer.secho(
            f"错误：{description}不存在 ({file_path})",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        typer.secho(
            f"错误：{description}格式无效 — {e}",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)


@app.command()
def simulate(
    modules_json: Annotated[str, typer.Option(
        "--modules-json",
        "-m",
        help="模块定义JSON文件路径",
    )],
    deps_json: Annotated[str, typer.Option(
        "--deps-json",
        "-d",
        help="依赖关系JSON文件路径",
    )],
    module_id: Annotated[Optional[str], typer.Option(
        "--module-id",
        "-i",
        help="要模拟的故障模块ID（不指定则分析所有模块）",
    )] = None,
    output_path: Annotated[Optional[str], typer.Option(
        "--output-path",
        "-o",
        help="结果输出文件路径（不指定则输出到stdout）",
    )] = None,
) -> None:
    """模拟指定模块故障的影响传播。

    读取模块定义和依赖关系，计算影响半径，输出JSON格式结果。
    """
    # Load input files
    modules_data = _load_json_file(modules_json, "模块定义文件")
    deps_data = _load_json_file(deps_json, "依赖关系文件")

    # Parse modules and dependencies
    parser = ModuleGraphParser()
    dep_parser = DependencyParser()

    modules = parser.parse(modules_data)
    dependencies = dep_parser.parse(deps_data)

    # Build graph
    builder = HisDiGraphBuilder()
    builder.build_graph(modules, dependencies)
    graph = builder.graph

    # Compute impact for each module
    engine = ImpactPropagationEngine()
    classifier = ImpactColorClassifier()

    results = {}
    target_modules = [m.id for m in modules]

    # If module_id specified, only compute for that module
    if module_id is not None:
        if module_id not in graph:
            typer.secho(
                f"错误：未找到模块ID '{module_id}'",
                fg=typer.colors.RED,
                err=True,
            )
            raise typer.Exit(code=1)
        target_modules = [module_id]

    for mod_id in target_modules:
        radius = engine.set_graph(graph).compute_impact_radius(mod_id)
        color = classifier.classify_module(mod_id, radius)
        affected = engine.compute_impact_set(mod_id)
        paths = engine.compute_impact_path(mod_id)

        results[mod_id] = {
            "module_id": mod_id,
            "module_name": next((m.name for m in modules if m.id == mod_id), mod_id),
            "impact_radius": radius,
            "color_class": color,
            "color_description": classifier.get_color_description(color),
            "affected_modules": sorted(affected),
            "affected_count": len(affected),
            "impact_paths": paths,
        }

    # Prepare output
    output_obj = {
        "simulation_id": f"sim_{Path(modules_json).stem}",
        "total_modules": len(modules),
        "results": results,
    }

    output_json = json.dumps(output_obj, ensure_ascii=False, indent=2)

    if output_path:
        output_file = Path(output_path)
        output_file.parent.mkdir(parents=True, exist_ok=True)
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(output_json)
        typer.secho(
            f"结果已保存到: {output_path}",
            fg=typer.colors.GREEN,
        )
    else:
        typer.echo(output_json)


@app.command()
def recommend(
    modules_json: Annotated[str, typer.Option(
        "--modules-json",
        "-m",
        help="模块定义JSON文件路径",
    )],
    deps_json: Annotated[str, typer.Option(
        "--deps-json",
        "-d",
        help="依赖关系JSON文件路径",
    )] = None,
    format: Annotated[str, typer.Option(
        "--format",
        "-f",
        help="输出格式：json/html/plain",
    )] = "json",
    output_path: Annotated[Optional[str], typer.Option(
        "--output-path",
        "-o",
        help="结果输出文件路径（不指定则输出到stdout）",
    )] = None,
) -> None:
    """推荐最小风险的模块切换顺序。

    读取模块定义和依赖关系，计算安全上线顺序，输出推荐路径。
    """
    # Load input files
    modules_data = _load_json_file(modules_json, "模块定义文件")
    deps_data = _load_json_file(deps_json, "依赖关系文件") if deps_json else modules_data

    # Parse modules and dependencies
    parser = ModuleGraphParser()
    dep_parser = DependencyParser()

    modules = parser.parse(modules_data)
    dependencies = dep_parser.parse(deps_data)

    # Build graph
    builder = HisDiGraphBuilder()
    builder.build_graph(modules, dependencies)
    graph = builder.graph

    # Compute classifications
    engine = ImpactPropagationEngine()
    classifier = ImpactColorClassifier()
    classifications = classifier.classify_all_modules(graph, modules)

    # Compute safe upgrade order
    from src.core.path_recommender import PathRecommender
    recommender = PathRecommender()
    recommender.set_context(graph, modules, classifications)
    ordered = recommender.compute_safe_upgrade_order()
    formatted = recommender.format_recommendation_result(ordered, modules, classifications)

    if format == "plain":
        output_lines = ["推荐上线顺序（按风险从低到高）："]
        for entry in formatted["sequence"]:
            color_emoji = {"green": "🟢", "yellow": "🟡", "red": "🔴"}.get(entry["color"], "⚪")
            output_lines.append(
                f"{entry['rank']:>2}. {color_emoji} {entry['module_id']} "
                f"(影响半径:{entry['impact_radius']}, {entry['can_gray']})"
            )
        output_lines.append("")
        output_lines.append(f"总计：{formatted['summary']['total_modules']} 个模块，"
                           f"绿{formatted['summary']['green_count']} 黄{formatted['summary']['yellow_count']} 红{formatted['summary']['red_count']}")
        output_text = "\n".join(output_lines)
    else:
        output_text = json.dumps(formatted, ensure_ascii=False, indent=2)

    if output_path:
        output_file = Path(output_path)
        output_file.parent.mkdir(parents=True, exist_ok=True)
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(output_text)
        typer.secho(f"推荐结果已保存到: {output_path}", fg=typer.colors.GREEN)
    else:
        typer.echo(output_text)


@app.command()
def heatmap(
    modules_json: Annotated[str, typer.Option(
        "--modules-json",
        "-m",
        help="模块定义JSON文件路径",
    )],
    deps_json: Annotated[str, typer.Option(
        "--deps-json",
        "-d",
        help="依赖关系JSON文件路径",
    )] = None,
    output_path: Annotated[Optional[str], typer.Option(
        "--output-path",
        "-o",
        help="HTML热力图输出文件路径（默认heatmap.html）",
    )] = None,
) -> None:
    """生成HIS模块影响热力图（HTML格式）。

    读取模块定义和依赖关系，生成包含颜色标识的热力图HTML。
    """
    # Load input files
    modules_data = _load_json_file(modules_json, "模块定义文件")
    deps_data = _load_json_file(deps_json, "依赖关系文件") if deps_json else modules_data

    # Parse modules and dependencies
    parser = ModuleGraphParser()
    dep_parser = DependencyParser()

    modules = parser.parse(modules_data)
    dependencies = dep_parser.parse(deps_data)

    # Build graph
    builder = HisDiGraphBuilder()
    builder.build_graph(modules, dependencies)
    graph = builder.graph

    # Compute classifications
    engine = ImpactPropagationEngine()
    classifier = ImpactColorClassifier()
    classifications = classifier.classify_all_modules(graph, modules)

    # Generate heatmap HTML
    from src.core.propagation_engine import HeatmapGenerator
    heatmap_gen = HeatmapGenerator()
    html_content = heatmap_gen.generate_heatmap_html(modules, classifications)

    out_path = output_path or "heatmap.html"
    output_file = Path(out_path)
    output_file.write_text(html_content, encoding="utf-8")
    typer.secho(f"热力图已保存到: {out_path}", fg=typer.colors.GREEN)


@app.command()
def export(
    result_json: Annotated[str, typer.Option(
        "--result-json",
        "-r",
        help="推演结果JSON文件路径",
    )],
    output_path: Annotated[Optional[str], typer.Option(
        "--output-path",
        "-o",
        help="JSONL审计日志输出路径（默认 data/simulation_history.jsonl）",
    )] = None,
) -> None:
    """将推演结果导出为JSONL格式审计日志。

    读取推演结果JSON文件，追加一条记录到JSONL审计日志。
    每行包含：timestamp/simulation_id/modules/deps/impact_results/recommended_order。
    """
    result_data = _load_json_file(result_json, "推演结果文件")

    # Build JSONL record
    record = {
        "timestamp": result_data.get("timestamp"),
        "simulation_id": result_data.get("simulation_id"),
        "total_modules": result_data.get("total_modules"),
        "results": result_data.get("results", {}),
    }

    # Add current ISO timestamp if not present
    import datetime
    if record["timestamp"] is None:
        record["timestamp"] = datetime.datetime.now().isoformat()

    out_path = output_path or "data/simulation_history.jsonl"
    output_file = Path(out_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)

    with open(output_file, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

    typer.secho(f"已追加记录到: {out_path}", fg=typer.colors.GREEN)


@app.command()
def history(
    limit: Annotated[int, typer.Option(
        "--limit",
        "-l",
        help="最多显示记录数（默认50）",
    )] = 50,
    module_filter: Annotated[Optional[str], typer.Option(
        "--module-filter",
        "-m",
        help="按模块ID过滤（如 --module-filter 挂号）",
    )] = None,
    compare: Annotated[Optional[str], typer.Option(
        "--compare",
        "-c",
        help="对比两个推演记录（输入两个ID，逗号分隔，如 sim_a,sid_b）",
    )] = None,
    output_path: Annotated[Optional[str], typer.Option(
        "--output-path",
        "-o",
        help="结果输出文件路径（不指定则输出到stdout）",
    )] = None,
) -> None:
    """查询历史推演记录。

    读取JSONL审计日志，支持按模块过滤、记录数量限制和对比功能。
    """
    history_path = Path("data/simulation_history.jsonl")
    if not history_path.exists():
        typer.secho("错误：未找到历史记录文件（data/simulation_history.jsonl）", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    # Read all JSONL records
    records = []
    with open(history_path, encoding="utf-8") as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as e:
                typer.secho(f"警告：第{line_num}行格式错误，跳过 — {e}", fg=typer.colors.YELLOW)

    if not records:
        typer.secho("历史记录为空", fg=typer.colors.YELLOW)
        return

    # Handle compare mode
    if compare:
        _compare_records(records, compare)
        return

    # Filter by module if specified
    if module_filter:
        filtered = []
        for rec in records:
            results = rec.get("results", {})
            if module_filter in results:
                filtered.append(rec)
        records = filtered
        if not records:
            typer.secho(f"未找到模块 '{module_filter}' 的记录", fg=typer.colors.YELLOW)
            return

    # Limit records
    records = records[-limit:]

    # Format output
    output_lines = []
    output_lines.append(f"{'='*60}")
    output_lines.append(f"推演历史记录（共 {len(records)} 条）")
    output_lines.append(f"{'='*60}")
    for i, rec in enumerate(records, 1):
        sim_id = rec.get("simulation_id", "unknown")
        ts = rec.get("timestamp", "unknown")
        total = rec.get("total_modules", 0)
        results = rec.get("results", {})
        output_lines.append(f"\n[{i}] simulation_id: {sim_id}")
        output_lines.append(f"    时间: {ts}  |  模块数: {total}  |  结果数: {len(results)}")

        if results:
            for mod_id, res in list(results.items())[:5]:
                color = res.get("color_class", "unknown")
                radius = res.get("impact_radius", -1)
                affected = res.get("affected_count", 0)
                output_lines.append(
                    f"      - {mod_id}: 半径={radius} 颜色={color} 影响={affected}个模块"
                )
            if len(results) > 5:
                output_lines.append(f"      ... 还有 {len(results) - 5} 个模块")

    output_text = "\n".join(output_lines)

    if output_path:
        output_file = Path(output_path)
        output_file.parent.mkdir(parents=True, exist_ok=True)
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(output_text)
        typer.secho(f"历史记录已保存到: {output_path}", fg=typer.colors.GREEN)
    else:
        typer.echo(output_text)


def _compare_records(records: list[dict], compare_arg: str) -> None:
    """Compare two simulation records and display differences."""
    ids = [s.strip() for s in compare_arg.split(",")]
    if len(ids) != 2:
        typer.secho(
            "错误：--compare 需要两个ID，逗号分隔（如 sim_a,sid_b）",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)

    rec_a = next((r for r in records if r.get("simulation_id") == ids[0]), None)
    rec_b = next((r for r in records if r.get("simulation_id") == ids[1]), None)

    if rec_a is None:
        typer.secho(f"错误：未找到 simulation_id '{ids[0]}'", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)
    if rec_b is None:
        typer.secho(f"错误：未找到 simulation_id '{ids[1]}'", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    results_a = rec_a.get("results", {})
    results_b = rec_b.get("results", {})

    all_modules = set(results_a.keys()) | set(results_b.keys())

    output_lines = []
    output_lines.append(f"{'='*60}")
    output_lines.append(f"推演结果对比：{ids[0]} vs {ids[1]}")
    output_lines.append(f"{'='*60}")
    output_lines.append(f"{'模块ID':<20} {'记录A半径':>10} {'记录B半径':>10} {'差异':>8}")
    output_lines.append(f"{'-'*60}")

    diffs_found = False
    for mod_id in sorted(all_modules):
        r_a = results_a.get(mod_id, {})
        r_b = results_b.get(mod_id, {})
        radius_a = r_a.get("impact_radius", -1)
        radius_b = r_b.get("impact_radius", -1)
        diff = radius_b - radius_a
        if diff != 0:
            diffs_found = True
        diff_str = f"{diff:+d}" if diff != 0 else "="
        color_flag = " ***" if diff != 0 else ""
        output_lines.append(f"{mod_id:<20} {radius_a:>10} {radius_b:>10} {diff_str:>8}{color_flag}")

    output_lines.append(f"{'='*60}")
    if not diffs_found:
        output_lines.append("两次推演结果相同（所有模块影响半径一致）")
    else:
        output_lines.append("*** 表示存在差异")

    typer.echo("\n".join(output_lines))


if __name__ == "__main__":
    app()