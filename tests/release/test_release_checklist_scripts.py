"""P63 发布清单与安装/升级/回滚脚本的一致性守护。

这些用例只读取文档、脚本帮助和仓库路径，不执行真实安装或升级；
真实行为仍由 tests/release 下的安装、演练与滚动升级用例覆盖。
"""

from __future__ import annotations

import re
import subprocess
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RELEASE_DOC = REPO / "docs" / "RELEASE.md"
ROLLING_DOC = REPO / "docs" / "ROLLING-UPGRADE.md"
CHECKLIST = REPO / "docs" / "release-checklist.md"
TUTORIAL = REPO / "docs" / "tutorial" / "01-install.md"
RELEASE_DOCS = (RELEASE_DOC, ROLLING_DOC, CHECKLIST, TUTORIAL)
INSTALL_DOCS = (REPO / "install.sh", REPO / "install.ps1", RELEASE_DOC, TUTORIAL)

WHEEL = re.compile(r"platoon-(\d+\.\d+\.\d+)-py3-none-any\.whl")
LONG_FLAG = re.compile(r"(?<![\w-])(--[a-z][a-z0-9-]*)")
PS_SWITCH = re.compile(r"(?<![\w-])(-[A-Z][A-Za-z]*)")
SCRIPT_PATH = re.compile(r"(?<![\w./-])((?:scripts|tools)/[\w./-]+\.(?:py|sh|ps1))")


def _version() -> str:
    data = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    return str(data["project"]["version"])


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _help_output(args: list[str]) -> str:
    result = subprocess.run(
        args,
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def _command_blocks(text: str, script: str) -> list[str]:
    """把文档里以 ``script`` 开头、用反斜杠续行的命令合成单行。"""
    blocks: list[str] = []
    current: list[str] = []
    command = re.compile(rf"(?:^|\s)(?:python3?\s+)?(?:[\w./-]*/)?{re.escape(script)}\b")
    for raw in text.splitlines():
        line = raw.strip()
        if command.search(line):
            if current:
                blocks.append(" ".join(current))
            current = [line.rstrip("\\").strip()]
        elif current:
            if line.startswith("--"):
                current.append(line.rstrip("\\").strip())
            else:
                blocks.append(" ".join(current))
                current = []
    if current:
        blocks.append(" ".join(current))
    return blocks


def test_install_examples_reference_the_current_version() -> None:
    version = _version()
    for path in INSTALL_DOCS:
        versions = WHEEL.findall(_text(path))
        assert versions, f"{path.relative_to(REPO)} 缺少 platoon wheel 示例"
        stale = sorted({found for found in versions if found != version})
        assert not stale, (
            f"{path.relative_to(REPO)} 的 wheel 示例版本 {', '.join(stale)} 与当前版本 {version} 不一致"
        )


def test_install_docs_only_use_supported_shell_flags() -> None:
    supported = set(LONG_FLAG.findall(_help_output(["bash", "install.sh", "--help"])))
    documented: set[str] = set()
    for path in (RELEASE_DOC, TUTORIAL):
        for line in _text(path).splitlines():
            if "./install.sh" in line:
                documented.update(LONG_FLAG.findall(line))

    assert documented, "RELEASE.md / 安装教程没有记录任何 install.sh 选项"
    assert documented <= supported, (
        f"文档使用了 install.sh 未实现的选项：{', '.join(sorted(documented - supported))}"
    )


def test_powershell_examples_only_use_defined_switches() -> None:
    script = _text(REPO / "install.ps1")
    param_block = script.split("param(", 1)[1].split(")", 1)[0]
    defined = {name.lower() for name in re.findall(r"\[(?:string|switch)\]\$(\w+)", param_block)}
    documented: set[str] = set()
    for text in (script, _text(TUTORIAL)):
        for line in text.splitlines():
            if ".\\install.ps1" in line:
                documented.update(name.lstrip("-").lower() for name in PS_SWITCH.findall(line))

    assert documented, "install.ps1 头注释或安装教程没有记录任何 PowerShell 开关"
    assert documented <= defined, (
        f"文档使用了 install.ps1 未定义的开关：{', '.join(sorted(documented - defined))}"
    )


def test_rolling_upgrade_docs_match_the_script_contract() -> None:
    help_text = _help_output([sys.executable, "scripts/rolling_upgrade.py", "--help"])
    command_match = re.search(r"\{([a-z,]+)\}", help_text)
    assert command_match, f"rolling_upgrade.py --help 缺少子命令列表：{help_text}"
    supported_commands = set(command_match.group(1).split(","))
    supported_flags = set(LONG_FLAG.findall(help_text))
    assert supported_commands == {"upgrade", "rollback", "status"}

    documented_commands: set[str] = set()
    documented_flags: set[str] = set()
    for path in (ROLLING_DOC, CHECKLIST):
        for block in _command_blocks(_text(path), "rolling_upgrade.py"):
            if "--help" in block:
                continue
            match = re.search(r"rolling_upgrade\.py\s+([a-z]+)", block)
            assert match, f"{path.relative_to(REPO)} 中的滚动升级命令缺少子命令：{block}"
            documented_commands.add(match.group(1))
            documented_flags.update(LONG_FLAG.findall(block))

    assert documented_commands == supported_commands, (
        f"发布文档没有覆盖滚动升级的全部子命令：缺少 {sorted(supported_commands - documented_commands)}"
    )
    assert documented_flags <= supported_flags, (
        f"发布文档使用了 rolling_upgrade.py 未实现的选项："
        f"{', '.join(sorted(documented_flags - supported_flags))}"
    )


def test_release_docs_reference_existing_scripts() -> None:
    missing: list[str] = []
    for path in RELEASE_DOCS:
        for reference in SCRIPT_PATH.findall(_text(path)):
            if not (REPO / reference).exists():
                missing.append(f"{path.relative_to(REPO)} -> {reference}")
    assert not missing, "发布文档引用了不存在的脚本：\n" + "\n".join(missing)


def test_release_checklist_covers_install_upgrade_and_rollback() -> None:
    text = _text(CHECKLIST)

    assert "install.sh" in text, "发布清单缺少 POSIX 安装入口"
    assert "install.ps1" in text, "发布清单缺少 Windows 安装入口"
    assert "rolling_upgrade.py upgrade" in text, "发布清单缺少升级命令"
    assert "rolling_upgrade.py rollback" in text, "发布清单缺少回滚命令"
    assert "test_rolling_upgrade.py" in text, "发布清单缺少升级/回滚回归入口"
