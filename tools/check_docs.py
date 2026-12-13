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


def _commands(root: Path) -> list[str]:
    """从 CLI 解析器读取全部子命令，避免文档清单与实现脱节。"""
    try:
        from platoon.cli import _build_parser
    except ImportError:
        sys.path.insert(0, str(root / "src"))
        from platoon.cli import _build_parser

    _, sub = _build_parser()
    return sorted(sub.choices)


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
    parser = argparse.ArgumentParser(description="检查 README / 用户指南与 CLI 实现是否一致")
    parser.add_argument("--root", type=Path, default=ROOT, help="仓库根目录")
    parser.add_argument(
        "--verify-count",
        action="store_true",
        help="运行 pytest --collect-only，校验文档计数等于实际收集的用例数",
    )
    args = parser.parse_args(argv)

    root: Path = args.root
    readme = (root / "README.md").read_text(encoding="utf-8")
    guide = (root / "docs/USER-GUIDE.md").read_text(encoding="utf-8")

    commands = _commands(root)
    problems = [
        *_journey_problems(readme),
        *_command_table_problems(readme, commands),
        *_count_problems({"README.md": readme, "docs/USER-GUIDE.md": guide}),
        *_link_problems(root, "README.md", readme),
        *_link_problems(root, "docs/USER-GUIDE.md", guide),
    ]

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
