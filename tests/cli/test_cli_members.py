"""CLI 成员管理、邀请与审计命令的集成测试（P4）。"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from tests.support import run_cli as _run
from tests.support import write_text as _write

SPEC = """\
org: cli-members
roles:
  pm:
    reports_to: null
    budget: 100
    model: scripted
members:
  alice:
    role: owner
    display_name: Alice
  bob:
    role: admin
  carol:
    role: member
"""


def _spec(tmp_path: Path) -> Path:
    return _write(tmp_path / "org.yaml", SPEC)


def _json(result: subprocess.CompletedProcess[str]) -> Any:
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_members_command_lists_declared_members(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    result = _run(
        ["members", str(spec), "--record-dir", str(tmp_path / "rec"), "--json"],
        cwd=tmp_path,
    )
    members = _json(result)
    assert set(members) == {"alice", "bob", "carol"}
    assert members["alice"]["display_name"] == "Alice"
    assert members["bob"]["role"] == "admin"


def test_invite_accept_and_list_invitations(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    rec = tmp_path / "rec"
    invited = _json(
        _run(
            [
                "invite",
                str(spec),
                "dave",
                "--role",
                "member",
                "--as",
                "bob",
                "--record-dir",
                str(rec),
                "--json",
            ],
            cwd=tmp_path,
        )
    )
    assert invited["status"] == "pending"
    assert invited["invited_by"] == "bob"

    pending = _json(
        _run(
            ["invitations", str(spec), "--status", "pending", "--record-dir", str(rec), "--json"],
            cwd=tmp_path,
        )
    )
    assert [item["name"] for item in pending] == ["dave"]

    accepted = _json(
        _run(
            ["accept", str(spec), invited["token"], "--record-dir", str(rec), "--json"],
            cwd=tmp_path,
        )
    )
    assert accepted["name"] == "dave"
    assert accepted["invited_by"] == "bob"

    members = _json(_run(["members", str(spec), "--record-dir", str(rec), "--json"], cwd=tmp_path))
    assert "dave" in members


def test_permission_denied_and_last_owner_exit_codes(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    rec = tmp_path / "rec"
    denied = _run(
        ["invite", str(spec), "dave", "--as", "carol", "--record-dir", str(rec)],
        cwd=tmp_path,
    )
    assert denied.returncode == 2
    assert "permission_denied" in denied.stderr

    last_owner = _run(
        ["remove", str(spec), "alice", "--as", "alice", "--record-dir", str(rec)],
        cwd=tmp_path,
    )
    assert last_owner.returncode == 2
    assert "last_owner" in last_owner.stderr


def test_audit_command_filters_and_requires_admin(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    rec = tmp_path / "rec"
    _json(
        _run(
            ["invite", str(spec), "dave", "--as", "bob", "--record-dir", str(rec), "--json"],
            cwd=tmp_path,
        )
    )
    entries = _json(
        _run(
            [
                "audit",
                str(spec),
                "--as",
                "bob",
                "--action",
                "member.invite",
                "--record-dir",
                str(rec),
                "--json",
            ],
            cwd=tmp_path,
        )
    )
    assert len(entries) == 1
    assert entries[0]["actor"] == "bob"
    assert entries[0]["target"] == "dave"

    denied = _run(
        ["audit", str(spec), "--as", "carol", "--record-dir", str(rec)],
        cwd=tmp_path,
    )
    assert denied.returncode == 2
    assert "permission_denied" in denied.stderr


def test_repl_can_query_members_and_switch_actor(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    result = _run(
        ["run", str(spec), "--record-dir", str(tmp_path / "rec"), "--as", "bob", "--json"],
        cwd=tmp_path,
        input_text="whoami\nmembers\nsu carol\nwhoami\naudit\nquit\n",
    )
    assert result.returncode == 0, result.stderr
    assert '"name": "bob"' in result.stdout
    assert '"name": "carol"' in result.stdout
    assert "alice" in result.stdout
    assert "permission_denied" in result.stderr


def test_permissions_command_shows_matrix(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    matrix = _json(
        _run(
            ["permissions", str(spec), "--record-dir", str(tmp_path / "rec"), "--json"],
            cwd=tmp_path,
        )
    )
    assert "member.role" in matrix["roles"]["owner"]
    assert "member.role" not in matrix["roles"]["admin"]
    assert matrix["own_only"] == ["task.cancel"]


def test_run_submit_as_member_records_issuer(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    result = _run(
        [
            "run",
            str(spec),
            "--record-dir",
            str(tmp_path / "rec"),
            "--submit",
            "写代码",
            "--acceptance",
            "能跑",
            "--to",
            "pm",
            "--as",
            "carol",
            "--wait",
            "0",
            "--json",
        ],
        cwd=tmp_path,
    )
    task = _json(result)
    assert task["issuer"] == "carol"
    assert task["assignee"] == "pm"
