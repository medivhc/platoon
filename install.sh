#!/usr/bin/env bash
# Platoon 1.2 一键安装：创建 venv → pip 安装 → 验证入口 → 安装后 smoke e2e。
#
#   ./install.sh
#   ./install.sh --venv /opt/platoon-venv
#   ./install.sh --dev                  # 可编辑安装并带开发依赖
#   ./install.sh --wheel dist/platoon-1.2.0-py3-none-any.whl
#   ./install.sh --no-smoke
#   ./install.sh --report docs/acceptance/w17-install-smoke.md --json
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="${PLATOON_VENV:-$ROOT/.venv}"
if [ -n "${PLATOON_PYTHON:-}" ]; then
  PYTHON_BIN="$PLATOON_PYTHON"
  PYTHON_EXPLICIT=1
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
  PYTHON_EXPLICIT=0
elif command -v python >/dev/null 2>&1; then
  # Termux / 精简 Linux 可能只提供 `python`。
  PYTHON_BIN="python"
  PYTHON_EXPLICIT=0
else
  PYTHON_BIN="python3"
  PYTHON_EXPLICIT=0
fi
DEV=0
SMOKE=1
REUSE=0
WHEEL=""
REPORT=""
JSON=0

usage() {
  cat <<'EOF'
用法：./install.sh [选项]

选项：
  --venv PATH      虚拟环境目录（默认 ./.venv，或 $PLATOON_VENV）
  --python CMD     用于创建 venv 的 Python（默认 python3，或 $PLATOON_PYTHON）
  --dev            可编辑安装并安装开发依赖（pytest / ruff / mypy 等）
  --reuse          复用已有 venv，跳过 pip 安装；适合重复运行或离线环境
  --wheel PATH     从已有 wheel 安装，而不是从源码构建
  --no-smoke       安装后不运行 init → turn → task → replay smoke
  --report PATH    把 smoke 的 Markdown 报告写到指定路径
  --json           smoke 成功时向 stdout 输出 JSON 摘要；安装日志走 stderr
  -h, --help       显示帮助

默认 python3 低于 3.11 时，脚本会自动尝试 python3.13 / python3.12 / python3.11；
都不可用时用 --python 或 PLATOON_PYTHON 指定解释器。

示例：
  ./install.sh
  ./install.sh --python python3.12
  ./install.sh --dev --report /tmp/platoon-install-smoke.md
  ./install.sh --reuse
  ./install.sh --wheel dist/platoon-1.2.0-py3-none-any.whl

安装完成后：
  source .venv/bin/activate
  platoon --version
EOF
}

log() {
  if [ "$JSON" = 1 ]; then
    printf '%s\n' "$*" >&2
  else
    printf '%s\n' "$*"
  fi
}

die() {
  printf '错误：%s\n' "$*" >&2
  exit 1
}

_on_error() {
  status=$?
  printf '错误：安装失败（退出码 %s）。请检查网络、Python 3.11+ 与 pip；修复后可重试 ./install.sh。\n' "$status" >&2
  exit "$status"
}

trap _on_error ERR

while [ "$#" -gt 0 ]; do
  case "$1" in
    --venv)
      [ "$#" -ge 2 ] || die "--venv 缺少路径"
      VENV="$2"
      shift 2
      ;;
    --python)
      [ "$#" -ge 2 ] || die "--python 缺少命令"
      PYTHON_BIN="$2"
      PYTHON_EXPLICIT=1
      shift 2
      ;;
    --dev)
      DEV=1
      shift
      ;;
    --reuse)
      REUSE=1
      shift
      ;;
    --wheel)
      [ "$#" -ge 2 ] || die "--wheel 缺少路径"
      WHEEL="$2"
      shift 2
      ;;
    --no-smoke)
      SMOKE=0
      shift
      ;;
    --report)
      [ "$#" -ge 2 ] || die "--report 缺少路径"
      REPORT="$2"
      shift 2
      ;;
    --json)
      JSON=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      die "未知参数：$1（用 --help 查看用法）"
      ;;
  esac
done

_python_is_supported() {
  "$1" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1
}

# 默认 python3 可能仍是系统自带的 3.8/3.9。未显式指定解释器时，自动尝试常见版本化命令，
# 让 README 里的 `./install.sh` 在 pyenv / 发行版并存多版本时也能直接跑通。
# `--reuse` 复用已有 venv，不创建也不安装，因此不再要求外层系统 Python 满足版本要求。
if [ "$REUSE" = 0 ]; then
  if [ "$PYTHON_EXPLICIT" = 0 ] && ! _python_is_supported "$PYTHON_BIN"; then
    for candidate in python3.13 python3.12 python3.11; do
      if command -v "$candidate" >/dev/null 2>&1 && _python_is_supported "$candidate"; then
        log "==> 默认 python3 不满足 Python 3.11+，改用 $candidate"
        PYTHON_BIN="$candidate"
        break
      fi
    done
  fi

  command -v "$PYTHON_BIN" >/dev/null 2>&1 || die "找不到 Python：$PYTHON_BIN"
  _python_is_supported "$PYTHON_BIN" \
    || die "Platoon 需要 Python 3.11+，当前为 $("$PYTHON_BIN" --version 2>&1)；请用 --python python3.12 或 PLATOON_PYTHON=python3.12 指定解释器"
fi

case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*) BIN_DIR="$VENV/Scripts"; EXE=".exe" ;;
  *) BIN_DIR="$VENV/bin"; EXE="" ;;
esac
if [ -n "${ANDROID_ROOT:-}" ]; then
  log "==> 检测到 Android/Termux：使用 POSIX 入口，端口请使用 1024 以上"
fi
VENV_PY="$BIN_DIR/python$EXE"
VENV_PLATOON="$BIN_DIR/platoon$EXE"

if [ -n "$WHEEL" ] && [ "$DEV" = 1 ]; then
  die "--wheel 与 --dev 不能同时使用"
fi
if [ -n "$WHEEL" ] && [ ! -f "$WHEEL" ]; then
  die "wheel 不存在：$WHEEL"
fi
if [ "$REUSE" = 1 ] && [ -n "$WHEEL" ]; then
  die "--reuse 与 --wheel 不能同时使用"
fi

log "==> 仓库：$ROOT"
log "==> 虚拟环境：$VENV"
if [ "$REUSE" = 1 ]; then
  [ -x "$VENV_PY" ] \
    || die "无法复用 venv：$VENV_PY 不存在；请先运行 ./install.sh，或去掉 --reuse"
  [ -x "$VENV_PLATOON" ] \
    || die "无法复用 venv：$VENV_PLATOON 不存在；请去掉 --reuse 重新安装"
  log "==> 复用已安装的 venv（跳过 pip 安装）"
else
  if [ ! -x "$VENV_PY" ]; then
    log "==> 创建 venv（$("$PYTHON_BIN" --version 2>&1)）"
    # 不调用 ensurepip：部分 uv 管理的 Python 3.12 环境里 `-m ensurepip`
    # 会直接退出 1，让 venv 创建与后续 pip 安装一起中断。pip 由下面的
    # bootstrap_pip.sh 引导（uv pip 优先，get-pip.py 回退）。
    "$PYTHON_BIN" -m venv --without-pip "$VENV"
  else
    log "==> 复用已有 venv"
  fi
  [ -x "$VENV_PY" ] || die "venv 创建失败：$VENV_PY 不存在"

  if ! "$VENV_PY" -m pip --version >/dev/null 2>&1; then
    log "==> 引导 pip（uv pip 优先，get-pip.py 回退）"
    if [ "$JSON" = 1 ]; then
      bash "$ROOT/scripts/bootstrap_pip.sh" "$VENV_PY" >&2
    else
      bash "$ROOT/scripts/bootstrap_pip.sh" "$VENV_PY"
    fi
  fi

  log "==> 升级 pip"
  "$VENV_PY" -m pip install --quiet --disable-pip-version-check --upgrade pip \
    || log "    警告：pip 升级失败，继续使用现有 pip"

  if [ -n "$WHEEL" ]; then
    log "==> pip install wheel：$WHEEL"
    "$VENV_PY" -m pip install --quiet --disable-pip-version-check "$WHEEL"
  elif [ "$DEV" = 1 ]; then
    log "==> pip install -e \".[dev]\""
    "$VENV_PY" -m pip install --quiet --disable-pip-version-check -e "$ROOT[dev]"
  else
    log "==> pip install ."
    "$VENV_PY" -m pip install --quiet --disable-pip-version-check "$ROOT"
  fi
fi

EXPECTED_VERSION="$(
  "$VENV_PY" - "$ROOT/pyproject.toml" <<'PY' 2>/dev/null || true
import sys
import tomllib

with open(sys.argv[1], "rb") as handle:
    print(tomllib.load(handle)["project"]["version"])
PY
)"

log "==> 验证控制台入口与模块入口"
CONSOLE_VERSION="$("$VENV_PLATOON" --version)"
MODULE_VERSION="$("$VENV_PY" -m platoon --version)"
if [ -n "$EXPECTED_VERSION" ]; then
  [ "$CONSOLE_VERSION" = "platoon $EXPECTED_VERSION" ] \
    || die "控制台入口版本不符：$CONSOLE_VERSION（期望 platoon $EXPECTED_VERSION）"
  [ "$MODULE_VERSION" = "platoon $EXPECTED_VERSION" ] \
    || die "模块入口版本不符：$MODULE_VERSION（期望 platoon $EXPECTED_VERSION）"
fi
log "    $CONSOLE_VERSION"
log "    $MODULE_VERSION"

if [ "$SMOKE" = 0 ]; then
  if [ "$JSON" = 1 ]; then
    printf '{"ok":true,"version":"%s","venv":"%s","smoke":false,"reuse":%s}\n' \
      "${EXPECTED_VERSION:-unknown}" "$VENV" "$([ "$REUSE" = 1 ] && printf true || printf false)"
  else
    log ""
    log "安装完成（已跳过 smoke）。启用环境："
    log "  source \"$BIN_DIR/activate\""
    log "  platoon --version"
  fi
  exit 0
fi

SMOKE_ARGS=(--platoon "$VENV_PLATOON" --python "$VENV_PY")
if [ -n "$REPORT" ]; then
  SMOKE_ARGS+=(--report "$REPORT")
fi
if [ "$JSON" = 1 ]; then
  SMOKE_ARGS+=(--json)
fi

log "==> 安装后 smoke：init → turn → task → replay"
"$VENV_PY" "$ROOT/scripts/smoke_e2e.py" "${SMOKE_ARGS[@]}"

if [ "$JSON" = 0 ]; then
  log ""
  log "安装完成。启用环境："
  log "  source \"$BIN_DIR/activate\""
  log "  platoon --version"
fi
