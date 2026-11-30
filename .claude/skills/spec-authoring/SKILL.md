---
name: spec-authoring
description: 把模糊需求写成可验收规格——EARS 需求语法 + Given-When-Then 验收场景 + 非功能约束 + Out-of-Scope。当需求含糊、多方诉求冲突、或需要裁剪范围时使用。产出 spec.md。
---

# 规格写作（Spec Authoring）

**何时用**：需求含糊 / 有取舍需要记录 / 需要明确"这次不做什么" / 多人协作需要共同裁判。
**何时不用**：单文件小改动、已知根因的 bug 修复、探索性原型——直接写代码更快。

## 四段结构（缺一不可，各阶段靠 H2 锚点按需读取）

```
## 1. 需求 (EARS)              ← /arch 读
## 2. 验收场景 (Given-When-Then) ← /verify /review 读
## 3. 非功能约束                ← /arch /review /ops 读
## 4. Out-of-Scope              ← /review 查越界
```

## EARS 语法速查

| 类型 | 句式 | 例 |
|---|---|---|
| Ubiquitous | The <system> shall <response> | The API shall return JSON |
| Event-driven | **When** <trigger>, the <system> shall <response> | When a duplicate email is submitted, the API shall return 409 |
| State-driven | **While** <state>, the <system> shall <response> | While rate-limited, the API shall return 429 |
| Unwanted | **If** <condition>, **then** the <system> shall <response> | If the DB is unreachable, then the API shall return 503 |
| Optional | **Where** <feature>, the <system> shall <response> | Where caching is enabled, ... |

## Given-When-Then 写法

```markdown
### AC-1: 重复邮箱注册被拒绝  ([R2])
- **Given** 数据库已存在 `a@b.com`
- **When** POST /register 提交 `{email: "a@b.com", password: "..."}`
- **Then** 返回 `409`，body 含 `{"error": "EMAIL_TAKEN"}`，且未创建新用户
```

**每条 GWT 必须标注它验证的需求编号 `([Rn])`。**

## 四条质量判据

1. 每条需求**至少被一条 GWT 验证**——没人验证的需求等于没写
2. 非功能约束**必须有数字**："p95 < 200ms @ 1000 QPS"，不是"性能好"
3. **Out-of-Scope 非空**——这条最容易漏，也最能防执行者自由发挥
4. 无 `TBD` / `待定`

## 常见错误

| 错误 | 后果 | 改法 |
|---|---|---|
| 需求里写技术方案（"用 Redis 缓存"） | 锁死实现，架构无从取舍 | 写目标（"p95 < 200ms"），方案留给 `/arch` |
| 形容词需求（"用户友好"） | 无法验收 | 改成可观测的行为 |
| 漏 Out-of-Scope | 执行者自由发挥，范围蔓延 | 明确列出不做什么 |
| GWT 不标需求编号 | 无法追溯覆盖率 | 每条加 `([Rn])` |
| 验收场景覆盖不到全部需求 | `/verify` 无据可依 | 逐条核对 R1..Rn |
