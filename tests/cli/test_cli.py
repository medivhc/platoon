"""CLI 集成测试：通过真实子进程启动组织、下发任务、查询状态。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src"

SPEC = """\
org: cli-demo
roles:
  pm:
    reports_to: null
    budget: 10000
    model: scripted
  dev:
    reports_to: pm
    budget: 10000
    model: scripted
    tools: [read_file, write_file]
"""

SCRIPT = """\
pm:
  - {action: delegate, to: dev, goal: 写代码, acceptance: 能跑}
  - {action: wait}
  - {action: accept}
  - {action: deliver, status: success, artifact: release-1}
dev:
  - {action: deliver, status: success, artifact: login.py}
"""


def _run(args: list[str], *, cwd: Path, input_text: str | None = None) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(SRC) + (os.pathsep + existing if existing else "")
    return subprocess.run(
        [sys.executable, "-m", "platoon", *args],
        cwd=cwd,
        env=env,
        input=input_text,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_pyproject_declares_console_script() -> None:
    data = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["scripts"]["platoon"] == "platoon.cli:main"


def test_help_lists_run_and_validate(tmp_path: Path) -> None:
    result = _run(["--help"], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert "run" in result.stdout
    assert "validate" in result.stdout


def test_version_prints_the_declared_version(tmp_path: Path) -> None:
    data = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    result = _run(["--version"], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert data["project"]["version"] in result.stdout


def test_validate_accepts_a_good_spec(tmp_path: Path) -> None:
    spec = _write(tmp_path / "org.yaml", SPEC)
    result = _run(["validate", str(spec)], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert "cli-demo" in result.stdout


def test_validate_reports_invalid_spec_with_exit_code(tmp_path: Path) -> None:
    spec = _write(tmp_path / "bad.yaml", "org: bad\nroles:\n  pm:\n    budget: 10\n")
    result = _run(["validate", str(spec)], cwd=tmp_path)
    assert result.returncode == 2
    assert "invalid_org_spec" in result.stderr


def test_run_submits_a_task_and_queries_the_result(tmp_path: Path) -> None:
    spec = _write(tmp_path / "org.yaml", SPEC)
    script = _write(tmp_path / "script.yaml", SCRIPT)
    recording = tmp_path / "run.json"

    result = _run(
        [
            "run",
            str(spec),
            "--script",
            str(script),
            "--record-dir",
            str(tmp_path / "recordings"),
            "--submit",
            "交付登录功能",
            "--acceptance",
            "可以登录",
            "--to",
            "pm",
            "--wait",
            "5",
            "--export",
            str(recording),
            "--json",
        ],
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    task = json.loads(result.stdout)
    assert task["state"] == "succeeded"
    assert task["result"]["artifact"] == "release-1"
    assert task["children"]

    data = json.loads(recording.read_text(encoding="utf-8"))
    states = {(event["task"], event["state"]) for event in data["task_events"]}
    assert (task["id"], "succeeded") in states
    assert data["model_calls"]


def test_run_reads_commands_from_stdin(tmp_path: Path) -> None:
    spec = _write(tmp_path / "org.yaml", SPEC)
    result = _run(
        ["run", str(spec), "--record-dir", str(tmp_path / "recordings")],
        cwd=tmp_path,
        input_text="agents\ntree\nquit\n",
    )
    assert result.returncode == 0, result.stderr
    assert "pm" in result.stdout
    assert "dev" in result.stdout


def test_run_rejects_non_scripted_roles_without_a_provider(tmp_path: Path) -> None:
    spec = _write(tmp_path / "org.yaml", SPEC.replace("model: scripted", "model: gpt-demo"))
    result = _run(["run", str(spec), "--record-dir", str(tmp_path / "recordings")], cwd=tmp_path)
    assert result.returncode == 2
    assert "model_unavailable" in result.stderr
    assert "gpt-demo" in result.stderr
