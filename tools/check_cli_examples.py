"""校验 CLI ``--help`` 示例（顶层与每个子命令）：可解析、参数合法、引用真实文件。

用法：
    python tools/check_cli_examples.py

检查失败时退出码为 1。CI 与 scripts/check.sh 会执行本工具，避免示例漂移成
不存在的路径或已删除的参数。
"""

from __future__ import annotations

import argparse
import shlex
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


def _parsers(root: Path) -> tuple[Any, Any]:
    try:
        from platoon.cli import _build_parser
    except ImportError:
        sys.path.insert(0, str(root / "src"))
        from platoon.cli import _build_parser

    return _build_parser()


def examples(root: Path = ROOT) -> dict[str, list[str]]:
    """返回 ``{子命令: [示例命令行, ...]}``，来源是各子命令的 epilog。"""
    _, sub = _parsers(root)
    result: dict[str, list[str]] = {}
    for name, command_parser in sub.choices.items():
        lines: list[str] = []
        in_examples = False
        for raw in (command_parser.epilog or "").splitlines():
            line = raw.strip()
            if line == "示例：":
                in_examples = True
                continue
            if in_examples and line:
                lines.append(line)
        result[name] = lines
    return result


def top_level_examples(root: Path = ROOT) -> list[str]:
    """返回 ``platoon --help`` 末尾的示例命令行。"""
    parser, _ = _parsers(root)
    lines: list[str] = []
    in_examples = False
    for raw in (parser.epilog or "").splitlines():
        line = raw.strip()
        if line == "示例：":
            in_examples = True
            continue
        if in_examples and line.startswith("退出码："):
            break
        if in_examples and line:
            lines.append(line)
    return lines


def _check_top_level_line(line: str, sub: Any, root: Path) -> list[str]:
    try:
        tokens = shlex.split(line)
    except ValueError as exc:
        return [f"顶层示例无法拆分（{exc}）：{line}"]
    if not tokens or tokens[0] != "platoon":
        return [f"顶层示例必须以 platoon 开头：{line}"]
    if len(tokens) < 2 or tokens[1] not in sub.choices:
        return [f"顶层示例引用了未知子命令：{line}"]
    return _check_line(tokens[1], line, sub.choices[tokens[1]], root)


def _check_line(command: str, line: str, parser: Any, root: Path) -> list[str]:
    problems: list[str] = []
    try:
        tokens = shlex.split(line)
    except ValueError as exc:
        return [f"{command}: 示例无法拆分（{exc}）：{line}"]

    if not tokens or tokens[0] != "platoon":
        return [f"{command}: 示例必须以 platoon 开头：{line}"]
    if len(tokens) < 2 or tokens[1] != command:
        return [f"{command}: 示例子命令不匹配：{line}"]

    try:
        parser.parse_args(tokens[2:])
    except SystemExit:
        problems.append(f"{command}: 示例参数无法解析：{line}")

    for token in tokens[2:]:
        if token.startswith("examples/") and not (root / token).exists():
            problems.append(f"{command}: 示例引用的文件不存在：{token}")
    return problems


def problems(root: Path = ROOT) -> list[str]:
    """返回全部示例问题；空列表表示通过。"""
    _, sub = _parsers(root)
    result: list[str] = []
    top_level = top_level_examples(root)
    if not top_level:
        result.append("顶层帮助: 缺少示例")
    for line in top_level:
        result.extend(_check_top_level_line(line, sub, root))
    for command, lines in examples(root).items():
        if not lines:
            result.append(f"{command}: 缺少 --help 示例")
            continue
        for line in lines:
            result.extend(_check_line(command, line, sub.choices[command], root))
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="检查 CLI 帮助示例是否可解析、路径是否存在")
    parser.add_argument("--root", type=Path, default=ROOT, help="仓库根目录")
    args = parser.parse_args(argv)

    issues = problems(args.root)
    all_examples = examples(args.root)
    top_level = top_level_examples(args.root)
    if issues:
        print("CLI 示例检查失败：")
        for issue in issues:
            print(f"  - {issue}")
        return 1

    total = sum(len(lines) for lines in all_examples.values())
    print(
        f"CLI 示例检查通过：{len(all_examples)} 个子命令，{total} 条子命令示例，{len(top_level)} 条顶层示例"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
