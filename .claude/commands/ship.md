---
description: 交付改动——提交、建 PR、看 CI、合并。全程用 gh CLI，严禁 GitHub MCP。
argument-hint: "[可选：--draft 建草稿 PR]"
allowed-tools: Bash(git:*, gh:*), Skill(commit-msg), Skill(pr-description)
---

# /ship 交付

参数：**$ARGUMENTS**

> **跳过条件**（满足任一则直接跳过本命令）：
> 还没到交付节点（改动仍在本地迭代、下一步还要改）；
> 改动不进版本库（本地临时脚本、个人实验分支，不打算建 PR）；
> 仓库无远端或未启用 PR 流程（直接提交即可）。

## 铁律：**用 `gh` CLI，不用 GitHub MCP**

| 指标 | `gh` CLI | GitHub MCP |
|---|---:|---:|
| 简单查询 token | 1,365 | **44,026**（32×） |
| 成功率 | **100%** | 72% |
| 月成本 | $3.20 | $55.20 |

MCP 会在会话里建**常驻工具面**，工具名与 server 指令始终占上下文；CLI 按需执行，只有输出进上下文。

## 流程

### 1. 前置检查

```bash
git status --short
```

- 工作区不干净 → 先确认要提交什么
- `/verify` 未跑或未绿 → **先回去跑**，不带着红灯提交

### 2. 提交（用 `commit-msg` skill 生成信息）

```bash
git add -A && git commit -m "$(...)"     # Conventional Commits 格式
git push -u origin HEAD
```

### 3. 建 PR（用 `pr-description` skill 生成描述）

```bash
gh pr create --fill --base main
gh pr create --draft --fill --base main      # 草稿
```

PR 描述必须含：改动动机 / 影响面 / **测试证据（贴 `/verify` 结果）** / 回滚方案。

### 4. 看 CI

```bash
gh pr checks --watch       # 阻塞等待，跑完自动退出
gh run view --log-failed   # 只看失败日志
```

### 5. 合并

```bash
gh pr merge --squash
```

## CI 侧评审

`claude-code-action@v1` 会在 PR 上自动评审（模板：`.github/workflows/claude-review.yml`）。
两个易错点：

1. `claude_args` 必须含 `--allowedTools "mcp__github_inline_comment__create_inline_comment"`，否则只写日志、PR 上看不到评论
2. 用仓库内 Skill 必须 `actions/checkout`，否则读不到 `.claude/skills/`

## 安全红线

- **PAT 一律只读权限**
- 提交前确认无密钥/凭证入仓（`git diff --cached` 里扫一遍 token 特征串）
- 凭证相关改动走目标仓库的专属 skill（若存在）

## 输出后

提示用户：`运行 /wrap 收尾。`
