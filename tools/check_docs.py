"""文档一致性检查：README 用户旅程、子命令覆盖、测试计数与相对链接。

用法：
    python tools/check_docs.py                 # 静态检查
    python tools/check_docs.py --verify-count  # 再运行 pytest --collect-only 校验计数

检查失败时退出码为 1。CI 与 scripts/check.sh 会带上 ``--verify-count``，
避免 README / 用户指南的测试计数再次漂移。
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent

JOURNEY = (
    "## 1. 安装",
    "## 2. 首次运行",
    "## 3. 核心场景",
    "## 4. 故障排查",
    "## 5. 发布与验收（维护者）",
)

COUNT = re.compile(r"(\d+) passed(?:,| /) (\d+) skipped")
LINK = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
COMMAND_REF = re.compile(r"\bplatoon[ \t]+([a-z][a-z0-9-]*)\b")
HELP_GROUP_LINE = re.compile(r"^ {4}([a-z][a-z0-9-]+) {2,}\S", re.MULTILINE)

# 面向新用户的文档：链接、命令引用与教程索引都要求自洽。
USER_DOCS = (
    "README.md",
    "docs/USER-GUIDE.md",
    "docs/QUICKSTART.md",
    "docs/tutorial/README.md",
    "docs/tutorial/01-install.md",
    "docs/tutorial/02-first-task.md",
    "docs/tutorial/03-acceptance-loop.md",
    "docs/tutorial/04-members-and-approval.md",
    "docs/tutorial/05-replay-and-compare.md",
    "docs/tutorial/FAQ.md",
)

# 这些文档既含历史计数，也含当前基线；只校验每篇的第一次出现。
CURRENT_COUNT_DOCS = ("README.md", "docs/USER-GUIDE.md", "docs/ROADMAP.md", "CHANGELOG.md")


def _build_parser(root: Path) -> tuple[Any, Any]:
    try:
        from platoon.cli import _build_parser as build
    except ImportError:
        sys.path.insert(0, str(root / "src"))
        from platoon.cli import _build_parser as build

    return build()


def _commands(root: Path) -> list[str]:
    """从 CLI 解析器读取全部子命令，避免文档清单与实现脱节。"""
    _, sub = _build_parser(root)
    return sorted(sub.choices)


def _help_group_problems(epilog: str, commands: list[str]) -> list[str]:
    """帮助里的命令分组必须覆盖全部子命令，且不残留已删除的命令。"""
    start = epilog.find("命令分组：")
    end = epilog.find("示例：", start)
    section = epilog[start : end if end >= 0 else len(epilog)]
    grouped = set(HELP_GROUP_LINE.findall(section))
    problems = [f"platoon --help 命令分组缺少子命令：{name}" for name in commands if name not in grouped]
    problems.extend(
        f"platoon --help 命令分组包含不存在的子命令：{name}" for name in sorted(grouped - set(commands))
    )
    return problems


def _journey_problems(text: str) -> list[str]:
    positions = [text.find(heading) for heading in JOURNEY]
    problems = [
        f"README 缺少章节：{heading}"
        for heading, position in zip(JOURNEY, positions, strict=True)
        if position < 0
    ]
    found = [position for position in positions if position >= 0]
    if found and found != sorted(found):
        problems.append("README 用户旅程章节顺序应为：" + " → ".join(JOURNEY))
    return problems


def _command_table_problems(text: str, commands: list[str]) -> list[str]:
    start = text.find("## CLI 命令速查")
    if start < 0:
        return ["README 缺少“CLI 命令速查”章节"]
    end = text.find("\n## ", start)
    section = text[start : end if end >= 0 else len(text)]
    return [f"README 命令表缺少子命令：{name}" for name in commands if f"| `{name}` |" not in section]


def _first_count(text: str) -> tuple[int, int] | None:
    match = COUNT.search(text)
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2))


def _current_count_problems(docs: dict[str, str]) -> list[str]:
    """校验当前基线计数：README / 用户指南 / 路线图 / CHANGELOG 的首次出现。"""
    seen: dict[tuple[int, int], list[str]] = {}
    problems: list[str] = []
    for name, text in docs.items():
        pair = _first_count(text)
        if pair is None:
            problems.append(f"{name} 未找到当前测试计数（N passed, M skipped）")
            continue
        seen.setdefault(pair, []).append(name)
    if len(seen) > 1:
        detail = "；".join(
            f"{passed} passed / {skipped} skipped（{', '.join(names)}）"
            for (passed, skipped), names in sorted(seen.items())
        )
        problems.append(f"当前基线测试计数不一致：{detail}")
    return problems


def _command_reference_problems(name: str, text: str, commands: list[str]) -> list[str]:
    """文档里 `platoon <命令>` 的引用必须指向真实存在的子命令。"""
    known = set(commands)
    return [
        f"{name} 引用了不存在的子命令：platoon {reference}"
        for reference in sorted(set(COMMAND_REF.findall(text)) - known)
    ]


def _tutorial_index_problems(root: Path, text: str) -> list[str]:
    """docs/tutorial/ 下的编号教程都应能从索引页直接点开。"""
    tutorial = root / "docs" / "tutorial"
    if not tutorial.is_dir():
        return []
    return [
        f"教程索引缺少：docs/tutorial/{path.name}"
        for path in sorted(tutorial.glob("[0-9][0-9]-*.md"))
        if f"]({path.name})" not in text
    ]


def _count_problems(docs: dict[str, str]) -> list[str]:
    seen: dict[tuple[int, int], list[str]] = {}
    problems: list[str] = []
    for name, text in docs.items():
        pairs = [(int(passed), int(skipped)) for passed, skipped in COUNT.findall(text)]
        if not pairs:
            problems.append(f"{name} 未找到“N passed, M skipped”测试计数")
            continue
        for pair in pairs:
            seen.setdefault(pair, []).append(name)
    distinct = sorted(seen)
    if len(distinct) > 1:
        detail = "；".join(
            f"{passed} passed / {skipped} skipped（{', '.join(names)}）"
            for (passed, skipped), names in sorted(seen.items())
        )
        problems.append(f"测试计数不一致：{detail}")
    return problems


def _link_problems(root: Path, name: str, text: str) -> list[str]:
    problems: list[str] = []
    base = (root / name).parent
    for raw in LINK.findall(text):
        target = raw.split("#", 1)[0].strip()
        if not target or target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        if not (base / target).exists():
            problems.append(f"{name} 链接不存在：{target}")
    return problems


def _collected_tests(root: Path) -> tuple[int | None, str]:
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q"],
        cwd=root,
        text=True,
        capture_output=True,
        check=False,
    )
    match = re.search(r"(\d+) tests? collected", result.stdout)
    if result.returncode != 0 or match is None:
        tail = (result.stderr or result.stdout).strip().splitlines()[-5:]
        return None, "\n".join(tail)
    return int(match.group(1)), ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="检查用户文档与 CLI 实现是否一致")
    parser.add_argument("--root", type=Path, default=ROOT, help="仓库根目录")
    parser.add_argument(
        "--verify-count",
        action="store_true",
        help="运行 pytest --collect-only，校验文档计数等于实际收集的用例数",
    )
    args = parser.parse_args(argv)

    root: Path = args.root
    names = tuple(dict.fromkeys((*USER_DOCS, *CURRENT_COUNT_DOCS)))
    docs = {name: (root / name).read_text(encoding="utf-8") for name in names}
    readme = docs["README.md"]

    cli_parser, _ = _build_parser(root)
    commands = _commands(root)
    problems = [
        *_journey_problems(readme),
        *_command_table_problems(readme, commands),
        *_count_problems({"README.md": readme, "docs/USER-GUIDE.md": docs["docs/USER-GUIDE.md"]}),
        *_current_count_problems({name: docs[name] for name in CURRENT_COUNT_DOCS}),
        *_help_group_problems(cli_parser.epilog or "", commands),
        *_tutorial_index_problems(root, docs["docs/tutorial/README.md"]),
    ]
    for name in USER_DOCS:
        problems.extend(_link_problems(root, name, docs[name]))
        problems.extend(_command_reference_problems(name, docs[name], commands))

    pairs = [(int(passed), int(skipped)) for passed, skipped in COUNT.findall(readme)]
    if args.verify_count and pairs:
        passed, skipped = pairs[0]
        collected, detail = _collected_tests(root)
        if collected is None:
            problems.append(f"无法收集 pytest 用例：{detail}")
        elif collected != passed + skipped:
            problems.append(
                f"README 计数 {passed} passed / {skipped} skipped（合计 {passed + skipped}）"
                f"与实际收集的 {collected} 个用例不一致"
            )

    if problems:
        print("文档一致性检查失败：")
        for problem in problems:
            print(f"  - {problem}")
        return 1

    if pairs:
        passed, skipped = pairs[0]
        print(f"文档一致性通过：{len(commands)} 个子命令，测试计数 {passed} passed / {skipped} skipped")
    else:
        print(f"文档一致性通过：{len(commands)} 个子命令")
    return 0


if __name__ == "__main__":
    sys.exit(main())
