"""平台 smoke 清单与验收看板的契约边界。

P65 并行线把 Windows / Android 的平台验收从散落的运行记录收敛成一张看板。
本契约固定四类边界：

- 清单必须包含 PS-01 ～ PS-11 的稳定 ID，且每行都有平台、检查与通过条件；
- 状态词只能是 ``PASS`` / ``PARTIAL`` / ``BLOCKED`` / ``NOT RUN``；
- 没有 Windows 整机 runner 时，Windows 不能标 ``PASS``；Android 标 ``PASS``
  必须同时有 Termux、``22 passed`` 与 ``verified: true`` 证据；
- 看板必须引用 ``origin/main@<sha>`` 复跑基线，Linux 计数不能高于 README 的当前计数。
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BOARD = REPO / "docs" / "cross-platform.md"
PLATFORMS = REPO / "docs" / "PLATFORMS.md"
README = REPO / "README.md"

CHECKLIST_HEADER = "| ID | 平台 | 检查 | 通过条件 |"
STATUS_HEADER = "| 平台 / 架构 | 运行时 | 本次验证 | 结果 | 说明 |"
REQUIRED_CHECKS = {
    "PS-01": ("Linux", "pytest"),
    "PS-02": ("Linux", "tests/platform"),
    "PS-03": ("Linux", "compileall"),
    "PS-04": ("Android", "tests/platform"),
    "PS-05": ("Android", "replay"),
    "PS-06": ("Windows", "PowerShell"),
    "PS-07": ("Windows", "tests/platform"),
    "PS-08": ("Windows", "windows-latest"),
    "PS-09": ("通用", "wheel"),
    "PS-10": ("CI", "windows-latest"),
    "PS-11": ("macOS", "macos-latest"),
}
STATUSES = {"PASS", "PARTIAL", "BLOCKED", "NOT RUN"}
SEPARATOR = re.compile(r":?-{3,}:?")


def _table(text: str, header: str) -> list[list[str]]:
    """读取指定表头后的 Markdown 表格行；表头或表格不存在时返回空列表。"""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.strip() != header:
            continue
        rows: list[list[str]] = []
        for raw in lines[index + 1 :]:
            stripped = raw.strip()
            if not stripped.startswith("|"):
                if rows:
                    break
                continue
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            if cells and all(SEPARATOR.fullmatch(cell) for cell in cells):
                continue
            rows.append(cells)
        return rows
    return []


def validate_board(text: str, *, readme_passed: int | None = None) -> list[str]:
    """返回看板违反契约的问题列表；空列表表示通过。"""
    problems: list[str] = []

    if re.search(r"origin/main@[0-9a-f]{7,40}", text) is None:
        problems.append("看板缺少 origin/main@<sha> 复跑基线")

    checklist = _table(text, CHECKLIST_HEADER)
    if not checklist:
        problems.append("缺少平台 smoke 清单表")
    checks: dict[str, tuple[str, str, str]] = {}
    for cells in checklist:
        if len(cells) != 4:
            problems.append(f"smoke 清单行列数不是 4：{cells}")
            continue
        check_id, platform, check, condition = cells
        if re.fullmatch(r"PS-\d{2}", check_id) is None:
            problems.append(f"非法 smoke ID：{check_id!r}")
        if check_id in checks:
            problems.append(f"重复 smoke ID：{check_id}")
        if not platform or not check or not condition:
            problems.append(f"{check_id} 缺少平台、检查或通过条件")
        checks[check_id] = (platform, check, condition)

    missing = sorted(set(REQUIRED_CHECKS) - set(checks))
    if missing:
        problems.append(f"smoke 清单缺少：{', '.join(missing)}")

    for check_id, (platform, keyword) in REQUIRED_CHECKS.items():
        if check_id not in checks:
            continue
        row = " ".join(checks[check_id])
        if platform not in row:
            problems.append(f"{check_id} 未标明平台 {platform}")
        if keyword.lower() not in row.lower():
            problems.append(f"{check_id} 未包含检查关键词 {keyword}")

    ps08 = checks.get("PS-08")
    if ps08 is not None:
        row = " ".join(ps08)
        if "windows-latest" not in row:
            problems.append("PS-08 必须注明 windows-latest")
        if "BLOCKED" not in row:
            problems.append("PS-08 本地无 runner 时必须注明 BLOCKED")

    ps05 = checks.get("PS-05")
    if ps05 is not None and "verified: true" not in ps05[2]:
        problems.append("PS-05 必须以 verified: true 作为通过条件")

    ps09 = checks.get("PS-09")
    if ps09 is not None and "py3-none-any" not in ps09[2]:
        problems.append("PS-09 必须固定通用 wheel 名称")

    ps11 = checks.get("PS-11")
    if ps11 is not None and "macos-latest" not in ps11[2]:
        problems.append("PS-11 必须注明 macos-latest")

    status_rows = _table(text, STATUS_HEADER)
    if not status_rows:
        problems.append("缺少平台状态看板表")
    status: dict[str, tuple[str, str, str]] = {}
    for cells in status_rows:
        if len(cells) != 5:
            problems.append(f"状态看板行列数不是 5：{cells}")
            continue
        platform, runtime, evidence, result, note = cells
        key = platform.split()[0] if platform else ""
        if result not in STATUSES:
            problems.append(f"{key or '未知平台'} 使用非法状态词：{result!r}")
        status[key] = (result, f"{runtime} {evidence}", note)

    for platform in ("Linux", "Android", "Windows", "macOS", "CI"):
        if platform not in status:
            problems.append(f"状态看板缺少 {platform}")

    windows = status.get("Windows")
    if windows is not None:
        if windows[0] == "PASS":
            problems.append("Windows 本地无整机 runner，不得标 PASS")
        if windows[0] == "PARTIAL" and "PS-08" not in windows[2] and "BLOCKED" not in windows[2]:
            problems.append("Windows PARTIAL 必须指向 PS-08 / BLOCKED 边界")

    android = status.get("Android")
    if android is not None and android[0] == "PASS":
        evidence = " ".join(android)
        for needle in ("Termux", "22 passed", "verified: true"):
            if needle not in evidence:
                problems.append(f"Android PASS 缺少证据：{needle}")

    macos = status.get("macOS")
    if macos is not None and macos[0] == "PASS":
        problems.append("macOS 未单独执行时不得标 PASS")

    linux = status.get("Linux")
    if linux is not None:
        match = re.search(r"(\d+) passed, (\d+) skipped", " ".join(linux[1:]))
        if match is None:
            problems.append("Linux 状态行缺少 N passed, M skipped 计数")
        elif readme_passed is not None and int(match.group(1)) > readme_passed:
            problems.append("看板 Linux 计数高于 README 当前计数")

    return problems


def _readme_passed() -> int:
    match = re.search(r"(\d+) passed, \d+ skipped", README.read_text(encoding="utf-8"))
    assert match is not None, "README 缺少测试计数"
    return int(match.group(1))


def test_platform_smoke_board_satisfies_contract() -> None:
    text = BOARD.read_text(encoding="utf-8")

    assert validate_board(text, readme_passed=_readme_passed()) == []


def test_platforms_guide_links_the_board_and_keeps_boundaries() -> None:
    guide = PLATFORMS.read_text(encoding="utf-8")

    assert "cross-platform.md" in guide
    assert "tests/contract/test_platform_smoke_contract.py" in guide
    assert "windows-latest" in guide
    assert "Termux aarch64" in guide
    assert "macos-latest" in guide
    assert "本地无 macOS runner" in guide
    assert "本地仅脚本解析与分支单测" in guide


def test_missing_smoke_item_is_rejected() -> None:
    text = re.sub(r"^\| PS-08 \|.*\n", "", BOARD.read_text(encoding="utf-8"), flags=re.MULTILINE)

    problems = validate_board(text)

    assert any("PS-08" in problem for problem in problems)


def test_duplicate_smoke_item_is_rejected() -> None:
    text = re.sub(r"^\| PS-08 \|", "| PS-07 |", BOARD.read_text(encoding="utf-8"), flags=re.MULTILINE)

    problems = validate_board(text)

    assert any("重复 smoke ID" in problem for problem in problems)


def test_windows_cannot_be_marked_pass_without_a_windows_runner() -> None:
    text = BOARD.read_text(encoding="utf-8").replace("| PARTIAL |", "| PASS |", 1)

    problems = validate_board(text)

    assert any("Windows" in problem and "PASS" in problem for problem in problems)


def test_android_pass_requires_termux_and_replay_evidence() -> None:
    text = BOARD.read_text(encoding="utf-8").replace(
        "| PASS | QEMU aarch64；22 passed, 1 skipped；`t1=succeeded`，`verified: true` |",
        "| PASS | QEMU aarch64 |",
        1,
    )

    problems = validate_board(text)

    assert any("Android PASS" in problem for problem in problems)


def test_missing_main_baseline_is_rejected() -> None:
    text = re.sub(r"origin/main@[0-9a-f]{7,40}", "main", BOARD.read_text(encoding="utf-8"))

    problems = validate_board(text)

    assert any("origin/main@" in problem for problem in problems)


def test_macos_cannot_be_marked_pass_without_a_macos_runner() -> None:
    text = BOARD.read_text(encoding="utf-8").replace(
        "| macOS x86_64 / arm64 | 无本地 runner；CI `macos-latest` | PS-11 | NOT RUN |",
        "| macOS x86_64 / arm64 | 无本地 runner；CI `macos-latest` | PS-11 | PASS |",
        1,
    )

    problems = validate_board(text)

    assert any("macOS" in problem and "PASS" in problem for problem in problems)


def test_unknown_status_word_is_rejected() -> None:
    text = BOARD.read_text(encoding="utf-8").replace("| PARTIAL |", "| PASSED |", 1)

    problems = validate_board(text)

    assert any("非法状态词" in problem for problem in problems)
