#!/usr/bin/env bash
# 发布脚本共用的解释器/依赖解析。只被同目录下的 launch/demo/clean 引用。
set -euo pipefail

if [ -n "${PLATOON_ROOT:-}" ]; then
  ROOT="$(cd "$PLATOON_ROOT" && pwd)"
else
  ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
fi

if [ -n "${PLATOON_PYTHON:-}" ]; then
  PYTHON_BIN="$PLATOON_PYTHON"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
elif command -v python >/dev/null 2>&1; then
  PYTHON_BIN="python"
else
  PYTHON_BIN="python3"
fi

# 解析出的解释器命令。调用方在 ensure_platoon 返回后读取它。
PLATOON_PYTHON_CMD=""

_venv_python() {
  # Git Bash / MSYS 下 venv 是 Scripts/python.exe；Android/Termux 与 Linux 是 bin/python。
  if [ -x "$ROOT/.venv/bin/python" ]; then
    printf '%s\n' "$ROOT/.venv/bin/python"
  elif [ -x "$ROOT/.venv/Scripts/python.exe" ]; then
    printf '%s\n' "$ROOT/.venv/Scripts/python.exe"
  fi
}

_platoon_python() {
  local venv_python
  venv_python="$(_venv_python)"
  if [ -n "$venv_python" ]; then
    printf '%s\n' "$venv_python"
  else
    printf '%s\n' "$PYTHON_BIN"
  fi
}

_require_python_311() {
  "$1" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'
}

# 优先使用已经能 import platoon + yaml 的解释器；否则在仓库内建 .venv 并做可编辑安装。
# 必须在当前 shell 直接调用，不要用 $(...)：源码回退需要 export PYTHONPATH，
# 命令替换会把它丢在子 shell 里，导致后续 `python -m platoon` 找不到模块。
ensure_platoon() {
  local py
  py="$(_platoon_python)"

  if ! _require_python_311 "$py"; then
    printf '需要 Python 3.11 或更高，当前解释器 %s 是 %s。\n' \
      "$py" "$("$py" --version 2>&1)" >&2
    printf '请用 python3.11 / python3.12 / python3.13 创建虚拟环境，或用 pyenv/uv 切换版本后重试。\n' >&2
    return 1
  fi

  if "$py" -c 'import platoon, yaml' >/dev/null 2>&1; then
    PLATOON_PYTHON_CMD="$py"
    return 0
  fi

  # 从源码树运行只需要 PyYAML，不强制先安装 platoon 本身。
  if PYTHONPATH="$ROOT/src${PYTHONPATH:+:$PYTHONPATH}" \
      "$py" -c 'import platoon, yaml' >/dev/null 2>&1; then
    export PYTHONPATH="$ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
    PLATOON_PYTHON_CMD="$py"
    return 0
  fi

  if [ -z "$(_venv_python)" ]; then
    "$PYTHON_BIN" -m venv "$ROOT/.venv"
  fi
  py="$(_venv_python)"
  "$py" -m pip install --quiet --disable-pip-version-check -e "$ROOT"

  if ! "$py" -c 'import platoon, yaml' >/dev/null 2>&1; then
    printf '无法导入 platoon，请检查 %s\n' "$ROOT" >&2
    return 1
  fi
  PLATOON_PYTHON_CMD="$py"
}
