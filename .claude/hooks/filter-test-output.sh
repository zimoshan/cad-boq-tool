#!/usr/bin/env bash
# 测试输出精准过滤器（Claude Code PreToolUse hook）
#
# 作用：把 pytest / npm test / go test 的输出在进入上下文前裁剪为
#       只含 FAIL / ERROR 及其后 5 行（最多 100 行），避免数千行
#       passing 噪音污染上下文。
#
# 两个必须知道的实现约束（都是踩过的坑）：
#
#   1. 不可用 jq。多数 Windows 环境没有 jq，而 jq 缺失时脚本会静默
#      返回 {} —— 过滤器看起来在跑，实际从未生效。改用 Python（目标
#      仓库必然有），并在找不到 Python 时向 stderr 明确报错。
#
#   2. 不可直接接 `| grep | head`。管道的退出码取自最后一个命令（head
#      永远返回 0），会把测试失败伪装成通过 —— 这违反「不伪装通过」原则。
#      本脚本把原始退出码注入输出流（__EXIT_CODE__=N），让模型看得见。
#
# 安装：
#   mkdir -p .claude/hooks
#   cp filter-test-output.sh .claude/hooks/
#   chmod +x .claude/hooks/filter-test-output.sh
#   然后把 settings.hooks.example.json 的 PreToolUse 段合并进 .claude/settings.json
#   用 /hooks 验证是否出现在 PreToolUse 下
#
# 自检：
#   echo '{"tool_name":"Bash","tool_input":{"command":"pytest -q"}}' | bash .claude/hooks/filter-test-output.sh
#   期望输出含 __EXIT_CODE__ 且 permissionDecision=allow

set -uo pipefail

# stdin 是 hook payload，先取走；随后 stdin 要留给 python 的代码体
PAYLOAD="$(cat 2>/dev/null || true)"

# ── 找可用的 python（优先级：python > python3 > py，须实跑验证）─────
# 坑：Windows 的 python3 常指向 WindowsApps 存根——command -v 能命中，
# 但一运行就静默失败（exit 49、无输出）。只看 command -v 会选中死存根，
# 过滤器"看似在跑、实际从未生效"。因此必须实跑 `-c "import sys"` 验证。
PY=""
for c in python3 python py; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c "import sys" >/dev/null 2>&1; then
    PY="$c"
    break
  fi
done

if [[ -z "$PY" ]]; then
  # 不静默失败：让模型和用户看得见过滤器没生效
  echo "[filter-test-output] 未找到可用的 python3/python/py（遇到的都疑似 WindowsApps 存根），本次按原样放行。" >&2
  echo '{}'
  exit 0
fi

PAYLOAD="$PAYLOAD" "$PY" - <<'PYEOF'
import json
import os
import re
import sys

# 命中测试命令才改写（覆盖 uv run pytest / pytest / npm run test / go test 等）
PATTERN = (
    r"(^|[\s;&|]+)"
    r"(uv\s+run\s+pytest|pytest|npm\s+test|npm\s+run\s+test|pnpm\s+test|pnpm\s+run\s+test|go\s+test)"
    r"(\s|;|&|\||$)"
)

MARKER = "__EXIT_CODE__"


def emit(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False))
    sys.stdout.write("\n")


def main():
    raw = os.environ.get("PAYLOAD", "")
    try:
        data = json.loads(raw) if raw.strip() else {}
    except Exception:
        emit({})
        return

    if data.get("tool_name") != "Bash":
        emit({})
        return

    cmd = (data.get("tool_input") or {}).get("command", "") or ""

    if not cmd or not re.search(PATTERN, cmd):
        emit({})
        return

    # 已包装过则不再包装，避免嵌套
    if MARKER in cmd:
        emit({})
        return

    # 关键：用 {} 组合把原始退出码注入输出流，再交给 grep 过滤。
    # 这样测试失败时模型会看到 "__EXIT_CODE__=1"，不会把失败读成通过；
    # 成功时也会显式输出 "__EXIT_CODE__=0"，避免「空输出」被误读为命令没跑。
    filtered = (
        "{ " + cmd + " 2>&1; echo \"" + MARKER + "=$?\"; }"
        " | grep -A 5 -E '(FAIL|ERROR|error:|" + MARKER + "=)'"
        " | head -100"
    )

    emit({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "updatedInput": {"command": filtered},
        }
    })


if __name__ == "__main__":
    main()
PYEOF
