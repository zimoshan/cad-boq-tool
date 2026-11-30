---
name: task-decomposition
description: 把规格与架构拆成 TDD 式可勾选任务清单。每个任务含失败测试、≤1 个主文件、可执行验收命令。产出 tasks.md。当要把方案落到具体实现步骤时使用。
---

# 任务拆解（Task Decomposition）

**何时用**：规格与架构已就位，要落到可执行步骤。
**何时不用**：单文件改动、已知怎么改——直接 `/impl`。

## 为什么粒度决定成败

> "实现用户认证" → agent 自由发挥
> "POST /register 返 201 + user_id，邮箱已存在返 409" → agent 只能照做

## 任务模板

```markdown
## T1: <任务标题>
- **文件**：`path/to/file.py`（≤1 个主文件）
- **验收需求**：[R1] [R3]
- **失败测试**：`tests/test_x.py::test_y` —— 先跑确认失败
- **实现要点**：<3-5 行，不要写成代码>
- **验收命令**：`pytest tests/test_x.py::test_y -q`
- **期望**：1 passed
```

## 不合格 vs 合格

| 不合格（禁止） | 合格 |
|---|---|
| 实现用户认证 | `POST /register` 接收 `{email,password}`；校验格式 + 密码 ≥12 位；Argon2id 落库；成功返 `201 + {user_id}`；已存在返 `409 + EMAIL_TAKEN` |
| 优化查询性能 | `repo/user.py:get_by_email` 加 `idx_user_email`；`EXPLAIN` 显示 `USING INDEX`；p95 < 5ms |
| 增强健壮性 | `parse.py:parse_dxf` 捕获 `DXFStructureError` → 转 `ParseError(code="STRUCT")`，返 4xx 而非 5xx |
| 补充测试 | `tests/test_register.py::test_duplicate_email` 断言 409；**先跑确认失败** |

## 六条自检

- [ ] spec 的每条需求**至少被一个任务覆盖**（漏需求 = 拆解不合格）
- [ ] 每个任务 **≤1 个主文件**（多文件 = 拆得不够细）
- [ ] 每个任务有**失败测试**（纯配置/文档任务除外并注明）
- [ ] 每个任务有**可执行的验收命令 + 期望结果**
- [ ] 无"优化""增强""完善"类形容词任务
- [ ] 有依赖的任务标注顺序

## 判据：单个任务 <30 分钟能完成

- 超了 → 继续拆
- 任务数不是越多越好，拆到"能独立完成、能独立验证"为止
- 横切关注点（lint 配置、依赖升级、目录重构）**单独成任务且串行**，不要和业务逻辑并行
