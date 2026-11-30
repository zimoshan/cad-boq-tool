---
name: commit-msg
description: 根据已暂存改动生成符合约定式提交规范的提交信息。当用户说"提交""commit""写提交信息"或准备提交时使用。
allowed-tools: Bash(git diff:*), Bash(git log:*), Bash(git status:*)
---

基于已暂存改动（!git diff --cached）生成 Conventional Commits 风格的提交信息：
- 格式：<type>(<scope>): <subject>
- type ∈ {feat, fix, refactor, docs, test, chore, perf, ci}
- subject 用中文或英文祈使句，≤50 字
- 正文（如有必要）说明 why，不写 how
- 不自动执行 git commit，只输出信息供用户确认
