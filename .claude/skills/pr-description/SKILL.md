---
name: pr-description
description: 基于当前分支相对 main 的改动起草 Pull Request 描述。准备建 PR 或用户说"写 PR 描述"时使用。
allowed-tools: Bash(git diff:*), Bash(git log:*), Bash(gh pr:*), Bash(git status:*)
---

对比当前分支与 main（!git diff main...HEAD 与 !git log main..HEAD），起草 PR 描述：
- 背景与目标（为什么）
- 改动摘要（按模块）
- 测试与验证方式
- 风险与待办
使用 GitHub MCP 或 gh 前先确认。
