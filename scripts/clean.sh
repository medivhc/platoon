#!/usr/bin/env bash
# 单命令清理发布会产生的本地文件。默认保留 .venv，--all 连虚拟环境一起删。
#
#   ./scripts/clean.sh
#   ./scripts/clean.sh --all
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=./_common.sh
source "$SCRIPT_DIR/_common.sh"

KEEP_VENV=1
if [ "${1:-}" = "--all" ]; then
  KEEP_VENV=0
elif [ "$#" -gt 0 ]; then
  printf '用法：%s [--all]\n' "$0" >&2
  exit 1
fi

TARGETS=(recordings build dist .pytest_cache .mypy_cache .ruff_cache report.xml)
if [ "$KEEP_VENV" -eq 0 ]; then
  TARGETS+=(.venv)
fi

found=0
for rel in "${TARGETS[@]}"; do
  path="$ROOT/$rel"
  if [ -e "$path" ] || [ -L "$path" ]; then
    rm -rf "$path"
    printf 'removed %s\n' "$rel"
    found=1
  fi
done

for dir in src tests tools; do
  [ -d "$ROOT/$dir" ] || continue
  while IFS= read -r -d '' cache; do
    rm -rf "$cache"
    printf 'removed %s\n' "${cache#"$ROOT/"}"
    found=1
  done < <(find "$ROOT/$dir" -type d -name __pycache__ -prune -print0)
done

while IFS= read -r -d '' egg; do
  rm -rf "$egg"
  printf 'removed %s\n' "${egg#"$ROOT/"}"
  found=1
done < <(find "$ROOT/src" -maxdepth 2 -type d -name '*.egg-info' -prune -print0)

if [ "$found" -eq 0 ]; then
  printf '没有需要清理的文件\n'
fi
