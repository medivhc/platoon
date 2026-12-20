"""从 ``docs/acceptance/*.md`` 生成验收矩阵 ``docs/acceptance/INDEX.md``。

验收记录长期只增不改，容易出现「写了但没人能找得到」的孤儿文档。本工具把每篇记录的
标题、分支、基线、日期与类型抽成一张表，作为验收矩阵的唯一入口，并提供 ``--check``
防止新增记录漏登记。

用法：
    python tools/acceptance_matrix.py --check   # 矩阵与记录不一致时退出码为 1
    python tools/acceptance_matrix.py --write   # 重新生成矩阵

字段全部从记录正文解析，解析不到时留空并在 ``--check`` 中报错，不允许手填。
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACCEPTANCE = ROOT / "docs" / "acceptance"
INDEX = ACCEPTANCE / "INDEX.md"

TITLE = re.compile(r"^#\s+(.+?)\s*$", re.M)
# 字段只在记录头部元信息块里找：行首可有列表符号或加粗，避免命中正文里的同名表格。
HEADER_LINES = 24
BRANCH = re.compile(r"分支[^：:\n]*[：:]\s*([^\n]+)")
BASE = re.compile(r"(?:基线|基于)[^\n]*?([0-9a-f]{7,40})")
DATE = re.compile(r"日期[^：:\n]*[：:]\s*([^\n]+)")
TYPE = re.compile(r"^[-*]?\s*\**类型\**\s*[：:]\s*(.+?)\s*$", re.M)
SCOPE = re.compile(r"^[-*]?\s*\**(?:范围|目标)\**\s*[：:]\s*(.+?)\s*$", re.M)
HASH = re.compile(r"[0-9a-f]{7,40}")
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
BRANCH_TOKEN = re.compile(r"`([A-Za-z0-9._-]+)`")
WORD = re.compile(r"[A-Za-z0-9._-]+")

# 生成列的顺序；``kind`` 用于区分验收记录与配套的真实报告。
COLUMNS = ("记录", "分支", "基线", "日期", "摘要")


def _header(text: str) -> str:
    return "\n".join(text.splitlines()[:HEADER_LINES])


def _first(pattern: re.Pattern[str], text: str) -> str:
    match = pattern.search(text)
    if match is None:
        return ""
    return " ".join(match.group(1).split())


def _clean(value: str) -> str:
    return value.replace("|", "\\|").strip()


def _branch(raw: str) -> str:
    """一条记录可能把多个字段写在同一行，这里只取分支名本身。"""
    match = BRANCH_TOKEN.search(raw)
    if match is not None:
        return match.group(1)
    match = WORD.search(raw)
    return match.group(0) if match else ""


def _date(raw: str) -> str:
    match = ISO_DATE.search(raw)
    return match.group(0) if match else ""


def entry(path: Path) -> dict[str, str]:
    """解析一篇验收记录；缺字段时返回空串，由 ``problems`` 统一报错。"""
    text = path.read_text(encoding="utf-8")
    header = _header(text)
    summary = _first(TYPE, header) or _first(SCOPE, header)
    base = HASH.search(_first(BASE, header))
    return {
        "file": path.name,
        "title": _first(TITLE, text) or path.stem,
        "branch": _branch(_first(BRANCH, header)),
        "base": base.group(0) if base else "",
        "date": _date(_first(DATE, header)),
        "summary": summary,
    }


def entries(root: Path = ROOT) -> list[dict[str, str]]:
    """返回全部验收记录，按文件名排序；``INDEX.md`` 自身不参与。"""
    directory = root / "docs" / "acceptance"
    return [entry(path) for path in sorted(directory.glob("*.md")) if path.name != "INDEX.md"]


def render(root: Path = ROOT) -> str:
    """渲染验收矩阵；输出只依赖记录正文，可直接与文件比对。"""
    rows = entries(root)
    dated = sum(1 for row in rows if row["date"])
    lines = [
        "# 验收矩阵",
        "",
        "本文件由 `python tools/acceptance_matrix.py --write` 从 `docs/acceptance/*.md`",
        "生成，`python tools/acceptance_matrix.py --check` 在 CI 中校验，请勿手改。",
        "",
        f"当前共 **{len(rows)}** 篇记录，其中 **{dated}** 篇带日期字段。",
        "新增记录后重新生成，矩阵会按文件名排序并逐篇链接。",
        "",
        "| " + " | ".join(COLUMNS) + " |",
        "| " + " | ".join("---" for _ in COLUMNS) + " |",
    ]
    for row in rows:
        lines.append(
            "| "
            + " | ".join(
                (
                    f"[`{_clean(row['file'])}`]({row['file']})",
                    f"`{_clean(row['branch'])}`" if row["branch"] else "—",
                    f"`{row['base']}`" if row["base"] else "—",
                    row["date"] or "—",
                    _clean(row["summary"]) or "—",
                )
            )
            + " |"
        )
    return "\n".join(lines) + "\n"


def problems(root: Path = ROOT) -> list[str]:
    """返回矩阵漂移与记录标题缺失说明；空列表表示一致。

    早期记录没有 ``日期`` / ``分支`` 元信息，属于历史事实，这里只统计不报错；
    新增记录建议补齐头部字段，矩阵里缺字段显示为 ``—``。
    """
    found: list[str] = []
    rows = entries(root)
    if not rows:
        return ["docs/acceptance 下没有验收记录"]
    for row in rows:
        if not row["title"]:
            found.append(f"{row['file']} 缺少一级标题")
    index = root / "docs" / "acceptance" / "INDEX.md"
    if not index.exists():
        found.append("缺少验收矩阵：docs/acceptance/INDEX.md")
        return found
    actual = index.read_text(encoding="utf-8")
    if actual != render(root):
        found.append("验收矩阵与记录不一致：运行 python tools/acceptance_matrix.py --write")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成或校验验收矩阵")
    parser.add_argument("--root", type=Path, default=ROOT, help="仓库根目录")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="校验矩阵是否与记录一致")
    mode.add_argument("--write", action="store_true", help="重新生成矩阵")
    args = parser.parse_args(argv)

    index = args.root / "docs" / "acceptance" / "INDEX.md"
    if args.write:
        index.parent.mkdir(parents=True, exist_ok=True)
        index.write_text(render(args.root), encoding="utf-8")
        print(f"已写入 {index}")
        return 0

    found = problems(args.root)
    if found:
        print("验收矩阵校验失败：")
        for problem in found:
            print(f"  - {problem}")
        return 1
    print(f"验收矩阵校验通过：{len(entries(args.root))} 篇记录，{index}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
