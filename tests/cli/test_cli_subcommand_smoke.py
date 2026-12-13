"""P55 CLI 子命令集成冒烟：每个子命令至少一条成功路径。

这些用例通过真实子进程（``python -m platoon``）驱动 CLI，与用户调用一致；
P54 拆出 ``cli_parser`` / ``cli_common`` / ``cli_commands`` / ``cli_shell`` 后，
用它们保证入口分发、参数解析和子命令实现仍然接在一起。
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

pytestmark = pytest.mark.feature("F-CLI-009")

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src"

TEAM_SPEC = """\
org: smoke-team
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


def _run(
    args: list[str], *, cwd: Path, input_text: str | None = None, timeout: int = 60
) -> subprocess.CompletedProcess[str]:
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
        timeout=timeout,
        check=False,
    )


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def _team(tmp_path: Path) -> Path:
    return _write(tmp_path / "team.yaml", TEAM_SPEC)


def _ok(result: subprocess.CompletedProcess[str]) -> None:
    assert result.returncode == 0, result.stderr
    assert "Traceback" not in result.stderr, result.stderr


def test_smoke_matrix_covers_every_parser_subcommand() -> None:
    """新增子命令时必须同时补一条成功路径，避免只测 --help。"""
    from platoon.cli_parser import _build_parser

    _, subparsers = _build_parser()
    covered = {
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
    }
    assert covered == set(subparsers.choices)


def test_validate_smoke(tmp_path: Path) -> None:
    result = _run(["validate", str(_team(tmp_path)), "--json"], cwd=tmp_path)
    _ok(result)
    assert json.loads(result.stdout)["org"] == "smoke-team"


def test_run_smoke(tmp_path: Path) -> None:
    result = _run(
        [
            "run",
            str(REPO / "examples" / "demo" / "org.yaml"),
            "--script",
            str(REPO / "examples" / "demo" / "turns.yaml"),
            "--record-dir",
            str(tmp_path / "recordings"),
            "--submit",
            "交付登录功能",
            "--acceptance",
            "可以登录",
            "--to",
            "pm",
            "--wait",
            "10",
            "--json",
        ],
        cwd=tmp_path,
    )
    _ok(result)
    assert json.loads(result.stdout)["state"] == "succeeded"


def test_replay_smoke(tmp_path: Path) -> None:
    result = _run(
        ["replay", str(REPO / "examples" / "demo" / "run.json"), "--task", "t1", "--json"],
        cwd=tmp_path,
    )
    _ok(result)
    assert json.loads(result.stdout)["verified"] is True


def test_compare_smoke(tmp_path: Path) -> None:
    result = _run(
        ["compare", str(REPO / "examples" / "demo" / "run.json"), "--json"],
        cwd=tmp_path,
    )
    _ok(result)
    assert json.loads(result.stdout)["changed"] is False


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_serve_smoke(tmp_path: Path) -> None:
    """serve 前台阻塞；用临时端口启动、探测 /health 后再终止。"""
    port = _free_port()
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(SRC) + (os.pathsep + existing if existing else "")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "platoon",
            "serve",
            str(_team(tmp_path)),
            "--port",
            str(port),
            "--record-dir",
            str(tmp_path / "recordings"),
            "--json",
        ],
        cwd=tmp_path,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        health: dict[str, object] | None = None
        deadline = time.monotonic() + 15
        last_error: OSError | None = None
        while time.monotonic() < deadline and proc.poll() is None:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as response:
                    health = json.loads(response.read())
                break
            except OSError as exc:
                last_error = exc
                time.sleep(0.1)
        if health is None:
            stderr = proc.stderr.read() if proc.poll() is not None and proc.stderr is not None else ""
            raise AssertionError(f"serve 未启动：{last_error}; stderr={stderr}")
        assert health["ok"] is True
        assert health["org"] == "smoke-team"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)
        if proc.stdout is not None:
            proc.stdout.close()
        if proc.stderr is not None:
            proc.stderr.close()


def test_membership_read_smoke(tmp_path: Path) -> None:
    team = str(_team(tmp_path))
    record_dir = str(tmp_path / "recordings")

    members = _run(["members", team, "--record-dir", record_dir, "--json"], cwd=tmp_path)
    _ok(members)
    assert set(json.loads(members.stdout)) == {"alice", "bob", "carol"}

    invitations = _run(["invitations", team, "--record-dir", record_dir, "--json"], cwd=tmp_path)
    _ok(invitations)
    assert json.loads(invitations.stdout) == []

    audit = _run(["audit", team, "--as", "alice", "--record-dir", record_dir, "--json"], cwd=tmp_path)
    _ok(audit)
    assert isinstance(json.loads(audit.stdout), list)

    permissions = _run(["permissions", team, "--record-dir", record_dir, "--json"], cwd=tmp_path)
    _ok(permissions)
    assert "roles" in json.loads(permissions.stdout)


def test_membership_write_smoke(tmp_path: Path) -> None:
    team = str(_team(tmp_path))
    record_dir = str(tmp_path / "recordings")

    invited = _run(
        ["invite", team, "dave", "--as", "alice", "--record-dir", record_dir, "--json"],
        cwd=tmp_path,
    )
    _ok(invited)
    token = json.loads(invited.stdout)["token"]

    accepted = _run(["accept", team, token, "--record-dir", record_dir, "--json"], cwd=tmp_path)
    _ok(accepted)
    assert json.loads(accepted.stdout)["name"] == "dave"

    second = _run(
        ["invite", team, "erin", "--as", "alice", "--record-dir", record_dir, "--json"],
        cwd=tmp_path,
    )
    _ok(second)
    revoke_token = json.loads(second.stdout)["token"]

    revoked = _run(
        ["revoke", team, revoke_token, "--as", "alice", "--record-dir", record_dir, "--json"],
        cwd=tmp_path,
    )
    _ok(revoked)
    assert json.loads(revoked.stdout)["status"] == "revoked"

    removed = _run(
        ["remove", team, "carol", "--as", "alice", "--record-dir", record_dir, "--json"],
        cwd=tmp_path,
    )
    _ok(removed)
    assert json.loads(removed.stdout)["name"] == "carol"

    changed = _run(
        ["role", team, "bob", "member", "--as", "alice", "--record-dir", record_dir, "--json"],
        cwd=tmp_path,
    )
    _ok(changed)
    assert json.loads(changed.stdout)["role"] == "member"
