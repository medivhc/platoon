#!/usr/bin/env bash
# 一键发布演练（POSIX）：vet → test → build/打包 → 安装/冒烟 → 输出发布检查单。
#
# 这是 scripts/rehearse_release.py 的 shell 入口，负责解析发布环境、调用同一套
# 发布门槛并把产物与仍需人工执行的外部动作追加到 Markdown 检查单中。发布步骤本身
# 只在 rehearse_release.py 里维护，避免两套脚本各跑各的。
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=./_common.sh
source "$SCRIPT_DIR/_common.sh"
cd "$ROOT"

PROFILE="full"
REPORT=""
PYTHON_OVERRIDE=""
ONLY_ARGS=()
SKIP_ARGS=()
EXTRA_ARGS=()
DRY_RUN=0
JSON=0

usage() {
  cat <<'EOF'
用法: scripts/release-drill.sh [选项]

一键执行发布演练：版本与可追溯性、lint/格式/类型、全量测试、构建、
干净安装、安装 smoke 与端到端验收，并输出 Markdown 发布检查单。

选项:
  --profile quick|standard|full  步骤集合，默认 full
  --quick / --standard / --full  --profile 的快捷写法
  --only ID[,ID...]              只跑指定步骤，可重复
  --skip ID[,ID...]              跳过指定步骤，可重复
  --python PATH                  执行门槛的解释器，默认仓库 .venv 或 python3
  --report PATH                  检查单路径，默认 release-drill.md
  --json                         向 stdout 输出机器可读摘要（进度写 stderr）
  --dry-run / --list             只打印计划与命令，不执行
  --fail-fast                    首次失败后停止后续步骤
  -h, --help                     显示本帮助

常用步骤 ID:
  version trace lint format types tests build wheel smoke install e2e

示例:
  scripts/release-drill.sh --quick
  scripts/release-drill.sh --report docs/acceptance/release-drill.md
  scripts/release-drill.sh --only version,trace --report /tmp/drill.md
EOF
}

need_value() {
  if [ "$#" -lt 2 ] || [ -z "$2" ]; then
    printf '选项 %s 需要一个值\n' "$1" >&2
    exit 2
  fi
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --profile)
      need_value "$@"
      PROFILE="$2"
      shift 2
      ;;
    --quick)
      PROFILE="quick"
      shift
      ;;
    --standard)
      PROFILE="standard"
      shift
      ;;
    --full)
      PROFILE="full"
      shift
      ;;
    --only)
      need_value "$@"
      ONLY_ARGS+=(--only "$2")
      shift 2
      ;;
    --skip)
      need_value "$@"
      SKIP_ARGS+=(--skip "$2")
      shift 2
      ;;
    --python)
      need_value "$@"
      PYTHON_OVERRIDE="$2"
      shift 2
      ;;
    --report)
      need_value "$@"
      REPORT="$2"
      shift 2
      ;;
    --json)
      JSON=1
      EXTRA_ARGS+=(--json)
      shift
      ;;
    --dry-run|--list)
      DRY_RUN=1
      EXTRA_ARGS+=(--dry-run)
      shift
      ;;
    --fail-fast)
      EXTRA_ARGS+=(--fail-fast)
      shift
      ;;
    --timeout)
      need_value "$@"
      EXTRA_ARGS+=(--timeout "$2")
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      printf '未知选项：%s\n\n' "$1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

case "$PROFILE" in
  quick|standard|full) ;;
  *)
    printf '未知 profile：%s（可选 quick / standard / full）\n' "$PROFILE" >&2
    exit 2
    ;;
esac

if [ -n "$PYTHON_OVERRIDE" ]; then
  PYTHON="$PYTHON_OVERRIDE"
  if ! "$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
    printf '需要 Python 3.11 或更高：%s 是 %s\n' \
      "$PYTHON" "$("$PYTHON" --version 2>&1)" >&2
    exit 1
  fi
else
  ensure_platoon
  PYTHON="$PLATOON_PYTHON_CMD"
fi

if [ -z "$REPORT" ] && [ "$DRY_RUN" -eq 0 ]; then
  REPORT="$ROOT/release-drill.md"
fi

CMD=("$PYTHON" scripts/rehearse_release.py --profile "$PROFILE" --python "$PYTHON")
CMD+=("${ONLY_ARGS[@]}")
CMD+=("${SKIP_ARGS[@]}")
CMD+=("${EXTRA_ARGS[@]}")
if [ -n "$REPORT" ]; then
  CMD+=(--report "$REPORT")
fi

_sha256() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk '{print $1}'
  else
    printf 'unavailable'
  fi
}

_append_checklist() {
  local report="$1"
  local status="$2"
  [ -f "$report" ] || return 0

  local branch head dirty python_version
  branch="$(git -C "$ROOT" rev-parse --abbrev-ref HEAD 2>/dev/null || printf 'unknown')"
  head="$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || printf 'unknown')"
  if [ -n "$(git -C "$ROOT" status --porcelain 2>/dev/null)" ]; then
    dirty="有未提交变更"
  else
    dirty="干净"
  fi
  python_version="$("$PYTHON" --version 2>&1)"

  {
    printf '\n## 发布检查单\n\n'
    if [ "$status" -eq 0 ]; then
      printf -- '- [x] 发布演练执行完成（退出码 0）\n'
    else
      printf -- '- [ ] 发布演练执行完成（退出码 %s，见上方失败详情）\n' "$status"
    fi
    printf -- '- [x] 检查项与耗时见上方步骤表\n'
    printf -- '- 分支：`%s` @ `%s`\n' "$branch" "$head"
    printf -- '- 工作树：%s\n' "$dirty"
    printf -- '- Python：%s\n' "$python_version"
    printf -- '- 检查单：`%s`\n' "$report"

    local dist_dir="$ROOT/dist"
    if [ -d "$dist_dir" ]; then
      local artifacts=()
      while IFS= read -r artifact; do
        [ -n "$artifact" ] && artifacts+=("$artifact")
      done < <(find "$dist_dir" -maxdepth 1 -type f \( -name '*.whl' -o -name '*.tar.gz' \) | sort)
      if [ "${#artifacts[@]}" -gt 0 ]; then
        printf -- '- [x] 构建产物：%s 个\n' "${#artifacts[@]}"
        local artifact
        for artifact in "${artifacts[@]}"; do
          printf '  - `%s` sha256 `%s`\n' "$(basename "$artifact")" "$(_sha256 "$artifact")"
        done
      else
        printf -- '- [ ] 构建产物：`dist/` 下没有 sdist / wheel（quick profile 或未跑 build）\n'
      fi
    else
      printf -- '- [ ] 构建产物：未生成 `dist/`（quick profile 或未跑 build）\n'
    fi

    printf '\n### 仍需人工执行的外部动作\n\n'
    printf -- '- [ ] 评审并合入 `main`\n'
    printf -- '- [ ] 确认版本号，更新 CHANGELOG / release notes\n'
    printf -- '- [ ] 创建 annotated tag 并推送\n'
    printf -- '- [ ] 上传 PyPI，创建 GitHub Release\n'
    printf -- '- [ ] 需要真实模型的场景由负责人提供 key 并人见证\n'
  } >> "$REPORT"
}

printf '发布演练 · profile=%s · 检查单=%s\n' "$PROFILE" "${REPORT:-仅标准输出}" >&2
set +e
"${CMD[@]}"
STATUS=$?
set -e

if [ -n "$REPORT" ] && [ "$DRY_RUN" -eq 0 ]; then
  _append_checklist "$REPORT" "$STATUS"
  if [ "$JSON" -eq 0 ]; then
    printf '检查单已写入：%s\n' "$REPORT" >&2
  fi
fi

if [ "$DRY_RUN" -eq 1 ] && [ "$STATUS" -eq 0 ]; then
  printf '发布演练计划已生成（未执行）。\n' >&2
elif [ "$STATUS" -eq 0 ]; then
  printf '发布演练通过。\n' >&2
else
  printf '发布演练失败（退出码 %s）。\n' "$STATUS" >&2
fi
exit "$STATUS"
