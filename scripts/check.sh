#!/usr/bin/env bash
# 本地验收（POSIX）：测试 + lint + 类型检查 + 可追溯性。CI 的 Linux 任务执行同样的命令。
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=./_common.sh
source "$SCRIPT_DIR/_common.sh"
cd "$ROOT"

ensure_platoon
PYTHON="$PLATOON_PYTHON_CMD"

ruff check .
ruff format --check .
mypy
"$PYTHON" -m pytest -q
"$PYTHON" tools/check_trace.py
"$PYTHON" tools/check_docs.py --verify-count
"$PYTHON" tools/check_health.py
"$PYTHON" tools/check_cli_examples.py
"$PYTHON" tools/cli_reference.py --check
"$PYTHON" tools/acceptance_matrix.py --check
