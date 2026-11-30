#!/usr/bin/env bash
# 档位合规检查（PreToolUse hook 候选）
#
# 作用：防止「为走流程而走流程」——低档位任务不该产生高档位的产物。
# 这是这套工作流最大的失败模式：11 命令 + 12 角色看着很全，实际把简单任务也拖成重流程。
#
# 用法（挂到 .claude/settings.json 的 PreToolUse / Write matcher）：
#   "PreToolUse": [{ "matcher": "Write", "hooks": [{ "type": "command",
#      "command": "$CLAUDE_PROJECT_DIR/.claude/hooks/enforce-tier.sh" }] }]
#
# 退出码：
#   0 = 通过（放行）
#   1 = 阻断（stderr 的 reason 会回给模型）
#   2 = 本脚本不适用（跳过检查，放行）

set -uo pipefail

# 从 stdin 读 hook payload（Claude Code 传入 JSON）
payload="$(cat 2>/dev/null || true)"
[[ -z "$payload" ]] && exit 2

# 提取待写文件路径（兼容 file_path / path 两种字段）
file_path="$(printf '%s' "$payload" \
  | sed -n 's/.*"file_path"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' \
  | head -1)"
[[ -z "$file_path" ]] && \
  file_path="$(printf '%s' "$payload" \
    | sed -n 's/.*"path"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -1)"
[[ -z "$file_path" ]] && exit 2

# ── 规则 1：未配门禁表就写源码 → 提醒（不阻断，只提示）────────────
case "$file_path" in
  *.py|*.ts|*.tsx|*.js|*.jsx|*.go|*.rs|*.java)
    if [[ ! -f .claude/quality-gates.md ]]; then
      # 不阻断：门禁表是可选项，只是强烈建议
      exit 0
    fi
    ;;
esac

# ── 规则 2：规格目录越权写入 → 阻断 ────────────────────────────────
# 只有 /spec /arch /tasks 三个命令该写 .claude/workflow/specs/ 下的文件。
# 其他阶段写入通常意味着「在错误的地方记录过程」。
case "$file_path" in
  */.claude/workflow/specs/*)
    # 允许 spec.md / architecture.md / tasks.md / status.md
    base="$(basename "$file_path")"
    case "$base" in
      spec.md|architecture.md|tasks.md|status.md) exit 0 ;;
      *)
        echo "阻断：只允许向 .claude/workflow/specs/ 写 spec.md / architecture.md / tasks.md / status.md 四个文件。本次试图写入 '$base'。其他内容请放到 docs/ 或 CHANGELOG.md。" >&2
        exit 1
        ;;
    esac
    ;;
esac

# ── 规则 3：constitution.md 只允许追加修订记录 ─────────────────────
# 常驻原则改动影响所有后续会话，必须经用户显式确认。
case "$file_path" in
  */.claude/constitution.md)
    echo "提示：修改 constitution.md（常驻原则）会影响所有后续会话。请确认已在『修订记录』中写明理由，且已获用户显式同意。" >&2
    # 不阻断，但强制模型看到这条提示
    exit 0
    ;;
esac

# ── 规则 4：写入 CLAUDE.md 时检查行数红线 ──────────────────────────
case "$file_path" in
  */CLAUDE.md|CLAUDE.md)
    if [[ -f "$file_path" ]]; then
      lines="$(wc -l < "$file_path")"
      if [[ "$lines" -gt 200 ]]; then
        echo "阻断：CLAUDE.md 已 $lines 行，超过 200 行红线（常驻上下文成本）。请先拆到 .claude/ 下按需加载的文档，再追加内容。" >&2
        exit 1
      fi
    fi
    ;;
esac

exit 0
