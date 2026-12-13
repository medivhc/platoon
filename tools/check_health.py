"""模块健康度检查：防止单个源码模块重新膨胀成难维护的巨石。

默认扫描 ``src/platoon``（跳过 vendored 的 ``_vendor``），任何模块超过
``--max-lines`` 即失败。``scripts/check.sh``、``scripts/check.ps1`` 与 CI 都会
运行本脚本，测试套件里也有同样的护栏，避免模块规模悄悄回退。
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE = ROOT / "src" / "platoon"
DEFAULT_MAX_LINES = 1000
EXCLUDED_PARTS = frozenset({"_vendor", "__pycache__"})


def module_line_counts(source: Path) -> dict[str, int]:
    """返回 ``相对路径 -> 行数``，跳过 vendored 与缓存目录。"""
    counts: dict[str, int] = {}
    for path in sorted(source.rglob("*.py")):
        relative = path.relative_to(source)
        if EXCLUDED_PARTS.intersection(relative.parts):
            continue
        counts[relative.as_posix()] = len(path.read_text(encoding="utf-8").splitlines())
    return counts


def oversized_modules(counts: dict[str, int], max_lines: int) -> list[str]:
    """返回超过行数上限的模块说明，按行数从大到小排序。"""
    return [
        f"{name}: {lines} 行（上限 {max_lines}）"
        for name, lines in sorted(counts.items(), key=lambda item: item[1], reverse=True)
        if lines > max_lines
    ]


def check(source: Path, *, max_lines: int) -> list[str]:
    counts = module_line_counts(source)
    if not counts:
        return [f"没有找到可检查的模块：{source}"]
    return oversized_modules(counts, max_lines)


def _largest(counts: dict[str, int]) -> tuple[str, int]:
    return max(counts.items(), key=lambda item: item[1])


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="检查源码模块行数是否超过健康上限")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE, help="要扫描的源码目录")
    parser.add_argument(
        "--max-lines",
        type=int,
        default=DEFAULT_MAX_LINES,
        help=f"单模块行数上限（默认 {DEFAULT_MAX_LINES}）",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.max_lines <= 0:
        parser.error("--max-lines 必须是正整数")

    counts = module_line_counts(args.source)
    problems = oversized_modules(counts, args.max_lines)
    if problems:
        print("模块健康度检查失败：", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    name, lines = _largest(counts)
    print(f"模块健康度检查通过：{len(counts)} 个模块，最大 {name}（{lines} 行，上限 {args.max_lines}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
