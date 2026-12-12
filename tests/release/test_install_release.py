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
        "--reuse",
        "--wheel",
        "trap _on_error ERR",
    ):
        assert fragment in text, f"install.sh 缺少关键步骤：{fragment}"

    syntax = _run(["bash", "-n", str(INSTALL)])
    assert syntax.returncode == 0, syntax.stderr


def _last_json(text: str) -> dict[str, object]:
    lines = [line for line in text.splitlines() if line.strip()]
    assert lines, "安装脚本没有输出 JSON"
    return json.loads(lines[-1])


@pytest.mark.skipif(
    os.name == "nt",
    reason="复用 POSIX install.sh 创建的 venv；Windows 使用 install.ps1",
)
def test_install_script_reuses_an_existing_venv_without_reinstalling(tmp_path: Path) -> None:
    """首次安装后，``--reuse`` 跳过 pip、不再要求系统 Python，入口仍可直接使用。"""
    venv = tmp_path / "venv"
    first = _run(
        [str(INSTALL), "--venv", str(venv), "--python", sys.executable, "--no-smoke", "--json"],
        timeout=300,
    )
    assert first.returncode == 0, _last_json(first.stdout) if first.stdout else first.stderr
    assert _last_json(first.stdout)["reuse"] is False

    second = _run(
        [str(INSTALL), "--venv", str(venv), "--reuse", "--no-smoke", "--json"],
        timeout=120,
    )
    assert second.returncode == 0, second.stderr
    summary = _last_json(second.stdout)
    assert summary["ok"] is True
    assert summary["reuse"] is True
    assert "跳过 pip 安装" in second.stderr

    version = _run([str(venv / "bin" / "platoon"), "--version"])
    assert version.returncode == 0, version.stderr
    assert version.stdout.strip() == "platoon 1.0.0"


@pytest.mark.skipif(
    os.name == "nt",
    reason="检查 POSIX install.sh 的错误提示；Windows 使用 install.ps1",
)
def test_install_script_reuse_without_a_venv_fails_with_an_actionable_message(tmp_path: Path) -> None:
    """``--reuse`` 找不到已安装 venv 时退出码非 0，并提示先安装或去掉参数。"""
    missing = tmp_path / "missing"
    result = _run(
        [str(INSTALL), "--venv", str(missing), "--reuse", "--no-smoke", "--json"],
        timeout=120,
    )
    assert result.returncode != 0
    assert "无法复用 venv" in result.stderr
    assert "--reuse" in result.stderr
    assert "Traceback" not in result.stderr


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
