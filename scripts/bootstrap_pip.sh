#!/usr/bin/env bash
# 为 venv 引导 pip，不依赖 `python -m ensurepip`。
#
# 某些 uv 管理的 Python 3.12 环境里 ensurepip 会直接退出 1，导致
# `python -m venv` 与后续 pip 安装一起中断。install.sh 用 --without-pip
# 创建 venv，再调用本脚本：
#   1. venv 已有 pip：直接返回；
#   2. 有 uv：`uv pip install --python <venv-python> pip`；
#   3. uv 不可用或失败：下载 get-pip.py 并执行。
#
# 用法：scripts/bootstrap_pip.sh /path/to/venv/bin/python
#
# 环境变量：
#   PLATOON_GET_PIP_URL  get-pip.py 地址；默认 https://bootstrap.pypa.io/get-pip.py
#                        测试可指向 file:// 或本地 HTTP 服务。
set -euo pipefail

VENV_PYTHON="${1:-}"
GET_PIP_URL="${PLATOON_GET_PIP_URL:-https://bootstrap.pypa.io/get-pip.py}"

if [ -z "$VENV_PYTHON" ]; then
  printf '用法：%s <venv-python>\n' "$0" >&2
  exit 2
fi
if [ ! -x "$VENV_PYTHON" ]; then
  printf '错误：找不到可执行的 venv Python：%s\n' "$VENV_PYTHON" >&2
  exit 1
fi

_has_pip() {
  "$VENV_PYTHON" -m pip --version >/dev/null 2>&1
}

_download_get_pip() {
  target="$1"
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL "$GET_PIP_URL" -o "$target"
  elif command -v wget >/dev/null 2>&1; then
    wget -q "$GET_PIP_URL" -O "$target"
  else
    "$VENV_PYTHON" - "$GET_PIP_URL" "$target" <<'PY'
import sys
import urllib.request

try:
    urllib.request.urlretrieve(sys.argv[1], sys.argv[2])
except Exception as exc:  # noqa: BLE001 - 下载失败只需可读提示，不暴露 traceback
    print(f"下载失败：{exc}", file=sys.stderr)
    raise SystemExit(1) from None
PY
  fi
}

if _has_pip; then
  exit 0
fi

if command -v uv >/dev/null 2>&1; then
  printf '==> 使用 uv pip 引导 pip（跳过 ensurepip）\n'
  if uv pip install --python "$VENV_PYTHON" --quiet pip; then
    if _has_pip; then
      exit 0
    fi
  fi
  printf '    警告：uv pip 引导 pip 失败，回退 get-pip.py\n' >&2
fi

printf '==> 使用 get-pip.py 引导 pip\n'
TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/platoon-get-pip.XXXXXX")"
trap 'rm -rf "$TMP_DIR"' EXIT

if ! _download_get_pip "$TMP_DIR/get-pip.py"; then
  printf '错误：下载 get-pip.py 失败（%s）。请检查网络，或安装 uv 后重试。\n' \
    "$GET_PIP_URL" >&2
  exit 1
fi

if ! "$VENV_PYTHON" "$TMP_DIR/get-pip.py" --quiet --disable-pip-version-check; then
  printf '错误：get-pip.py 执行失败。请检查网络与 Python 环境后重试。\n' >&2
  exit 1
fi

if ! _has_pip; then
  printf '错误：无法为 %s 引导 pip。请安装 uv、检查网络，或手动安装 pip 后重试。\n' \
    "$VENV_PYTHON" >&2
  exit 1
fi
