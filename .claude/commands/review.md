---
description: 独立审查当前改动——子智能体在独立上下文审查，主会话只收结论。提 PR 前必跑。
argument-hint: "[可选：指定 commit range 或文件，默认当前未提交改动]"
allowed-tools: Task(code-reviewer) Task(security-reviewer), Bash(git:diff:*, pytest:*, mypy:*, ruff:*), Read, Grep
---

> **跳过条件**（满足任一则直接跳过本命令，不要为走流程而走流程）：
> 改动 <5 行且无逻辑分支变化（纯文案 / 注释 / 格式）；改动已被 `/verify` 判为 FAIL（先回 `/impl`）；
> 改动是一次性脚本或本地实验，不打算合入主干。

> **档位提示**：T2（默认）未安装 `security-reviewer` 子代理 → 安全面由主管会话亲自检查；已装 T3 或对应 agent 时方可派子 Agent。

# /review 独立审查（S5）

范围：**$ARGUMENTS**（留空则审查当前未提交改动）

## 为什么用子智能体

审查要读大量 diff 和上下文，塞进主会话会污染后续实现。交给 `code-reviewer`，主会话只收结论。

## 流程

### 1. 取 diff

```bash
git diff --stat; echo "--- detail ---"; git diff
```

### 2. 委派 `code-reviewer`（独立上下文，回传 ≤40 行）

通用审查面：

- **正确性**：边界条件、异常路径、并发安全
- **安全**：注入、越权、密钥硬编码、路径穿越
- **一致性**：是否遵守 `CLAUDE.md` 约定与 `constitution.md` 常驻原则
- **测试**：改动是否配套测试，测试是否真的能失败

### 3. 对照规格（有 spec 时）

**只读 `spec.md` 的 §2（验收场景）与 §3（非功能约束），不要读全文。**

- 逐条核对 §2 的 Given-When-Then 是否都被实现覆盖
- 检查实现是否越出 §4 `Out-of-Scope`（越界按 Critical 处理）

### 4. 跑领域门禁（读 `quality-gates.md`）

门禁表**不在本文件里**，一律从目标仓库的 `.claude/quality-gates.md` 读取。
该表由使用方按领域自行填写（例如文档处理类可查结构合法性，数据类可对账，服务类可查类型严格度）。

若该文件不存在或门禁表为空 → 输出 `领域门禁: 未配置`，并**提示使用方填写**，不要自行编造门禁。

### 5. 安全面（按需委派 `security-reviewer`，回传 ≤25 行）

触发条件：涉及鉴权 / 输入边界 / 凭证 / 外部输入解析。只报**可利用项**，不报理论风险。

## 输出格式

```
## 结论
APPROVE / REQUEST_CHANGES

## Critical（必须修才能提交）
- `file:line` — 问题 + 建议修法

## Major（需给出处理结论）
- `file:line` — 问题 + 建议修法

## Minor（可选）
- ...

## 规格对照
验收场景覆盖: N/M    越界项: 无 / `file:line`

## 领域门禁
<逐项列出 quality-gates.md 中的门禁及 ✓/✗；未配置则写「未配置」>
```

## 判定

- `Critical` 清零 → 可 `/ship`
- `Major` 需逐条给出处理结论（修 / 不修并说明原因）
- 领域门禁任一 ✗ → 按 Critical 处理
- 规格验收场景未全覆盖 → 按 Major 处理，并说明缺哪条

## 约束

- 审查者**不得自行修改代码**，只出结论，修复交给主会话 `/impl`
- 不确定的领域问题要明确标"需人工确认"，不要装作知道
- 门禁表必须来自 `quality-gates.md`，**禁止在本命令里硬编码任何具体项目的规则**
