"""P48 验收脚本边界：入口缺失或安装失败时仍要产出可读报告，而不是 traceback。

这些用例只执行 ``scripts/`` 下的验收脚本，不 import ``platoon`` 内部模块；它们守住的是
“验收工具自身也要失败得可读”这一产品验收契约。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
JOURNEY = REPO / "scripts" / "journey_e2e.py"
MEMBERS = REPO / "scripts" / "members_e2e.py"
SMOKE = REPO / "scripts" / "smoke_e2e.py"


@pytest.mark.skipif(
    os.name == "nt",
    reason="旅程脚本通过 POSIX install.sh 安装；Windows 由 test_windows_scripts.py 覆盖",
)
def test_journey_e2e_writes_report_when_install_fails(tmp_path: Path) -> None:
    report = tmp_path / "journey-failed.md"
    result = subprocess.run(
        [
            sys.executable,
            str(JOURNEY),
            "--python",
            str(tmp_path / "missing-python"),
            "--venv",
            str(tmp_path / "venv"),
            "--report",
            str(report),
            "--json",
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is False
    phases = {phase["name"]: phase for phase in summary["phases"]}
    assert phases["install"]["ok"] is False
    assert "找不到 Python" in phases["install"]["detail"]
    assert phases["org"]["ok"] is False
    assert phases["submit"]["ok"] is False
    assert phases["approval"]["ok"] is False
    assert phases["replay"]["ok"] is False

    text = report.read_text(encoding="utf-8")
    assert "结论：**失败**（0/5）" in text
    assert "找不到 Python" in text


def test_members_e2e_writes_failure_report_when_cli_missing(tmp_path: Path) -> None:
    report = tmp_path / "members-failed.md"
    missing = tmp_path / "missing-platoon"
    result = subprocess.run(
        [
            sys.executable,
            str(MEMBERS),
            "--platoon",
            str(missing),
            "--report",
            str(report),
            "--json",
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is False
    phases = {phase["name"]: phase for phase in summary["phases"]}
    assert phases["prepare"]["ok"] is False
    assert str(missing) in phases["prepare"]["detail"]
    assert phases["serve"]["ok"] is False
    assert phases["invite"]["ok"] is False
    assert phases["accept"]["ok"] is False
    assert phases["role"]["ok"] is False
    assert phases["paging"]["ok"] is False
    assert phases["states"]["ok"] is False
    assert phases["stop"]["ok"] is True

    text = report.read_text(encoding="utf-8")
    assert "结论：**失败**（1/8）" in text
    assert str(missing) in text


def test_smoke_e2e_reports_missing_platoon_without_traceback(tmp_path: Path) -> None:
    report = tmp_path / "smoke-failed.md"
    missing = tmp_path / "missing-platoon"
    result = subprocess.run(
        [
            sys.executable,
            str(SMOKE),
            "--platoon",
            str(missing),
            "--report",
            str(report),
            "--json",
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is False
    phases = {phase["name"]: phase for phase in summary["phases"]}
    assert phases["init"]["ok"] is False
    assert "FileNotFoundError" in phases["init"]["detail"]
    assert phases["turn"]["ok"] is False
    assert phases["task"]["ok"] is False
    assert phases["replay"]["ok"] is False

    text = report.read_text(encoding="utf-8")
    assert "结论：**失败**（0/4）" in text
    assert str(missing) in text
