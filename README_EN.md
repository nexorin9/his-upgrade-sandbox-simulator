# HIS Upgrade Sandbox Simulator

## Product Description

The HIS Upgrade Sandbox Simulator is a **serious-game-style tabletop exercise tool** for hospital IT departments. Input HIS module dependency relationships, simulate the impact of replacing a module on other modules, output minimum-risk switching paths and color-coded heatmaps, and support interactive drag-and-drop to adjust rollout order.

**Target Roles**: IT Director/Engineer (灰度决策), Medical Affairs Department (科务会展示), HIS Vendor (配合接口)

## Trigger Scenarios

- **Scenario A**: The IT director drags the "Registration Module" into the "Deploy First" slot during the annual HIS upgrade planning meeting. The tool instantly displays "Failure Impact Radius: 2 downstream departments; Recommended Priority: 85/100". The team discusses for 5 minutes before reaching a conclusion.
- **Scenario B**: The IT engineer runs the CLI before a single module change, inputs the module name, and the tool outputs the module's "Failure Propagation Path" and "Canary/Full Rollout Required" determination.
- **Scenario C**: Level Review/Equal Protection Assessment evidence—export the exercise record as "Canary Risk Assessment" archive.

## Core Module Directory Structure

| Module | Description |
|--------|-------------|
| M1: Module Dependency Graph Builder | Parse JSON/YAML dependency matrix, construct NetworkX DiGraph |
| M2: Impact Propagation Engine | Reverse BFS to calculate failure module impact range; impact radius quantified with color coding |
| M3: Path Recommender | Sort by impact radius, recommend minimum-risk switching order |
| M4: CLI Interface Layer | Typer CLI (simulate/recommend/heatmap/export commands) |
| M5: REST API Layer | FastAPI (/simulate, /recommend-path, /heatmap, /history, /health) |
| M6: Interactive Sandbox Frontend | D3.js directed graph + drag-and-drop + real-time updates; single-page HTML |
| M7: Persistence Layer | SQLite exercise history storage, supports history query and comparison |
| M8: Productionization Layer | .env.example + config.yaml + Dockerfile + docker-compose.yml |

```
his-upgrade-sandbox-simulator/
├── src/
│   ├── core/ # M1/M2/M3 core algorithms
│   ├── api/                # M5 REST API
│   ├── cli/                # M4 CLI
│   ├── persistence/        # M7 SQLite
│   └── sandbox/            # M6 frontend
├── data/
│   └── sample_module_graph.json  # Synthetic sample data
├── tests/                  # pytest tests
├── README.md
├── requirements.txt
├── .env.example
├── config.yaml
├── Dockerfile
└── docker-compose.yml
```

## Tech Stack

- **Python 3.11+**: NetworkX (graph engine) + FastAPI (REST API) + Typer (CLI) + SQLite (persistence)
- **D3.js (CDN)**: Frontend interactive sandbox, no build tools required
- **HTML5 Single Page**: Zero-dependency frontend, open directly with file:// or simple HTTP server

## Installation & Usage

### Local Installation

```bash
# Clone the project
cd his-upgrade-sandbox-simulator

# Install dependencies
pip install -r requirements.txt

# Initialize database
python -c "from src.persistence.history_store import init_db; init_db()"

# Start API server
uvicorn src.api.routes:app --host 0.0.0.0 --port 8000

# Or use CLI
python -m src.cli.commands simulate --modules-json data/sample_module_graph.json --deps-json data/sample_module_graph.json --module-id 挂号
```

### Docker Deployment

```bash
docker build -t his-upgrade-sandbox .
docker-compose up -d
```

### API Verification

```bash
# Health check
curl http://localhost:8000/health

# Simulation endpoint
curl -X POST http://localhost:8000/simulate \
  -H "Content-Type: application/json" \
  -d '{"modules":[{"id":"挂号","name":"挂号","deps":[]}],"dependencies":[],"module_id":"挂号"}'

# Recommend path
curl -X POST http://localhost:8000/recommend-path \
  -H "Content-Type: application/json" \
  -d '{"modules":[{"id":"挂号","name":"挂号","deps":[]}],"dependencies":[]}'
```

### CLI Usage

```bash
# Simulation exercise
python -m src.cli.commands simulate --modules-json data/sample_module_graph.json --deps-json data/sample_module_graph.json --module-id 挂号 --output-path result.json

# Recommend path
python -m src.cli.commands recommend --modules-json data/sample_module_graph.json

# Generate heatmap
python -m src.cli.commands heatmap --modules-json data/sample_module_graph.json --output-path heatmap.html
```

### Testing

```bash
pytest tests/ -v
```

## Deployment Notes

### Local Run

```bash
pip install -r requirements.txt
uvicorn src.api.routes:app --reload
```

### Docker Full Deployment

```bash
docker build -t his-upgrade-sandbox .
docker-compose up -d
# Visit http://localhost:8000/docs for API documentation
```

### API Auth Extension

API authentication is disabled by default (development mode). When deploying to production:

1. Set `API_KEY=your-secret-key` in `.env`
2. All requests must carry `X-API-Key: your-secret-key` in the header
3. Returns `401 Unauthorized` when key is missing or incorrect

```bash
# Request example with auth
curl -H "X-API-Key: your-secret-key" http://localhost:8000/simulate ...
```

## Acceptance Tests

1. CLI simulation: `python -m src.cli.commands simulate ...` returns JSON result
2. API simulation: `curl POST /simulate` returns affected module list
3. Heatmap: `curl POST /heatmap` returns HTML page
4. Frontend sandbox: Open `sandbox.html` in browser, drag nodes to verify interaction
5. pytest: `pytest tests/ -v` all pass

---

## Support the Author

If you find this project helpful, feel free to buy me a coffee! ☕

![Buy Me a Coffee](buymeacoffee.png)

**Buy me a coffee (crypto)**

| Chain | Address |
|-------|---------|
| BTC | `bc1qc0f5tv577z7yt59tw8sqaq3tey98xehy32frzd` |
| ETH / USDT | `0x3b7b6c47491e4778157f0756102f134d05070704` |
| SOL | `6Xuk373zc6x6XWcAAuqvbWW92zabJdCmN3CSwpsVM6sd` |
