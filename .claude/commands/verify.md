---
description: 跑质量门禁——lint + 类型 + 测试，输出经压缩过滤。提交前必跑全量。
argument-hint: "[可选：指定路径，默认全量]"
allowed-tools: Bash(pytest:*, ruff:*, mypy:*, python:*, uv:*, git:*), Read, Grep
---

> **跳过条件**：T0 档单文件小改动可只跑受影响的最小测试集；纯文档改动可跳过全部三项。
> 但**凡有源码改动，lint 与 test 两项不得跳过**。

# /verify 质量门禁（S4）

范围：**$ARGUMENTS**（留空则全量）

## 命令来源：一律读 `quality-gates.md`

**本命令不内置任何具体命令。** lint / type / test 的实际命令从目标仓库
`.claude/quality-gates.md` 的「验证命令」表读取。

若该文件不存在：

1. 输出 `门禁未配置`，并提示使用方填写 `.claude/quality-gates.md`（模板见 `quality-gates.template.md`）
2. 退化为自动探测：依次尝试 `pytest` / `npm test` / `cargo test` / `go test ./...`，取第一个命中的
3. 探测结果必须显式标注为"自动探测，未经配置确认"

## 执行顺序（任一步失败即停，不继续）

### 1. Lint

从门禁表取 `lint` 命令。缺省常见形态：

```bash
ruff check . && ruff format --check .     # Python
```

### 2. 类型

从门禁表取 `type` 命令及严格度（是否 strict）。

- 项目**无类型配置**时跳过，并**明确提示"类型检查未覆盖"**
- 类型检查 SKIPPED 必须在最终交付说明里标注为**已知风险**，不得静默略过

### 3. 测试

从门禁表取 `test` 命令及附加选项。

### 4. 领域门禁（若门禁表有配置）

逐条执行 `quality-gates.md` 的「领域门禁」小节，任一 ✗ 按 FAIL 处理。

## 输出处理

**测试结果和 diff 只用显式过滤器**（只留 FAILED/ERROR 及后 5 行，最多 100 行）：
`hooks/filter-test-output.sh`

**不要用 rtk 处理测试输出**——它会静默吞掉关键错误。rtk 只用于 `git log` / 构建日志类高噪音命令。

## 输出格式

```
lint:   PASS / N errors
type:   PASS / N errors / SKIPPED（原因）
test:   PASS (N passed) / FAIL (N failed)
        <失败摘要：只列 FAILED 行及后 5 行>
领域:   <逐项 ✓/✗，未配置则写「未配置」>
```

## 判定

- 三项全 PASS → 可进 `/review`
- 任一 FAIL → 回 `/impl`，**不要带着红灯进审查**
- 类型检查 SKIPPED 需在最终交付说明里标注为已知风险

### 「工具未安装」不等于「代码有问题」

门禁表里配了命令、但工具本身没装（`command not found` / 退出码 127）时，报
**`SKIPPED（工具未安装：<工具名>，需先安装）`**，不要报 FAIL。

判据：执行前先 `command -v <工具>`，为空即属此类。

两者指向完全不同的动作：FAIL 要回去改代码，SKIPPED 要回来装环境。混为一谈会让
模型对着没问题的代码反复修改却始终无法转绿。

**但同样不许把它写成 PASS** —— 环境缺工具就是过不了门禁，只是失败的原因不在代码里。

## 约束

- 门禁命令必须来自 `quality-gates.md`，**禁止在本命令里硬编码任何具体项目的命令**
- 未配置的门禁要如实报「未配置」，不要用通用命令伪装成"通过"
