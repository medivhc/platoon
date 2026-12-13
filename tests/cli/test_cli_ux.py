"""P16 CLI UX：帮助分组、可操作错误与稳定退出码（F-CLI-009）。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import platoon.cli as cli

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src"

SPEC = """\
org: ux-demo
roles:
  pm:
    reports_to: null
    budget: 10000
    model: scripted
  dev:
    reports_to: pm
    budget: 10000
    model: scripted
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


def test_exit_codes_are_stable_contract_values() -> None:
    assert cli.EXIT_OK == 0
    assert cli.EXIT_LOCAL_ERROR == 1
    assert cli.EXIT_CONTRACT_ERROR == 2
    assert cli.EXIT_TIMEOUT == 3
    assert cli.EXIT_INTERRUPTED == 130


@pytest.mark.feature("F-CLI-009")
def test_top_level_help_groups_commands_and_shows_examples(tmp_path: Path) -> None:
    result = _run(["--help"], cwd=tmp_path)

    assert result.returncode == cli.EXIT_OK, result.stderr
    for group in ("组织与任务", "录制与回放", "渠道", "远程审批", "成员管理"):
        assert group in result.stdout
    # 只匹配分组标题（行首缩进两格），避免命中子命令说明里的同名字样。
    assert (
        result.stdout.index("  组织与任务")
        < result.stdout.index("  录制与回放")
        < result.stdout.index("  渠道")
        < result.stdout.index("  远程审批")
        < result.stdout.index("  成员管理")
    )
    assert "approvals" in result.stdout
    assert "takeover" in result.stdout
    assert "示例：" in result.stdout
    assert "platoon validate examples/demo/org.yaml" in result.stdout
    assert "--submit" in result.stdout
    assert "退出码：" in result.stdout
    for code in ("0", "1", "2", "3", "130"):
        assert code in result.stdout


@pytest.mark.feature("F-CLI-009")
def test_each_subcommand_help_has_a_runnable_example(tmp_path: Path) -> None:
    expectations = {
        "validate": "platoon validate examples/demo/org.yaml",
        "run": "platoon run examples/demo/org.yaml",
        "replay": "platoon replay examples/demo/run.json",
        "compare": "platoon compare examples/demo/run.json",
        "serve": "platoon serve examples/demo/org.yaml",
        "approvals": "platoon approvals",
        "takeover": "platoon takeover t2 continue",
        "members": "platoon members examples/demo/team-org.yaml",
        "invitations": "platoon invitations examples/demo/team-org.yaml",
        "invite": "platoon invite examples/demo/team-org.yaml dave",
        "accept": "platoon accept examples/demo/team-org.yaml inv_xxx",
        "revoke": "platoon revoke examples/demo/team-org.yaml inv_xxx",
        "remove": "platoon remove examples/demo/team-org.yaml dave",
        "role": "platoon role examples/demo/team-org.yaml dave admin",
        "audit": "platoon audit examples/demo/team-org.yaml",
        "permissions": "platoon permissions examples/demo/team-org.yaml",
    }
    for command, example in expectations.items():
        result = _run([command, "--help"], cwd=tmp_path)
        assert result.returncode == cli.EXIT_OK, result.stderr
        assert "示例：" in result.stdout, command
        assert example in result.stdout, command
        if command == "run":
            assert "默认 5 秒" in result.stdout


@pytest.mark.feature("F-CLI-001")
def test_invalid_spec_error_suggests_running_validate(tmp_path: Path) -> None:
    spec = _write(tmp_path / "bad.yaml", "org: bad\nroles:\n  pm:\n    budget: 10\n")

    result = _run(["validate", str(spec)], cwd=tmp_path)

    assert result.returncode == cli.EXIT_CONTRACT_ERROR
    assert "invalid_org_spec" in result.stderr
    assert "提示：" in result.stderr
    assert "platoon validate" in result.stderr


@pytest.mark.feature("F-CLI-009")
def test_missing_recording_error_suggests_how_to_create_one(tmp_path: Path) -> None:
    result = _run(["replay", str(tmp_path / "missing.json")], cwd=tmp_path)

    assert result.returncode == cli.EXIT_LOCAL_ERROR
    assert "cli_error" in result.stderr
    assert "提示：" in result.stderr
    assert "--export" in result.stderr


@pytest.mark.feature("F-CLI-009")
def test_invalid_recording_error_suggests_re_exporting(tmp_path: Path) -> None:
    recording = _write(tmp_path / "broken.json", "{}")

    result = _run(["replay", str(recording)], cwd=tmp_path)

    assert result.returncode == cli.EXIT_CONTRACT_ERROR
    assert "invalid_recording" in result.stderr
    assert "提示：" in result.stderr
    assert "导出" in result.stderr


@pytest.mark.feature("F-CLI-009")
def test_argument_error_points_at_command_help(tmp_path: Path) -> None:
    result = _run(["run"], cwd=tmp_path)

    assert result.returncode == cli.EXIT_CONTRACT_ERROR
    assert "参数错误" in result.stderr
    assert "platoon run --help" in result.stderr


@pytest.mark.feature("F-CLI-003")
def test_wait_timeout_error_suggests_adjusting_the_wait(tmp_path: Path) -> None:
    spec = _write(tmp_path / "org.yaml", SPEC)
    script = _write(tmp_path / "script.yaml", "pm:\n  - {action: wait}\n")

    result = _run(
        [
            "run",
            str(spec),
            "--script",
            str(script),
            "--record-dir",
            str(tmp_path / "recordings"),
            "--submit",
            "不会完成的任务",
            "--to",
            "pm",
            "--wait",
            "0.05",
            "--wait-state",
            "succeeded",
            "--json",
        ],
        cwd=tmp_path,
    )

    assert result.returncode == cli.EXIT_TIMEOUT
    assert "timeout" in result.stderr
    assert "提示：" in result.stderr
    assert "--wait" in result.stderr


@pytest.mark.feature("F-CLI-005")
def test_unknown_shell_command_suggests_help(capsys: pytest.CaptureFixture[str]) -> None:
    class _NoopOrg:
        pass

    assert cli._dispatch(_NoopOrg(), "frobnicate", as_json=True) is True  # type: ignore[arg-type]

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "未知命令 frobnicate" in captured.err
    assert "提示：" in captured.err
    assert "help" in captured.err


@pytest.mark.feature("F-CLI-005")
def test_shell_usage_error_suggests_help(capsys: pytest.CaptureFixture[str]) -> None:
    class _NoopOrg:
        pass

    assert cli._dispatch(_NoopOrg(), "takeover", as_json=True) is True  # type: ignore[arg-type]

    captured = capsys.readouterr()
    assert "用法" in captured.err
    assert "提示：" in captured.err
    assert "--help" in captured.err


def test_json_errors_stay_machine_readable(tmp_path: Path) -> None:
    """提示只写到 stderr，stdout 在错误时仍保持为空，便于脚本消费。"""
    recording = _write(tmp_path / "broken.json", json.dumps({"version": 999}))

    result = _run(["replay", str(recording), "--json"], cwd=tmp_path)

    assert result.returncode == cli.EXIT_CONTRACT_ERROR
    assert result.stdout == ""
    assert result.stderr.startswith("invalid_recording:")
