#!/usr/bin/env bash
# 单命令启动：默认打开示例组织；也可以把参数原样传给 `platoon run`。
#
#   ./scripts/launch.sh
#   ./scripts/launch.sh examples/demo/org.yaml --script examples/demo/turns.yaml
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=./_common.sh
source "$SCRIPT_DIR/_common.sh"
cd "$ROOT"

if [ "$#" -eq 0 ]; then
  set -- examples/demo/org.yaml
fi

ensure_platoon
PYTHON="$PLATOON_PYTHON_CMD"
exec "$PYTHON" -m platoon run "$@"
