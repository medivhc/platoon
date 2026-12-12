#!/usr/bin/env bash
# 单命令演示：跑完示例组织 → 导出录制 → 立刻确定性回放。
#
#   ./scripts/demo.sh
#   PLATOON_DEMO_OUT=/tmp/demo ./scripts/demo.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=./_common.sh
source "$SCRIPT_DIR/_common.sh"
cd "$ROOT"

ensure_platoon
PYTHON="$PLATOON_PYTHON_CMD"
OUT="${PLATOON_DEMO_OUT:-$ROOT/recordings/demo}"
RECORDING="$OUT/run.json"
mkdir -p "$OUT"

printf '== 1/2 运行示例组织：人类 → PM → dev / qa ==\n'
"$PYTHON" -m platoon run "$ROOT/examples/demo/org.yaml" \
  --script "$ROOT/examples/demo/turns.yaml" \
  --record-dir "$OUT" \
  --submit "交付登录功能" \
  --acceptance "可以登录" \
  --to pm \
  --wait 10 \
  --wait-state succeeded \
  --export "$RECORDING" \
  --json

printf '\n== 2/2 确定性回放同一份录制（不调用模型） ==\n'
"$PYTHON" -m platoon replay "$RECORDING" --task t1

printf '\n录制已保存：%s\n' "$RECORDING"
printf '也可以手动回放：python -m platoon replay %s\n' "$RECORDING"
