# HIS升级沙盘推演模拟器

## 产品说明

HIS升级沙盘推演模拟器是一款面向医院信息科的**严肃游戏式桌面推演工具**。输入HIS模块依赖关系，模拟替换某模块后对其他模块的影响，输出最小风险切换路径和颜色热力图，支持交互式拖拽调整上线顺序。

**目标岗位**：信息科主任/工程师（灰度决策）、医务部（科务会展示）、HIS厂商（配合接口）

## 触发场景

- **场景A**：信息科长在年度HIS升级规划会上，拖动「挂号模块」到「先上线」槽位，工具实时显示「故障影响半径：2个下游科室；建议优先度：85/100」，全场讨论5分钟得出结论。
- **场景B**：信息科工程师在单个模块变更前运行CLI，输入模块名，工具输出该模块的「故障传播路径」和「可灰度/必须全量」判定。
- **场景C**：等级评审/等保评测举证——导出推演记录作为「灰度风险评估」存档。

## 核心模块目录结构

| 模块 | 说明 |
|------|------|
| M1：模块依赖图构建层 | 解析JSON/YAML依赖矩阵，构建NetworkX DiGraph |
| M2：影响传播引擎 | 反向BFS计算故障模块影响范围；影响半径量化着色 |
| M3：路径推荐器 | 基于影响半径排序，推荐最小风险切换顺序 |
| M4：CLI接口层 | Typer CLI（simulate/recommend/heatmap/export命令） |
| M5：REST API层 | FastAPI（/simulate、/recommend-path、/heatmap、/history、/health） |
| M6：交互式沙盘前端 | D3.js有向图+拖拽+实时更新；HTML单页 |
| M7：持久化层 | SQLite推演历史存储，支持历史查询和对比 |
| M8：产品化层 | .env.example + config.yaml + Dockerfile + docker-compose.yml |

```
his-upgrade-sandbox-simulator/
├── src/
│   ├── core/ # M1/M2/M3核心算法
│   ├── api/                # M5 REST API
│   ├── cli/                # M4 CLI
│   ├── persistence/        # M7 SQLite
│   └── sandbox/            # M6 前端
├── data/
│   └── sample_module_graph.json  # 合成样例数据
├── tests/                  # pytest测试
├── README.md
├── requirements.txt
├── .env.example
├── config.yaml
├── Dockerfile
└── docker-compose.yml
```

## 技术栈

- **Python 3.11+**：NetworkX（图引擎）+ FastAPI（REST API）+ Typer（CLI）+ SQLite（持久化）
- **D3.js（CDN）**：前端交互式沙盘，无需构建工具
- **HTML5单页**：零依赖前端，直接用file://或简单HTTP服务打开

## 安装使用

### 本地安装

```bash
# 克隆项目
cd his-upgrade-sandbox-simulator

# 安装依赖
pip install -r requirements.txt

# 初始化数据库
python -c "from src.persistence.history_store import init_db; init_db()"

# 启动API服务
uvicorn src.api.routes:app --host 0.0.0.0 --port 8000

# 或使用CLI
python -m src.cli.commands simulate --modules-json data/sample_module_graph.json --deps-json data/sample_module_graph.json --module-id 挂号
```

### Docker部署

```bash
docker build -t his-upgrade-sandbox .
docker-compose up -d
```

### API验证

```bash
# 健康检查
curl http://localhost:8000/health

# 推演接口
curl -X POST http://localhost:8000/simulate \
  -H "Content-Type: application/json" \
  -d '{"modules":[{"id":"挂号","name":"挂号","deps":[]}],"dependencies":[],"module_id":"挂号"}'

# 推荐路径
curl -X POST http://localhost:8000/recommend-path \
  -H "Content-Type: application/json" \
  -d '{"modules":[{"id":"挂号","name":"挂号","deps":[]}],"dependencies":[]}'
```

### CLI使用

```bash
# 模拟推演
python -m src.cli.commands simulate --modules-json data/sample_module_graph.json --deps-json data/sample_module_graph.json --module-id 挂号 --output-path result.json

# 推荐路径
python -m src.cli.commands recommend --modules-json data/sample_module_graph.json

# 生成热力图
python -m src.cli.commands heatmap --modules-json data/sample_module_graph.json --output-path heatmap.html
```

### 测试

```bash
pytest tests/ -v
```

## 部署小节

### 本地运行

```bash
pip install -r requirements.txt
uvicorn src.api.routes:app --reload
```

### Docker完整部署

```bash
docker build -t his-upgrade-sandbox .
docker-compose up -d
# 访问 http://localhost:8000/docs 查看API文档
```

### API鉴权扩展

API默认不启用鉴权（开发模式）。生产环境部署时：

1. 在 `.env` 中设置 `API_KEY=your-secret-key`
2. 所有请求须在 header 中携带 `X-API-Key: your-secret-key`
3. 无 key 或 key 错误时返回 `401 Unauthorized`

```bash
# 带鉴权的请求示例
curl -H "X-API-Key: your-secret-key" http://localhost:8000/simulate ...
```

## 验收测试

1. CLI推演：`python -m src.cli.commands simulate ...` 返回JSON结果
2. API推演：`curl POST /simulate` 返回受影响模块列表
3. 热力图：`curl POST /heatmap` 返回HTML页面
4. 前端沙盘：浏览器打开`sandbox.html`，拖拽节点验证交互
5. pytest：`pytest tests/ -v` 全部通过

---

## 支持作者

如果您觉得这个项目对您有帮助，欢迎打赏支持！
Wechat:gdgdmp
![Buy Me a Coffee](buymeacoffee.png)

**Buy me a coffee (crypto)**

| 币种 | 地址 |
|------|------|
| BTC | `bc1qc0f5tv577z7yt59tw8sqaq3tey98xehy32frzd` |
| ETH / USDT | `0x3b7b6c47491e4778157f0756102f134d05070704` |
| SOL | `6Xuk373zc6x6XWcAAuqvbWW92zabJdCmN3CSwpsVM6sd` |