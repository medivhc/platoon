"""从 CLI 解析器生成并校验 ``docs/CLI-REFERENCE.md``。

参考文档不允许手写：子命令、位置参数、选项、可选值、默认值与退出码全部从
``platoon.cli._build_parser()`` 与 ``platoon.errors`` 实时读取，避免帮助文本、
默认值和文档三处漂移。

用法：
    python tools/cli_reference.py --check    # 文档与解析器不一致时退出码为 1
    python tools/cli_reference.py --write    # 重新生成文档

CI 与 ``scripts/check.sh`` 执行 ``--check``，测试套件里也有同样的护栏。
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / "docs" / "CLI-REFERENCE.md"

# 各退出码的对外含义；数字来自 ``platoon.errors``，这里只补一句人话。
EXIT_MEANING = {
    0: "成功",
    1: "本地 / IO 错误（`cli_error`、`file_not_found`）",
    2: "契约错误或参数错误（`invalid_*`、`permission_denied` 等）",
    3: "`--wait` 等待超时（`timeout`）",
    130: "人工中断（`interrupted`）",
}

ENV_VARS = (
    ("`PLATOON_API_URL`", "`platoon approvals` / `platoon takeover` 的默认服务地址"),
    ("`PLATOON_API_TOKEN`", "`serve` 与远程命令的共享访问令牌；未设置则不鉴权"),
    ("`PLATOON_PENDING`", "设为 `xfail` 时把未实现用例记为 xfail（CI 使用）"),
)


def _load(root: Path) -> tuple[Any, Any, Any]:
    try:
        from platoon import errors
        from platoon.cli import _build_parser
    except ImportError:
        sys.path.insert(0, str(root / "src"))
        from platoon import errors
        from platoon.cli import _build_parser

    return (*_build_parser(), errors)


def _cell(value: str) -> str:
    """把任意文本压成单行表格单元格，避免管道符破坏 Markdown 表格。"""
    text = " ".join(value.split())
    return text.replace("|", "\\|")


def _value_spec(action: Any) -> str:
    if action.nargs == 0:
        return "—"
    if action.choices:
        return " / ".join(f"`{choice}`" for choice in action.choices)
    return f"`{action.metavar or action.dest.upper()}`"


def _default_spec(action: Any) -> str:
    if action.nargs == 0:
        return "关闭" if action.default is False else "—"
    default = action.default
    if default is None:
        return "—"
    if isinstance(default, Path):
        return f"`{default.as_posix()}`"
    return f"`{default}`"


def _positionals(parser: Any) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    for action in parser._actions:
        if action.option_strings or action.dest == "help":
            continue
        name = action.metavar or action.dest.upper()
        if action.nargs == "*":
            name = f"{name}..."
            suffix = "可重复（0 个或多个）"
        elif action.nargs == "?":
            name = f"[{name}]"
            suffix = "可选"
        else:
            suffix = "必填"
        rows.append((f"`{name}`", f"{suffix}；{_cell(action.help or '—')}"))
    return rows


def _options(parser: Any) -> list[tuple[str, str, str, str]]:
    rows: list[tuple[str, str, str, str]] = []
    for action in parser._actions:
        if not action.option_strings or action.dest == "help":
            continue
        flags = " ".join(f"`{flag}`" for flag in action.option_strings)
        rows.append((flags, _value_spec(action), _default_spec(action), _cell(action.help or "—")))
    return rows


def _summaries(sub: Any) -> dict[str, str]:
    """子命令的一行用途来自父级 subparsers 的 ``_choices_actions``。"""
    return {action.dest: _cell(action.help or "—") for action in sub._choices_actions}


def _usage(name: str, parser: Any) -> str:
    parts = [f"platoon {name}"]
    for action in parser._actions:
        if action.option_strings or action.dest == "help":
            continue
        metavar = action.metavar or action.dest.upper()
        if action.nargs == "*":
            parts.append(f"[{metavar}...]")
        elif action.nargs == "?":
            parts.append(f"[{metavar}]")
        else:
            parts.append(metavar)
    parts.append("[选项]")
    return " ".join(parts)


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return lines


def render(root: Path = ROOT) -> str:
    """渲染整篇 CLI 参考；输出只依赖解析器与错误码目录，可直接比对。"""
    _top, sub, errors = _load(root)
    commands = sorted(sub.choices)
    summaries = _summaries(sub)
    option_count = sum(len(_options(sub.choices[name])) for name in commands)
    lines = [
        "# CLI 参考（自动生成）",
        "",
        "本文件由 `python tools/cli_reference.py --write` 从 CLI 解析器生成，",
        "`python tools/cli_reference.py --check` 在 CI 与 `scripts/check.sh` 中校验；",
        "请勿手改，改动请落在 `src/platoon/cli_parser.py` 后重新生成。",
        "",
        f"当前共 **{len(commands)}** 个子命令、**{option_count}** 个子命令级选项。",
        "每个子命令的 `--help` 输出与本页一致；错误码目录见 `platoon errors --json`。",
        "",
        "## 全局选项",
        "",
    ]
    global_rows = [
        ("`--version`", "—", "—", "打印版本号并退出"),
        ("`-h`, `--help`", "—", "—", "打印帮助；`platoon <命令> --help` 打印子命令帮助"),
    ]
    lines.extend(_table(("选项", "取值", "默认", "说明"), global_rows))
    lines.extend(["", "## 子命令总览", ""])
    overview = [(f"`{name}`", summaries[name]) for name in commands]
    lines.extend(_table(("子命令", "用途"), overview))
    for name in commands:
        parser = sub.choices[name]
        lines.extend(["", f"## `{name}`", "", f"- 用途：{summaries[name]}", "", "```text"])
        lines.append(_usage(name, parser))
        lines.extend(["```", ""])
        positionals = _positionals(parser)
        if positionals:
            lines.extend(_table(("位置参数", "说明"), positionals))
        else:
            lines.append("无位置参数。")
        lines.append("")
        options = _options(parser)
        if options:
            lines.extend(_table(("选项", "取值", "默认", "说明"), options))
        else:
            lines.append("无子命令级选项。")
    lines.extend(["", "## 退出码", ""])
    exit_rows = [("`0`", EXIT_MEANING[0], "—")]
    for code in sorted({spec.exit_code for spec in errors.ERROR_CATALOG}):
        count = sum(1 for spec in errors.ERROR_CATALOG if spec.exit_code == code)
        exit_rows.append((f"`{code}`", EXIT_MEANING.get(code, "—"), str(count)))
    lines.extend(_table(("退出码", "含义", "登记错误码数"), exit_rows))
    lines.extend(
        [
            "",
            "`platoon errors --json` 的每条记录都带 `code` / `category` / `exit_code` / "
            "`http_status` / `scope` / `summary`，脚本应按 `code` 而不是提示文案分支。",
            "",
            "## 环境变量",
            "",
        ]
    )
    lines.extend(_table(("变量", "作用"), [(name, text) for name, text in ENV_VARS]))
    return "\n".join(lines) + "\n"


def check(root: Path = ROOT, doc: Path = DOC) -> list[str]:
    """返回文档漂移说明；空列表表示文档与解析器一致。"""
    if not doc.exists():
        return [f"缺少 CLI 参考：{doc}"]
    actual = doc.read_text(encoding="utf-8")
    expected = render(root)
    if actual == expected:
        return []
    actual_lines = actual.splitlines()
    expected_lines = expected.splitlines()
    for index, (left, right) in enumerate(zip(actual_lines, expected_lines, strict=False), start=1):
        if left != right:
            return [
                f"CLI 参考与解析器不一致（第 {index} 行）：文档为 {left!r}，解析器为 {right!r}",
                "运行 python tools/cli_reference.py --write 重新生成",
            ]
    return [
        f"CLI 参考与解析器不一致：文档 {len(actual_lines)} 行，解析器 {len(expected_lines)} 行",
        "运行 python tools/cli_reference.py --write 重新生成",
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成或校验 CLI 参考文档")
    parser.add_argument("--root", type=Path, default=ROOT, help="仓库根目录")
    parser.add_argument("--doc", type=Path, default=None, help="参考文档路径，默认 docs/CLI-REFERENCE.md")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="校验文档是否与解析器一致")
    mode.add_argument("--write", action="store_true", help="重新生成文档")
    args = parser.parse_args(argv)

    doc: Path = args.doc or (args.root / "docs" / "CLI-REFERENCE.md")
    if args.write:
        doc.parent.mkdir(parents=True, exist_ok=True)
        doc.write_text(render(args.root), encoding="utf-8")
        print(f"已写入 {doc}")
        return 0

    problems = check(args.root, doc)
    if problems:
        print("CLI 参考校验失败：")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    _, sub, _ = _load(args.root)
    print(f"CLI 参考校验通过：{len(sub.choices)} 个子命令，{doc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
