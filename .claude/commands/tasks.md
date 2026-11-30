---
description: 任务拆解——把规格与架构拆成 TDD 式可勾选清单。每个任务必须含失败测试与可执行验收命令。
argument-hint: "[可选：指定规格目录，默认读 current 指针]"
allowed-tools: Task(planner), Read, Grep, Glob, Write
---

> **跳过条件**：
> 单文件改动且已知道怎么改（直接 `/impl`）；
> 任务清单已在 `/plan` 里产出且用户已确认（不要重复拆）。

# /tasks 任务拆解（S2）

规格：**$ARGUMENTS**（留空则读 `.claude/workflow/current`）

## 为什么任务要拆到"能失败"的粒度

任务粒度决定了 `/impl` 的成功率。**"实现用户认证"这种任务，agent 会自由发挥；
"POST /register 返 201 + user_id，邮箱已存在返 409"这种，agent 只能照做。**

## 流程

### 1. 读规格与架构

- `spec.md` 全文（这是唯一一次读全文，之后各阶段都只读片段）
- `architecture.md` 全文

### 2. 拆解（子智能体 `planner`，只读，落盘不回传正文）

产出 `.claude/workflow/specs/NNN-slug/tasks.md`：

```markdown
## T1: <任务标题>
- **文件**：`path/to/file.py`（**≤1 个主文件**）
- **验收需求**：[R1] [R3]
- **失败测试**：`tests/test_x.py::test_y` —— 先跑确认失败
- **实现要点**：<3-5 行，不要写成代码>
- **验收命令**：`pytest tests/test_x.py::test_y -q`
- **期望**：1 passed

## T2: ...
```

### 3. 更新 `status.md`：`S2 完成` + 签名

## 粒度判据（不合格 vs 合格）

| 不合格（禁止出现） | 合格 |
|---|---|
| 实现用户认证 | `POST /register` 接收 `{email,password}`；校验 email 格式 + 密码 ≥12 位；Argon2id 哈希落库；成功返 `201 + {user_id}`；已存在返 `409 + EMAIL_TAKEN` |
| 优化查询性能 | `app/repo/user.py:get_by_email` 加 `idx_user_email`；`EXPLAIN` 显示 `USING INDEX`；断言 p95 < 5ms |
| 增强健壮性 | `services/parse.py:parse_dxf` 捕获 `DXFStructureError` → 转 `ParseError(code="STRUCT")`，返 4xx 而非 5xx |
| 补充测试 | `tests/test_register.py::test_duplicate_email` 断言 409；先跑确认失败 |

## 验收标准

- [ ] 每个任务**≤1 个主文件**（多文件 = 拆得不够细）
- [ ] 每个任务有**失败测试**（TDD 前提；纯配置/文档任务除外并注明）
- [ ] 每个任务有**可执行的验收命令 + 期望结果**
- [ ] 无"优化""增强""完善"类形容词任务
- [ ] spec 的每条需求**至少被一个任务覆盖**
- [ ] 任务有依赖顺序（后面的不依赖前面未完成的）

## 约束

- **不写代码、不改代码**
- 任务数不是越多越好；单个任务 <30 分钟能完成为宜
- 有依赖就标清楚，`/impl` 按序执行

## 输出后

提示用户：`任务已拆解。运行 /impl 逐项实现。`
