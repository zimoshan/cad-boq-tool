# Build & Verify 状态

> 2026-09-06 Web 化 Phase 0 阶段性构建状态。

## 当前环境差异

> R-6（2026-11-27）：依赖统一到单一来源 `pyproject.toml` + `uv.lock`；
> `requirements.txt` 为 `uv export` 生成产物（勿手改，CI 会 diff 校验）；
> `.venv-webapi` 已退役，本机唯一环境为 uv 管理的 `.venv`（`uv sync --extra dev` 重建）。

| 项 | 本机 (.venv) | Docker |
|---|---|---|
| Python | 3.11/3.12（uv 按 requires-python 管理）| 3.12（python:3.12-slim）|
| Web 依赖 | ✅ uv.lock 锁定版本 | ✅ 同一份 lock 导出安装 |
| 桌面端依赖 | 已废弃（#15）| ❌ 故意不装（#15 桌面端废弃）|
| 数据库 | SQLite（默认单库，R-1）| PostgreSQL 16 + PostGIS 3.4（可选 profile）|

## 验证 pytest 的两种方式

### 方式 1：本机 uv 环境（推荐先试）

```bash
# 1. 同步环境（dev 依赖来自 pyproject [project.optional-dependencies].dev）
uv sync --extra dev

# 2. 跑测试
uv run pytest tests/test_auth.py -v
uv run pytest tests/ -q               # 跑全部
```

预期：tests/test_auth.py 11 个 case 全过（no_login 模式 + admin 放行 + Pydantic 校验）。
注意：tests/test_*.py 其他 10 个是业务层（SQLite 直连），无 webapi 依赖，与新环境兼容。
（旧写法 `python3.12 -m venv .venv-webapi && pip install -r requirements.txt` 已废弃——
requirements.txt 与 uv.lock 曾漂移出 CVE-2024-47874，见 BACKLOG R-6。）

### 方式 2：Docker 一键起

```bash
docker compose up -d                          # 起 webapi + postgis
docker compose exec webapi pip install -e .[dev]
docker compose exec webapi pytest tests/ -v
```

## 已知限制

1. ~~本机 venv 是 Python 3.11（PySide6 残留），需要 .venv-webapi 专用环境~~ **已由 R-6 解决**：本机统一 uv 管理的 `.venv`，`.venv-webapi` 退役；requires-python 现为 `">=3.11,<3.13"`。
2. **现有 tests/ 11 个 pytest 用 SQLite**（app/db.py），webapi 用 PG + async
   - Phase 0 期间两者并存（业务层独立验证 + webapi 验证）
   - Phase 1 完成后业务层切 webapi/db session，pytest 统一跑 PG test container
3. ~~本机 .venv 混装 PySide6 与 FastAPI 风险~~ **已消除**：Phase 0 桌面端废弃（#15）后 PySide6 已不在依赖中，单一 `.venv` 即可。

## CI/自动化路径（Phase 0 P0-23 落地）

未来 PR 触发：
```yaml
.github/workflows/test.yml:
  - docker compose up -d postgis
  - pip install -r requirements.txt
  - pytest tests/ -v --cov=webapi
  - docker compose down
```

## 何时 A.1 算"全绿"？

- 方式 1 或 2 跑通，11 个新 + 11 个旧 test 全过
- FastAPI 服务能起：`uvicorn webapi.main:app` 返回 200 OK on /health
- alembic upgrade head 在 Docker postgis 容器里能建 schema
- pytest-asyncio 配置正确识别（`pytest --version` 报 "asyncio: auto"）
