"""p31 发布演练 shell 入口守护：帮助、计划、检查单与错误退出。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "release-drill.sh"


def _run(*args: str, timeout: float = 120) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PLATOON_PYTHON"] = sys.executable
    env["PLATOON_ROOT"] = str(REPO)
    return subprocess.run(
        ["bash", str(SCRIPT), *args],
        cwd=REPO,
        env=env,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def test_script_is_executable_and_help_lists_release_phases() -> None:
    assert SCRIPT.is_file()
    assert os.access(SCRIPT, os.X_OK)

    syntax = subprocess.run(
        ["bash", "-n", str(SCRIPT)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert syntax.returncode == 0, syntax.stderr

    result = _run("--help")
    assert result.returncode == 0, result.stderr
    assert "build" in result.stdout
    assert "test" in result.stdout
    assert "--report" in result.stdout
    assert "--profile" in result.stdout


def test_dry_run_prints_the_plan_without_writing_a_default_report() -> None:
    result = _run("--dry-run", "--only", "version,trace", "--python", sys.executable)

    assert result.returncode == 0, result.stderr
    assert "version" in result.stdout
    assert "trace" in result.stdout
    assert "计划" in result.stdout
    assert not (REPO / "release-drill.md").exists()


def test_version_run_writes_a_release_checklist(tmp_path: Path) -> None:
    report = tmp_path / "drill.md"
    result = _run("--only", "version", "--report", str(report))

    assert result.returncode == 0, result.stderr
    text = report.read_text(encoding="utf-8")
    assert "## 步骤" in text
    assert "version" in text
    assert "## 发布检查单" in text
    assert "仍需人工执行的外部动作" in text
    assert "检查单已写入" in result.stderr


def test_json_mode_keeps_stdout_machine_readable(tmp_path: Path) -> None:
    report = tmp_path / "drill.json.md"
    result = _run("--only", "version", "--json", "--report", str(report))

    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary["ok"] is True
    assert summary["profile"] == "full"
    assert [step["id"] for step in summary["steps"]] == ["version"]
    assert report.is_file()


def test_unknown_step_returns_usage_error(tmp_path: Path) -> None:
    report = tmp_path / "drill.md"
    result = _run("--only", "does-not-exist", "--report", str(report))

    assert result.returncode == 2
    assert "未知步骤" in result.stderr
    assert not report.exists()
