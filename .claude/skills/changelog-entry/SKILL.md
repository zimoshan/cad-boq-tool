---
name: changelog-entry
description: 从已暂存改动起草一条 CHANGELOG 条目。准备发版或用户要求更新变更日志时使用。
allowed-tools: Bash(git diff:*), Bash(git log:*)
---

读取已暂存改动（!git diff --cached），按 Keep a Changelog 格式起草一条条目：
- 分组：Added / Changed / Fixed / Removed
- 每条一行，面向用户描述影响
- 附版本号与日期占位符
只输出草稿，不写文件（除非用户指定路径）。
