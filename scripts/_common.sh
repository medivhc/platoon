#!/usr/bin/env bash
# 发布脚本共用的解释器/依赖解析。只被同目录下的 launch/demo/clean 引用。
set -euo pipefail

if [ -n "${PLATOON_ROOT:-}" ]; then
  ROOT="$(cd "$PLATOON_ROOT" && pwd)"
else
  ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
fi

PYTHON_BIN="${PLATOON_PYTHON:-python3}"

_platoon_python() {
  if [ -x "$ROOT/.venv/bin/python" ]; then
    printf '%s\n' "$ROOT/.venv/bin/python"
  else
    printf '%s\n' "$PYTHON_BIN"
  fi
}

# 优先使用已经能 import platoon + yaml 的解释器；否则在仓库内建 .venv 并做可编辑安装。
# 成功时把解释器路径打印到 stdout，调用方用 $(ensure_platoon) 接住。
ensure_platoon() {
  local py
  py="$(_platoon_python)"

  if "$py" -c 'import platoon, yaml' >/dev/null 2>&1; then
    printf '%s\n' "$py"
    return 0
  fi

  # 从源码树运行只需要 PyYAML，不强制先安装 platoon 本身。
  if PYTHONPATH="$ROOT/src${PYTHONPATH:+:$PYTHONPATH}" \
      "$py" -c 'import platoon, yaml' >/dev/null 2>&1; then
    export PYTHONPATH="$ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
    printf '%s\n' "$py"
    return 0
  fi

  if [ ! -x "$ROOT/.venv/bin/python" ]; then
    "$PYTHON_BIN" -m venv "$ROOT/.venv"
  fi
  py="$ROOT/.venv/bin/python"
  "$py" -m pip install --quiet --disable-pip-version-check -e "$ROOT"

  if ! "$py" -c 'import platoon, yaml' >/dev/null 2>&1; then
    printf '无法导入 platoon，请检查 %s\n' "$ROOT" >&2
    return 1
  fi
  printf '%s\n' "$py"
}
