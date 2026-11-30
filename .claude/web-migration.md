# cad-boq-tool Web 化详细规范（按需加载 · 非工作流文档）

> ## ⚠️ 加载条件
>
> 本文件**不随根 CLAUDE.md 常驻**，日常开发（改业务层、修 bug、跑测试）**不要读它**。
> 仅当任务涉及以下范围时，由 `/plan` 显式加载：
> `api/` · `cli/` · `worker/` · `web/` · DWG→DXF 转换 · 前端渲染 · 任务队列
>
> 日常工作流见根 `CLAUDE.md`；工作流总览见 `三项目-Claude开发工作流手册-v4.md`。

## 1. 同步 SQLite × FastAPI（阻塞项 B2）

> **若 DB session 是同步的，endpoint 必须写 `def`，不得写 `async def`。**
> `async def` + 同步 sqlite3 会**阻塞整个事件循环**；`def` 则被 FastAPI 自动放入 threadpool。

必须配套：

- `PRAGMA journal_mode=WAL`（读写不互斥，SQLite 并发前提）
- `PRAGMA busy_timeout=5000`（避免瞬时 `database is locked`）
- 限制连接池规模：现有 `_thread_local` 每线程一条连接，threadpool 下会随并发膨胀 → 改显式小连接池 + 单写入者约束

⚠️ WAL 依赖共享内存（`*.shm`），**不可放网络文件系统**（NFS/网络盘）。

## 2. 长任务必须走队列（阻塞项 B3）

LLM 调用最长 120s、DWG 转换与批量重解析同样耗时 —— **禁止在 HTTP 请求内同步执行**。

选型：**liteq**（零依赖、SQLite 后端、原生 FastAPI 集成）。理由：项目已用 SQLite、Windows 环境无 Redis 负担。

```python
# worker/tasks.py
from liteq import task
from app.binding import matcher        # 复用现有逻辑

@task(queue="binding", timeout=180, max_retries=2)
def binding_task(project_id: int):
    return matcher.run(project_id)
```

```python
# api/main.py —— 注意全部用 def
@app.post("/binding/run", status_code=202)
def run_binding(project_id: int):
    from worker.tasks import binding_task
    return {"task_id": enqueue_task(binding_task, project_id)}

@app.get("/tasks/{task_id}")
def task_status(task_id: int):
    from liteq import get_task_status
    return get_task_status(task_id)
```

前端**轮询 `/tasks/{id}`** 取进度，不上 WebSocket。
worker：`liteq worker --app worker/tasks.py --queues binding,takeoff --concurrency 4`

⚠️ liteq 为 0.2.1 Beta（2026-02 发布）：锁定版本，关键路径保留降级方案。

## 3. DWG→DXF 后端：三档可插拔（阻塞项 B5）

现有 `app/cad/dwg.py` 在 Windows 探测 ODA 安装路径（`C:\Program Files\ODA` 等）—— **ODA 是 Windows GUI 程序，Linux 容器无法运行**，这是 Web 化的关键路径阻塞。

改造为**后端可插拔**，由 `CAD_DWG_BACKEND` 环境变量选择（默认按平台自动判定）：

| 档位 | 后端 | 适用 | 许可 | 说明 |
|---|---|---|---|---|
| 1 | **`oda`** — `ODAFileConverter.exe` | Windows 本机 / 桌面残留场景 | 个人免费 | 保真度**最佳**，现状不变 |
| 2 | **`wasm`** — `dwg2dxf-converter`（npm） | **Linux/容器 Web 部署** | MIT | libredwg v0.13.4 **预编译为 WASM**，零系统依赖，支持 DWG R12→2018+，批量 + 超时 + `checkWasm()` 探活 |
| 3 | **`viewer`** — `@x-viewer/core` | 兜底（浏览器端直读） | — | 服务器完全不转换 |

备选（不推荐为主力）：原生 `libredwg` —— Docker 构建易挂（submodule / swig / autoconf-archive / CA 证书），且 Debian Stable、Ubuntu 22.04/24.04 官方源均未打包；`Aspose.CAD` —— 商业授权，免费层受限且默认输出 R12。

**强制规则**：
- ⚠️ **切换前必须用 ≥20 张真实图纸做 A/B 双跑**（比对实体数 / 图层数 / 块定义数 / 坐标跨度总长），**未达标不得替换 ODA**。算量精度直接决定 BOQ 结果，这是不可回退的质量风险。
- ⚠️ WASM 后端的批量转换是**串行**的（避免内存峰值与文件锁），大批量必须在 `worker/` 排队，**禁止并发调用**。

## 4. 图纸前端渲染

选型 **`dxf-render`**（2026 活跃，21 种实体，853 测试，TS 原生）。两个关键设计对应现有 `BIG_DRAWING_THRESHOLD = 50_000`：

- **Draw call 合批**：按 `layer::color` 聚合为合并 BufferGeometry，5,000 → ~50 次 draw call
- **分帧让出主线程**：每 ~16ms yield，支持 `AbortSignal` 取消，大图纸不冻结浏览器

不推荐 `three-dxf`（2019，依赖与新版 Three 不兼容，实测报错）。

## 5. 解析与算量约定

- **坐标/单位**：严格按图纸比例与图层名解析；线缆长度按回路折线累加，设备数量按块参照（block reference）去重计数。
  - ⚠️ **`$INSUNITS` 头变量会撒谎** —— 用坐标跨度反推实际单位，勿直接信任头变量。
- **多专业汇总**：各专业独立提取后按 BOQ 清单行列结构汇总；禁止跨专业错行。
- **反写 Excel**：只写用户指定的 BOQ 模板单元格；保留原表公式与格式，不整表覆盖。
- **容错**：图纸缺图层 / 块名异常时记录告警并跳过，不静默丢弃。

## 6. 门禁命令

```bash
uv run ruff check && uv run ruff format --check
uv run mypy
uv run pytest -q 2>&1 | grep -A 5 -E '(FAIL|ERROR)' | head -100
```

Web 化后追加两项领域门禁：

- **HTTP 集成测试**：TestClient 覆盖 Project / Sheet / BOQ / Task 状态路由
- **算量交叉验证**：`cadboq` CLI 提取量 vs BOQ 清单，差异超阈值即红灯（挂进 CI）
