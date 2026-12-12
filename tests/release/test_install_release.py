"""W17 一键安装、安装后 smoke 与 1.0 release notes 守护。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SMOKE = REPO / "scripts" / "smoke_e2e.py"
INSTALL = REPO / "install.sh"
RELEASE_NOTES = REPO / "docs" / "release-notes" / "v1.0.0.md"
EXPECTED_PHASES = ["init", "turn", "task", "replay"]


def _run(args: list[str], *, timeout: int = 180) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


@pytest.mark.skipif(
    os.name == "nt",
    reason="检查 POSIX install.sh 的 bash 语法与可执行位；Windows 使用 install.ps1",
)
def test_install_script_is_executable_and_wires_venv_pip_entry_and_smoke() -> None:
    assert INSTALL.is_file(), "缺少仓库根目录的一键安装脚本 install.sh"
    assert os.access(INSTALL, os.X_OK), "install.sh 必须可执行"
    text = INSTALL.read_text(encoding="utf-8")

    for fragment in (
        "-m venv",
        "pip install",
        "platoon --version",
        "scripts/smoke_e2e.py",
        "--no-smoke",
        "--wheel",
    ):
        assert fragment in text, f"install.sh 缺少关键步骤：{fragment}"

    syntax = _run(["bash", "-n", str(INSTALL)])
    assert syntax.returncode == 0, syntax.stderr


def test_release_notes_cover_install_highlights_and_boundaries() -> None:
    assert RELEASE_NOTES.is_file(), "缺少 v1.0.0 release notes"
    text = RELEASE_NOTES.read_text(encoding="utf-8")

    for fragment in (
        "Platoon v1.0.0",
        "v1.0.0",
        "./install.sh",
        "smoke",
        "Python 3.11",
        "已知边界",
        "release-checklist.md",
    ):
        assert fragment in text, f"release notes 缺少：{fragment}"


def test_smoke_e2e_runs_init_turn_task_replay_and_emits_json() -> None:
    result = _run([sys.executable, str(SMOKE), "--source", "--json"])

    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is True
    assert [phase["name"] for phase in summary["phases"]] == EXPECTED_PHASES
    assert all(phase["ok"] for phase in summary["phases"])
    assert summary["task"]["id"] == "t1"
    assert summary["task"]["state"] == "succeeded"
    assert summary["task"]["result"] == {"artifact": "release-1"}
    assert summary["replay"]["verified"] is True


def test_smoke_e2e_writes_a_markdown_report(tmp_path: Path) -> None:
    report = tmp_path / "w17-install-smoke.md"
    result = _run([sys.executable, str(SMOKE), "--source", "--report", str(report), "--json"])

    assert result.returncode == 0, result.stdout + result.stderr
    text = report.read_text(encoding="utf-8")
    assert "# W17 安装后 smoke e2e" in text
    assert "| init |" in text
    assert "| turn |" in text
    assert "| task |" in text
    assert "| replay |" in text
    assert "通过" in text


def test_release_docs_link_the_one_command_install_and_notes() -> None:
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    release = (REPO / "docs" / "RELEASE.md").read_text(encoding="utf-8")
    changelog = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")

    assert "./install.sh" in readme
    assert "release-notes/v1.0.0.md" in readme
    assert "./install.sh" in release
    assert "smoke_e2e.py" in release
    assert "release-notes/v1.0.0.md" in changelog
