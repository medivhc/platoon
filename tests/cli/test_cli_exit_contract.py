"""CLI 退出码与 stderr 格式契约（P42）。

F-CLI-009 承诺：成功为 0，本地/IO 错误为 1，契约/参数错误为 2，等待超时为 3，
人工中断为 130；错误只写 stderr，格式为稳定的 ``<code>: <reason>`` 加一行
``提示：...``，参数错误还要指向对应子命令的 ``--help``，任何路径都不打印
traceback。本模块按子命令把这份承诺固定下来，而不是只验证单个场景。

用例只通过真实子进程（``python -m platoon``）驱动 CLI，与用户实际调用一致。
"""

from __future__ import annotations

import json
import re
import socket
import subprocess
from pathlib import Path

import pytest

import platoon.cli as cli
from tests.support import REPO, assert_no_traceback, run_cli, write_spec
from tests.support import write_text as _write

pytestmark = pytest.mark.feature("F-CLI-009")

SUBCOMMANDS = [
    "validate",
    "run",
    "replay",
    "compare",
    "serve",
    "members",
    "invitations",
    "invite",
    "accept",
    "revoke",
    "remove",
    "role",
    "audit",
    "permissions",
]

GOOD_SPEC = """\
org: contract-demo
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

TEAM_SPEC = """\
org: contract-team
roles:
  pm:
    reports_to: null
    budget: 10000
    model: scripted
  dev:
    reports_to: pm
    budget: 10000
    model: scripted
members:
  alice:
    role: owner
  bob:
    role: admin
  carol:
    role: member
"""

WAIT_SCRIPT = """\
pm:
  - {action: wait}
"""

BAD_SCRIPT = """\
pm:
  - {action: explode}
"""


def _run(
    args: list[str], *, cwd: Path, input_text: str | None = None, timeout: int = 60
) -> subprocess.CompletedProcess[str]:
    return run_cli(args, cwd=cwd, input_text=input_text, timeout=timeout)


def _spec(tmp_path: Path) -> Path:
    return write_spec(tmp_path, GOOD_SPEC)


def _team_spec(tmp_path: Path) -> Path:
    return write_spec(tmp_path, TEAM_SPEC, name="team.yaml")


_assert_no_traceback = assert_no_traceback


def _assert_success(result: subprocess.CompletedProcess[str]) -> None:
    assert result.returncode == cli.EXIT_OK, result.stderr
    assert result.stderr == "", result.stderr
    _assert_no_traceback(result)


def _assert_domain_error(
    result: subprocess.CompletedProcess[str], code: str, *, exit_code: int = cli.EXIT_CONTRACT_ERROR
) -> None:
    assert result.returncode == exit_code, result.stderr
    assert result.stdout == "", result.stdout
    lines = result.stderr.splitlines()
    assert lines, "stderr must carry the error contract"
    assert re.match(rf"^{re.escape(code)}: .+", lines[0]), result.stderr
    assert any(line.startswith("提示：") for line in lines[1:]), result.stderr
    _assert_no_traceback(result)


def _assert_argparse_error(result: subprocess.CompletedProcess[str], subcommand: str) -> None:
    assert result.returncode == cli.EXIT_CONTRACT_ERROR, result.stderr
    assert result.stdout == "", result.stdout
    assert "usage: platoon" in result.stderr, result.stderr
    assert re.search(rf"^platoon {re.escape(subcommand)}: 参数错误：.+", result.stderr, re.MULTILINE), (
        result.stderr
    )
    assert f"`platoon {subcommand} --help`" in result.stderr, result.stderr
    assert any(line.startswith("提示：") for line in result.stderr.splitlines()), result.stderr
    _assert_no_traceback(result)


def test_exit_code_constants_are_the_public_contract() -> None:
    assert cli.EXIT_OK == 0
    assert cli.EXIT_LOCAL_ERROR == 1
    assert cli.EXIT_CONTRACT_ERROR == 2
    assert cli.EXIT_TIMEOUT == 3
    assert cli.EXIT_INTERRUPTED == 130


@pytest.mark.parametrize("subcommand", SUBCOMMANDS)
def test_each_subcommand_help_is_a_clean_success(tmp_path: Path, subcommand: str) -> None:
    result = _run([subcommand, "--help"], cwd=tmp_path)

    _assert_success(result)
    assert f"usage: platoon {subcommand}" in result.stdout, result.stdout
    assert "示例：" in result.stdout, result.stdout


@pytest.mark.parametrize("subcommand", SUBCOMMANDS)
def test_each_subcommand_rejects_missing_required_arguments(tmp_path: Path, subcommand: str) -> None:
    result = _run([subcommand], cwd=tmp_path)

    _assert_argparse_error(result, subcommand)


def test_validate_success_and_contract_failures(tmp_path: Path) -> None:
    good = _run(["validate", str(_spec(tmp_path))], cwd=tmp_path)
    _assert_success(good)
    assert "contract-demo" in good.stdout

    as_json = _run(["validate", str(_spec(tmp_path)), "--json"], cwd=tmp_path)
    _assert_success(as_json)
    assert json.loads(as_json.stdout)["org"] == "contract-demo"

    invalid = _write(tmp_path / "bad.yaml", "org: bad\nroles:\n  pm:\n    budget: 10\n")
    _assert_domain_error(_run(["validate", str(invalid)], cwd=tmp_path), "invalid_org_spec")

    # 组织声明读不到也走 invalid_org_spec（退出码 2），与“录制文件不存在”
    # 的本地 IO 错误（退出码 1）区分；用户指南与 --help 已按此澄清。
    _assert_domain_error(_run(["validate", str(tmp_path / "missing.yaml")], cwd=tmp_path), "invalid_org_spec")

    _assert_argparse_error(_run(["validate", str(_spec(tmp_path)), "unexpected"], cwd=tmp_path), "validate")


def test_run_success_and_local_contract_failures(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    record_dir = tmp_path / "recordings"

    # 非交互 stdin 立即 EOF：启动组织后干净退出。
    _assert_success(_run(["run", str(spec), "--record-dir", str(record_dir)], cwd=tmp_path, input_text=""))

    missing_to = _run(
        ["run", str(spec), "--record-dir", str(record_dir), "--submit", "目标"],
        cwd=tmp_path,
    )
    _assert_domain_error(missing_to, "cli_error", exit_code=cli.EXIT_CONTRACT_ERROR)

    bad_script = _write(tmp_path / "bad-script.yaml", BAD_SCRIPT)
    script_error = _run(
        ["run", str(spec), "--script", str(bad_script), "--record-dir", str(record_dir)],
        cwd=tmp_path,
    )
    _assert_domain_error(script_error, "cli_error", exit_code=cli.EXIT_LOCAL_ERROR)

    _assert_argparse_error(_run(["run", str(spec), "--wait", "-1"], cwd=tmp_path), "run")


def test_run_rejects_blank_submit_before_launch(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    for goal in ("", "   "):
        record_dir = tmp_path / f"blank-{len(goal)}"
        result = _run(
            [
                "run",
                str(spec),
                "--record-dir",
                str(record_dir),
                "--submit",
                goal,
                "--to",
                "pm",
            ],
            cwd=tmp_path,
        )
        _assert_domain_error(result, "cli_error", exit_code=cli.EXIT_CONTRACT_ERROR)
        assert "--submit" in result.stderr
        assert not record_dir.exists(), "空目标应在启动组织前被拒绝"


def test_shell_submit_rejects_empty_goal_and_missing_option_values(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    recording = tmp_path / "shell.json"
    result = _run(
        [
            "run",
            str(spec),
            "--record-dir",
            str(tmp_path / "recordings"),
            "--export",
            str(recording),
        ],
        cwd=tmp_path,
        input_text=(
            'submit --to pm --acceptance 能运行 ""\n'
            "submit --to pm --acceptance\n"
            "submit --to pm --deadline\n"
            f"export {recording}\n"
            "quit\n"
        ),
    )
    assert result.returncode == cli.EXIT_OK, result.stderr
    assert result.stdout == "", result.stdout
    assert "cli_error: submit 需要目标描述" in result.stderr
    assert "cli_error: --acceptance 需要参数" in result.stderr
    assert "cli_error: --deadline 需要参数" in result.stderr
    _assert_no_traceback(result)
    data = json.loads(recording.read_text(encoding="utf-8"))
    assert data["tasks"] == {}
    assert [action for action in data["human_actions"] if action["action"] == "submit"] == []


def test_run_timeout_uses_exit_three_and_keeps_task_snapshot(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    script = _write(tmp_path / "wait.yaml", WAIT_SCRIPT)

    result = _run(
        [
            "run",
            str(spec),
            "--script",
            str(script),
            "--record-dir",
            str(tmp_path / "recordings"),
            "--submit",
            "不会完成的目标",
            "--to",
            "pm",
            "--wait",
            "0.1",
            "--wait-state",
            "succeeded",
            "--json",
        ],
        cwd=tmp_path,
    )

    assert result.returncode == cli.EXIT_TIMEOUT, result.stderr
    lines = result.stderr.splitlines()
    assert lines
    assert lines[0].startswith("timeout: "), result.stderr
    assert any(line.startswith("提示：") for line in lines[1:]), result.stderr
    _assert_no_traceback(result)
    snapshot = json.loads(result.stdout)
    assert snapshot["id"]
    assert snapshot["state"] == "running"


def test_replay_success_and_failure_contracts(tmp_path: Path) -> None:
    recording = REPO / "examples" / "demo" / "run.json"

    replayed = _run(["replay", str(recording), "--json"], cwd=tmp_path)
    _assert_success(replayed)
    assert json.loads(replayed.stdout)["verified"] is True

    missing = _run(["replay", str(tmp_path / "missing.json")], cwd=tmp_path)
    _assert_domain_error(missing, "cli_error", exit_code=cli.EXIT_LOCAL_ERROR)

    broken = _write(tmp_path / "broken.json", '{"not": "a recording"}')
    _assert_domain_error(_run(["replay", str(broken)], cwd=tmp_path), "invalid_recording")

    unknown_task = _run(["replay", str(recording), "--task", "no-such-task", "--json"], cwd=tmp_path)
    _assert_domain_error(unknown_task, "unknown_task")


def test_compare_success_and_failure_contracts(tmp_path: Path) -> None:
    recording = REPO / "examples" / "demo" / "run.json"

    compared = _run(["compare", str(recording), "--json"], cwd=tmp_path)
    _assert_success(compared)
    assert json.loads(compared.stdout)["recording"].endswith("run.json")

    missing = _run(["compare", str(tmp_path / "missing.json")], cwd=tmp_path)
    _assert_domain_error(missing, "cli_error", exit_code=cli.EXIT_LOCAL_ERROR)

    bad = _write(tmp_path / "bad.yaml", "org: bad\nroles:\n  pm:\n    budget: 10\n")
    _assert_domain_error(
        _run(["compare", str(recording), "--org", str(bad)], cwd=tmp_path), "invalid_org_spec"
    )


def test_serve_rejects_out_of_range_port(tmp_path: Path) -> None:
    _assert_argparse_error(_run(["serve", str(_spec(tmp_path)), "--port", "70000"], cwd=tmp_path), "serve")


def test_serve_bind_failure_is_a_local_error(tmp_path: Path) -> None:
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    try:
        port = blocker.getsockname()[1]
        result = _run(
            [
                "serve",
                str(_spec(tmp_path)),
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--record-dir",
                str(tmp_path / "recordings"),
            ],
            cwd=tmp_path,
            timeout=30,
        )
    finally:
        blocker.close()

    _assert_domain_error(result, "cli_error", exit_code=cli.EXIT_LOCAL_ERROR)


def test_membership_read_commands_succeed_with_json(tmp_path: Path) -> None:
    team = str(_team_spec(tmp_path))
    record_dir = str(tmp_path / "recordings")

    members = _run(["members", team, "--record-dir", record_dir, "--json"], cwd=tmp_path)
    _assert_success(members)
    assert set(json.loads(members.stdout)) == {"alice", "bob", "carol"}

    invitations = _run(["invitations", team, "--record-dir", record_dir, "--json"], cwd=tmp_path)
    _assert_success(invitations)
    assert json.loads(invitations.stdout) == []

    permissions = _run(["permissions", team, "--record-dir", record_dir, "--json"], cwd=tmp_path)
    _assert_success(permissions)
    assert "roles" in json.loads(permissions.stdout)

    audit = _run(["audit", team, "--as", "alice", "--record-dir", record_dir, "--json"], cwd=tmp_path)
    _assert_success(audit)
    assert isinstance(json.loads(audit.stdout), list)


def test_membership_writes_succeed_and_keep_stderr_clean(tmp_path: Path) -> None:
    team = str(_team_spec(tmp_path))
    record_dir = str(tmp_path / "recordings")

    invited = _run(
        ["invite", team, "dave", "--as", "alice", "--record-dir", record_dir, "--json"],
        cwd=tmp_path,
    )
    _assert_success(invited)
    token = json.loads(invited.stdout)["token"]

    accepted = _run(["accept", team, token, "--record-dir", record_dir, "--json"], cwd=tmp_path)
    _assert_success(accepted)
    assert json.loads(accepted.stdout)["name"] == "dave"

    second = _run(
        ["invite", team, "erin", "--as", "alice", "--record-dir", record_dir, "--json"],
        cwd=tmp_path,
    )
    _assert_success(second)
    revoke_token = json.loads(second.stdout)["token"]

    revoked = _run(
        ["revoke", team, revoke_token, "--as", "alice", "--record-dir", record_dir, "--json"],
        cwd=tmp_path,
    )
    _assert_success(revoked)
    assert json.loads(revoked.stdout)["status"] == "revoked"

    removed = _run(
        ["remove", team, "carol", "--as", "alice", "--record-dir", record_dir, "--json"],
        cwd=tmp_path,
    )
    _assert_success(removed)

    changed = _run(
        ["role", team, "bob", "member", "--as", "alice", "--record-dir", record_dir, "--json"],
        cwd=tmp_path,
    )
    _assert_success(changed)
    assert json.loads(changed.stdout)["role"] == "member"


def test_membership_contract_errors_have_stable_codes(tmp_path: Path) -> None:
    team = str(_team_spec(tmp_path))
    record_dir = str(tmp_path / "recordings")

    _assert_domain_error(_run(["members", str(tmp_path / "missing.yaml")], cwd=tmp_path), "invalid_org_spec")
    _assert_domain_error(
        _run(["members", team, "--as", "nobody", "--record-dir", record_dir], cwd=tmp_path),
        "member_not_found",
    )
    _assert_domain_error(
        _run(
            ["invite", team, "eve", "--as", "carol", "--record-dir", record_dir],
            cwd=tmp_path,
        ),
        "permission_denied",
    )
    _assert_domain_error(
        _run(["accept", team, "inv_missing", "--record-dir", record_dir], cwd=tmp_path),
        "invitation_not_found",
    )
    _assert_domain_error(
        _run(
            ["revoke", team, "inv_missing", "--as", "alice", "--record-dir", record_dir],
            cwd=tmp_path,
        ),
        "invitation_not_found",
    )
    _assert_domain_error(
        _run(
            ["remove", team, "zed", "--as", "alice", "--record-dir", record_dir],
            cwd=tmp_path,
        ),
        "member_not_found",
    )
    _assert_domain_error(
        _run(
            ["remove", team, "alice", "--as", "alice", "--record-dir", record_dir],
            cwd=tmp_path,
        ),
        "last_owner",
    )
    _assert_domain_error(
        _run(
            ["role", team, "alice", "member", "--as", "alice", "--record-dir", record_dir],
            cwd=tmp_path,
        ),
        "last_owner",
    )
    _assert_domain_error(
        _run(
            ["audit", team, "--as", "carol", "--record-dir", record_dir],
            cwd=tmp_path,
        ),
        "permission_denied",
    )
    _assert_domain_error(
        _run(["permissions", team, "--as", "nobody", "--record-dir", record_dir], cwd=tmp_path),
        "member_not_found",
    )


def test_invalid_enum_and_numeric_arguments_are_argparse_errors(tmp_path: Path) -> None:
    team = str(_team_spec(tmp_path))
    record_dir = str(tmp_path / "recordings")

    _assert_argparse_error(
        _run(["invitations", team, "--status", "weird", "--record-dir", record_dir], cwd=tmp_path),
        "invitations",
    )
    _assert_argparse_error(
        _run(["invite", team, "dave", "--ttl", "0", "--record-dir", record_dir], cwd=tmp_path),
        "invite",
    )
    _assert_argparse_error(
        _run(
            ["role", team, "bob", "boss", "--as", "alice", "--record-dir", record_dir],
            cwd=tmp_path,
        ),
        "role",
    )
    _assert_argparse_error(
        _run(["audit", team, "--limit", "0", "--record-dir", record_dir], cwd=tmp_path),
        "audit",
    )
