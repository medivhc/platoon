"""P34 CLI 错误提示端到端回归：每个可渲染的错误码都至少有一条集成用例。

p16 为 CLI 增加了“稳定错误码 + 一行 `提示：...`”的错误体验，但当时只覆盖了少数
路径。这里按错误码补齐：优先通过真实子进程（``python -m platoon``）触发；只出现在
交互式 shell 的错误用真实 stdin 驱动；``file_not_found`` / ``tool_not_allowed``
由 agent 动作产生，CLI 侧只负责渲染，因此直接校验共享的 ``_print_error`` 输出。
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

import platoon.api as api
import platoon.cli as cli
from platoon.actions import ActionContext, ActionExecutor
from platoon.budget import BudgetBook
from platoon.bus import ChannelBus
from platoon.errors import CONTRACT_ERROR_CODES, PlatoonError
from platoon.ids import Ids
from platoon.kb import KnowledgeBase, KnowledgeEntry
from platoon.membership import MemberRegistry
from platoon.task import TaskTable
from platoon.workspace import Workspace

pytestmark = pytest.mark.feature("F-CLI-009")

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src"

SPEC = """\
org: hint-demo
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

SCRIPT = """\
pm:
  - {action: delegate, to: dev, goal: 写代码, acceptance: 能跑}
  - {action: wait}
  - {action: accept}
  - {action: deliver, status: success, artifact: release-1}
dev:
  - {action: deliver, status: success, artifact: login.py}
"""

MEMBER_SPEC = """\
org: hint-members
roles:
  pm:
    reports_to: null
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

RATE_LIMITED_SPEC = """\
org: hint-rate-limit
roles:
  pm:
    reports_to: null
    budget: 10000
    model: scripted
rate_limit:
  max_requests: 1
  window_s: 60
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


def _exported_run(tmp_path: Path) -> Path:
    """跑一次成功闭环并导出录制，供回放/分叉用例复用。"""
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
        ],
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    return recording


def _assert_hint(result: subprocess.CompletedProcess[str], code: str, fragment: str) -> None:
    shell_only = {"kb_not_found", "invalid_state", "task_already_ended", "rate_limited"}
    assert result.returncode != 0 or code in shell_only
    assert f"{code}:" in result.stderr, result.stderr
    assert "提示：" in result.stderr, result.stderr
    assert fragment in result.stderr, result.stderr
    assert "Traceback" not in result.stderr


def test_invalid_org_spec_hint_points_at_validate(tmp_path: Path) -> None:
    bad = _write(tmp_path / "bad.yaml", "org: bad\nroles:\n  pm:\n    budget: 10\n")

    result = _run(["validate", str(bad)], cwd=tmp_path)

    _assert_hint(result, "invalid_org_spec", "platoon validate")
    assert result.returncode == cli.EXIT_CONTRACT_ERROR


def test_unreadable_org_spec_hint_points_at_the_path(tmp_path: Path) -> None:
    """同一错误码的“文件读不到”分支要给出路径排查建议，而不是泛泛的字段提示。"""
    result = _run(["validate", str(tmp_path / "missing.yaml")], cwd=tmp_path)

    _assert_hint(result, "invalid_org_spec", "路径是否存在")
    assert result.returncode == cli.EXIT_CONTRACT_ERROR


def test_model_unavailable_hint_points_at_scripted_or_provider(tmp_path: Path) -> None:
    spec = _write(
        tmp_path / "org.yaml",
        SPEC.replace("model: scripted", "model: gpt-demo", 1),
    )

    result = _run(["run", str(spec), "--record-dir", str(tmp_path / "rec")], cwd=tmp_path)

    _assert_hint(result, "model_unavailable", "scripted")
    assert "gpt-demo" in result.stderr
    assert result.returncode == cli.EXIT_CONTRACT_ERROR


def test_invalid_recording_hint_points_at_re_export(tmp_path: Path) -> None:
    broken = _write(tmp_path / "broken.json", "{}")

    result = _run(["replay", str(broken)], cwd=tmp_path)

    _assert_hint(result, "invalid_recording", "重新生成")
    assert result.returncode == cli.EXIT_CONTRACT_ERROR


def test_replay_diverged_hint_points_at_the_original_version(tmp_path: Path) -> None:
    recording = _exported_run(tmp_path)
    data = json.loads(recording.read_text(encoding="utf-8"))
    data["task_events"].pop()
    tampered = _write(tmp_path / "tampered.json", json.dumps(data, ensure_ascii=False))

    result = _run(["replay", str(tampered)], cwd=tmp_path)

    _assert_hint(result, "replay_diverged", "同一版本")
    assert result.returncode == cli.EXIT_CONTRACT_ERROR


def test_unknown_agent_hint_points_at_validate_or_shell(tmp_path: Path) -> None:
    spec = _write(tmp_path / "org.yaml", SPEC)

    result = _run(
        [
            "run",
            str(spec),
            "--record-dir",
            str(tmp_path / "rec"),
            "--submit",
            "目标",
            "--to",
            "nobody",
        ],
        cwd=tmp_path,
    )

    _assert_hint(result, "unknown_agent", "agents")
    assert "nobody" in result.stderr
    assert result.returncode == cli.EXIT_CONTRACT_ERROR


def test_unknown_task_hint_points_at_shell_tasks(tmp_path: Path) -> None:
    recording = _exported_run(tmp_path)

    result = _run(["replay", str(recording), "--task", "t404"], cwd=tmp_path)

    _assert_hint(result, "unknown_task", "tasks")
    assert "t404" in result.stderr
    assert result.returncode == cli.EXIT_CONTRACT_ERROR


def test_kb_not_found_hint_points_at_the_knowledge_key(tmp_path: Path) -> None:
    spec = _write(tmp_path / "org.yaml", SPEC)

    result = _run(
        ["run", str(spec), "--record-dir", str(tmp_path / "rec")],
        cwd=tmp_path,
        input_text="kb nope\nquit\n",
    )

    _assert_hint(result, "kb_not_found", "knowledge")
    assert result.returncode == cli.EXIT_OK


def test_invalid_state_hint_points_at_task_status(tmp_path: Path) -> None:
    spec = _write(tmp_path / "org.yaml", SPEC)

    result = _run(
        ["run", str(spec), "--record-dir", str(tmp_path / "rec")],
        cwd=tmp_path,
        input_text="takeover t1 explode\nquit\n",
    )

    _assert_hint(result, "invalid_state", "task <id>")
    assert result.returncode == cli.EXIT_OK


def test_task_already_ended_hint_points_at_resubmitting(tmp_path: Path, capsys) -> None:
    """终态任务不能再取消；用真实组织 + CLI dispatch 校验提示，避免依赖 shell 时序。"""
    spec = _write(tmp_path / "org.yaml", SPEC)
    model = cli.ScriptedFileModel(
        {
            "pm": [
                {"action": "delegate", "to": "dev", "goal": "写代码", "acceptance": "能跑"},
                {"action": "wait"},
                {"action": "accept"},
                {"action": "deliver", "status": "success", "artifact": "release-1"},
            ],
            "dev": [{"action": "deliver", "status": "success", "artifact": "login.py"}],
        }
    )
    org = api.launch(spec, model=model, llm=None, record_dir=tmp_path / "rec")
    try:
        tid = org.submit("交付登录功能", "可以登录", to="pm")
        deadline = time.monotonic() + 10
        while org.task(tid)["state"] not in {"succeeded", "failed", "cancelled"}:
            assert time.monotonic() < deadline, f"任务未进入终态：{org.task(tid)}"
            time.sleep(0.01)
        assert cli._dispatch(org, f"cancel {tid}", as_json=True) is True
    finally:
        org.stop()

    err = capsys.readouterr().err
    assert "task_already_ended:" in err
    assert "提示：" in err
    assert "重新提交" in err


@pytest.mark.parametrize(
    ("code", "reason", "fragment"),
    [
        ("file_not_found", "文件不存在：missing.txt", "--export"),
        ("tool_not_allowed", "工具 write_file 未在 tools 白名单", "tools"),
    ],
)
def test_agent_action_error_codes_are_renderable_as_cli_hints(
    code: str, reason: str, fragment: str, capsys
) -> None:
    """这两个码由 agent 动作产生；CLI 共享渲染器必须仍能给出可操作建议。"""
    cli._print_error(code, reason)

    err = capsys.readouterr().err
    assert err.startswith(f"{code}: {reason}")
    assert "提示：" in err
    assert fragment in err


def test_timeout_hint_points_at_wait_options(tmp_path: Path) -> None:
    spec = _write(tmp_path / "org.yaml", SPEC)
    script = _write(tmp_path / "script.yaml", "pm:\n  - {action: wait}\n")

    result = _run(
        [
            "run",
            str(spec),
            "--script",
            str(script),
            "--record-dir",
            str(tmp_path / "rec"),
            "--submit",
            "不会完成的任务",
            "--to",
            "pm",
            "--wait",
            "0.05",
            "--wait-state",
            "succeeded",
        ],
        cwd=tmp_path,
    )

    _assert_hint(result, "timeout", "--wait")
    assert result.returncode == cli.EXIT_TIMEOUT


def test_interrupted_hint_explains_it_is_safe_to_rerun(tmp_path: Path, monkeypatch, capsys) -> None:
    class _FakeOrg:
        spec = type("Spec", (), {"name": "fake"})()

        def stop(self) -> None:
            pass

        def export_recording(self, path: Path) -> Path:
            return Path(path)

    def _interrupt(*args: Any, **kwargs: Any) -> int:
        raise KeyboardInterrupt

    monkeypatch.setattr("platoon.api.launch", lambda *a, **k: _FakeOrg())
    monkeypatch.setattr(cli, "_repl", _interrupt)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    spec = _write(tmp_path / "org.yaml", SPEC)

    code = cli.main(["run", str(spec), "--record-dir", str(tmp_path / "rec")])

    err = capsys.readouterr().err
    assert code == cli.EXIT_INTERRUPTED
    assert "interrupted:" in err
    assert "提示：" in err
    assert "重新运行" in err


def test_cli_error_hint_explains_the_script_format(tmp_path: Path) -> None:
    spec = _write(tmp_path / "org.yaml", SPEC)
    script = _write(tmp_path / "bad-script.yaml", "- not-a-role-map\n")

    result = _run(
        ["run", str(spec), "--record-dir", str(tmp_path / "rec"), "--script", str(script)],
        cwd=tmp_path,
    )

    _assert_hint(result, "cli_error", "角色名")
    assert result.returncode == cli.EXIT_LOCAL_ERROR


def test_cli_error_for_submit_without_to_points_at_help(tmp_path: Path) -> None:
    spec = _write(tmp_path / "org.yaml", SPEC)

    result = _run(
        ["run", str(spec), "--record-dir", str(tmp_path / "rec"), "--submit", "目标"],
        cwd=tmp_path,
    )

    _assert_hint(result, "cli_error", "--help")
    assert result.returncode == cli.EXIT_CONTRACT_ERROR


# ---- 成员 / 邀请 / 限流：CLI 命令层错误 ----------------------------------


def _member_spec(tmp_path: Path) -> Path:
    return _write(tmp_path / "org.yaml", MEMBER_SPEC)


def _render(code: str, capsys: pytest.CaptureFixture[str], reason: str = "测试原因") -> str:
    cli._print_error(code, f"{reason}（{code}）")
    return capsys.readouterr().err


def test_permission_denied_hint_points_at_permissions(tmp_path: Path) -> None:
    spec = _member_spec(tmp_path)

    result = _run(
        ["invite", str(spec), "dave", "--as", "carol", "--record-dir", str(tmp_path / "rec")],
        cwd=tmp_path,
    )

    _assert_hint(result, "permission_denied", "permissions")
    assert result.returncode == cli.EXIT_CONTRACT_ERROR


def test_member_not_found_hint_points_at_members(tmp_path: Path) -> None:
    spec = _member_spec(tmp_path)

    result = _run(
        ["members", str(spec), "--as", "ghost", "--record-dir", str(tmp_path / "rec")],
        cwd=tmp_path,
    )

    _assert_hint(result, "member_not_found", "platoon members")
    assert result.returncode == cli.EXIT_CONTRACT_ERROR


def test_member_exists_hint_points_at_role_or_remove(tmp_path: Path) -> None:
    spec = _member_spec(tmp_path)

    result = _run(
        ["invite", str(spec), "bob", "--as", "alice", "--record-dir", str(tmp_path / "rec")],
        cwd=tmp_path,
    )

    _assert_hint(result, "member_exists", "platoon role")
    assert result.returncode == cli.EXIT_CONTRACT_ERROR


def test_invitation_exists_hint_points_at_pending_invitations(tmp_path: Path) -> None:
    spec = _member_spec(tmp_path)
    rec = tmp_path / "rec"

    first = _run(
        ["invite", str(spec), "dave", "--as", "alice", "--record-dir", str(rec), "--json"],
        cwd=tmp_path,
    )
    assert first.returncode == cli.EXIT_OK, first.stderr

    result = _run(["invite", str(spec), "dave", "--as", "alice", "--record-dir", str(rec)], cwd=tmp_path)

    _assert_hint(result, "invitation_exists", "--status pending")
    assert result.returncode == cli.EXIT_CONTRACT_ERROR


def test_invitation_not_found_hint_points_at_invitations(tmp_path: Path) -> None:
    spec = _member_spec(tmp_path)

    result = _run(["accept", str(spec), "inv_missing", "--record-dir", str(tmp_path / "rec")], cwd=tmp_path)

    _assert_hint(result, "invitation_not_found", "platoon invitations")
    assert result.returncode == cli.EXIT_CONTRACT_ERROR


def test_invitation_not_pending_hint_points_at_reinvite(tmp_path: Path) -> None:
    spec = _member_spec(tmp_path)
    rec = tmp_path / "rec"
    invited = json.loads(
        _run(
            ["invite", str(spec), "dave", "--as", "alice", "--record-dir", str(rec), "--json"],
            cwd=tmp_path,
        ).stdout
    )
    accepted = _run(["accept", str(spec), invited["token"], "--record-dir", str(rec)], cwd=tmp_path)
    assert accepted.returncode == cli.EXIT_OK, accepted.stderr

    result = _run(["accept", str(spec), invited["token"], "--record-dir", str(rec)], cwd=tmp_path)

    _assert_hint(result, "invitation_not_pending", "platoon invite")
    assert result.returncode == cli.EXIT_CONTRACT_ERROR


def test_invitation_expired_hint_points_at_a_new_invite(tmp_path: Path) -> None:
    spec = _member_spec(tmp_path)
    rec = tmp_path / "rec"
    invited = json.loads(
        _run(
            [
                "invite",
                str(spec),
                "dave",
                "--as",
                "alice",
                "--ttl",
                "0.01",
                "--record-dir",
                str(rec),
                "--json",
            ],
            cwd=tmp_path,
        ).stdout
    )
    time.sleep(0.05)

    result = _run(["accept", str(spec), invited["token"], "--record-dir", str(rec)], cwd=tmp_path)

    _assert_hint(result, "invitation_expired", "platoon invite")
    assert result.returncode == cli.EXIT_CONTRACT_ERROR


def test_last_owner_hint_points_at_promoting_another_owner(tmp_path: Path) -> None:
    spec = _member_spec(tmp_path)

    result = _run(
        ["remove", str(spec), "alice", "--as", "alice", "--record-dir", str(tmp_path / "rec")],
        cwd=tmp_path,
    )

    _assert_hint(result, "last_owner", "提升为 owner")
    assert result.returncode == cli.EXIT_CONTRACT_ERROR


def test_invalid_membership_hint_points_at_the_store_file(tmp_path: Path) -> None:
    spec = _member_spec(tmp_path)
    rec = tmp_path / "rec"
    rec.mkdir()
    (rec / "members.json").write_text("not-json", encoding="utf-8")

    result = _run(["members", str(spec), "--record-dir", str(rec)], cwd=tmp_path)

    _assert_hint(result, "invalid_membership", "members.json")
    assert result.returncode == cli.EXIT_CONTRACT_ERROR


def test_rate_limited_hint_points_at_rate_limit(tmp_path: Path) -> None:
    spec = _write(tmp_path / "org.yaml", RATE_LIMITED_SPEC)

    result = _run(
        ["run", str(spec), "--record-dir", str(tmp_path / "rec")],
        cwd=tmp_path,
        input_text="submit --to pm 第一个\nsubmit --to pm 第二个\nquit\n",
    )

    _assert_hint(result, "rate_limited", "rate_limit")
    assert "max_requests" in result.stderr


# ---- 动作 / 成员注册表层错误 -------------------------------------------


def _action_context(
    tmp_path: Path,
    *,
    kb: KnowledgeBase | None = None,
    workspace: Workspace | None = None,
    tool_names: frozenset[str] = frozenset(),
    subordinates: frozenset[str] = frozenset(),
) -> ActionContext:
    tasks = TaskTable()
    tasks.create(task_id="t1", issuer="human", assignee="pm", goal="目标", acceptance="验收")
    return ActionContext(
        actor="pm",
        task=tasks.get("t1"),
        event={},
        tasks=tasks,
        bus=ChannelBus(),
        kb=kb or KnowledgeBase(),
        budget=BudgetBook({"pm": 100}),
        workspaces={},
        ids=Ids(),
        tool_names=tool_names,
        notify=lambda *_: None,
        subordinates=subordinates,
        workspace=workspace,
    )


def test_not_direct_subordinate_action_error_has_a_hint(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    result = ActionExecutor().execute(
        {"action": "delegate", "to": "dev", "goal": "写代码", "acceptance": "能跑"},
        _action_context(tmp_path),
    )

    assert result["ok"] is False
    assert result["error"] == "not_direct_subordinate"
    assert "reports_to" in _render("not_direct_subordinate", capsys)


def test_kb_not_owner_action_error_has_a_hint(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    kb = KnowledgeBase({"doc": KnowledgeEntry(value="v1", version=1, owner="alice")})

    result = ActionExecutor().execute(
        {"action": "write_kb", "key": "doc", "value": "v2"},
        _action_context(tmp_path, kb=kb),
    )

    assert result["ok"] is False
    assert result["error"] == "kb_not_owner"
    assert "owner" in _render("kb_not_owner", capsys)


def test_outside_workspace_action_error_has_a_hint(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = Workspace(root=tmp_path, base_sha="deadbeef", test_command="true")

    result = ActionExecutor().execute(
        {"action": "call_tool", "tool": "read_file", "args": {"path": "../escape.txt"}},
        _action_context(tmp_path, workspace=workspace, tool_names=frozenset({"read_file"})),
    )

    assert result["ok"] is False
    assert result["error"] == "outside_workspace"
    assert "workspace.repo" in _render("outside_workspace", capsys)


def test_workspace_not_configured_action_error_has_a_hint(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    result = ActionExecutor().execute(
        {"action": "call_tool", "tool": "read_file", "args": {"path": "README.md"}},
        _action_context(tmp_path, tool_names=frozenset({"read_file"})),
    )

    assert result["ok"] is False
    assert result["error"] == "workspace_not_configured"
    assert "workspace.repo" in _render("workspace_not_configured", capsys)


def test_invalid_member_seed_has_a_hint(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(PlatoonError) as exc_info:
        MemberRegistry({"alice": {"role": "member"}})

    assert exc_info.value.code == "invalid_member"
    assert "owner" in _render("invalid_member", capsys)


def test_invalid_role_has_a_hint(capsys: pytest.CaptureFixture[str]) -> None:
    registry = MemberRegistry({"alice": {"role": "owner"}, "bob": {"role": "member"}})

    with pytest.raises(PlatoonError) as exc_info:
        registry.set_role("bob", "boss", actor="alice")

    assert exc_info.value.code == "invalid_role"
    assert "owner/admin/member" in _render("invalid_role", capsys)


def test_every_hint_bearing_code_has_a_non_empty_hint() -> None:
    """防止新增错误码时只加常量、忘了写修复建议。"""
    for code, hint in cli._ERROR_HINTS.items():
        assert hint.strip(), code
        assert cli._hint_for(code, "reason") == hint

    for code in ("timeout", "interrupted", "cli_error"):
        assert cli._hint_for(code, "用法：demo"), code


def test_every_contract_error_code_is_documented_with_a_hint() -> None:
    """契约错误码与 CLI 内部错误码都必须能在 `_ERROR_HINTS` 中找到建议。"""
    internal_codes = {
        "invalid_state",
        "workspace_not_configured",
        "file_not_found",
        "unknown_agent",
        "unknown_task",
    }
    assert (CONTRACT_ERROR_CODES | internal_codes) <= set(cli._ERROR_HINTS)
