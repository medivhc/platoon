"""CLI 功能点用例：F-CLI-001 ～ F-CLI-009。

这些用例把 CLI 对外承诺（校验、shell 查询、人工操作、导出/读取录制、稳定退出码）
固定下来；底层组织行为仍由 e2e 用例覆盖，这里只验证 CLI 的薄封装与输出契约。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import platoon.cli as cli
from tests.support import run_cli as _run
from tests.support import write_text as _write

SPEC = """\
org: cli-feature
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


class FakeOrg:
    """只实现 CLI dispatch 会调用的接口，用来固定命令到 API 的映射。"""

    def __init__(self, tmp_path: Path) -> None:
        self.tmp_path = tmp_path
        self.calls: list[tuple[Any, ...]] = []
        # P4 之后 dispatch 会以成员身份调用 API；这里固定默认为 human。
        self.membership = SimpleNamespace(default_actor="human")

    def agents(self) -> list[dict[str, Any]]:
        return [{"role": "pm", "state": "active"}]

    def tree(self) -> dict[str, Any]:
        return {"pm": {"reports_to": None, "state": "active", "children": ["dev"]}}

    def tasks_snapshot(self) -> dict[str, Any]:
        return {"t1": {"id": "t1", "state": "succeeded"}}

    def task(self, task_id: str) -> dict[str, Any]:
        return {"id": task_id, "state": "succeeded"}

    def submit(
        self,
        goal: str,
        acceptance: str,
        to: str,
        *,
        actor: str | None = None,
        priority: int = 0,
        deadline: str | None = None,
    ) -> str:
        self.calls.append(("submit", goal, acceptance, to))
        return "t1"

    def cancel(self, task_id: str, *, actor: str | None = None) -> None:
        self.calls.append(("cancel", task_id))

    def takeover(self, task_id: str, decision: str, payload: Any, *, actor: str | None = None) -> None:
        self.calls.append(("takeover", task_id, decision, payload))

    def publish(self, channel: str, payload: Any, *, actor: str | None = None) -> None:
        self.calls.append(("publish", channel, payload))

    def received(self, agent: str) -> list[dict[str, Any]]:
        return [{"channel": "org/eng", "payload": "hi", "agent": agent}]

    def experiences(self, agent: str | None = None) -> list[dict[str, Any]]:
        return [
            {
                "id": "e1",
                "agent": agent or "pm",
                "task": "t1",
                "kind": "failure",
                "goal": "实现登录接口",
                "acceptance": "单测通过",
                "reason": "缺少错误处理",
                "summary": "任务 t1 失败（缺少错误处理）：实现登录接口",
            }
        ]

    def evolutions(self, agent: str | None = None) -> list[dict[str, Any]]:
        return [
            {
                "id": "p1",
                "agent": agent or "pm",
                "version": 1,
                "field": "duty",
                "content": "先写测试再实现",
                "rationale": None,
                "evidence": ["e1"],
                "status": "proposed",
            }
        ]

    def kb_get(self, key: str) -> str:
        return f"value:{key}"

    def budget(self, agent: str | None = None) -> dict[str, Any]:
        return {"agent": agent, "limit": 10000, "used": 0}

    def usage(self, agent: str | None = None) -> dict[str, Any]:
        return {"agent": agent, "limit": 10000, "used": 0, "calls": 0}

    def supervisor(self) -> dict[str, Any]:
        return {"state": "normal"}

    def stop(self) -> None:
        self.calls.append(("stop",))

    def violations(self, agent: str) -> int:
        return 0

    def export_recording(self, path: Path) -> Path:
        target = Path(path)
        target.write_text(
            json.dumps(
                {"version": 1, "messages": [], "task_events": [], "model_calls": []},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return target


def _dispatch(org: FakeOrg, line: str) -> None:
    assert cli._dispatch(org, line, as_json=True) is True


@pytest.mark.feature("F-CLI-001")
def test_validate_json_outputs_the_same_summary(tmp_path: Path) -> None:
    spec = _write(tmp_path / "org.yaml", SPEC)

    result = _run(["validate", str(spec), "--json"], cwd=tmp_path)

    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary["org"] == "cli-feature"
    assert summary["roles"] == ["pm", "dev"]
    assert summary["knowledge"] == []
    assert summary["workspace"] is None


@pytest.mark.feature("F-CLI-002")
def test_shell_stop_exits_cleanly(tmp_path: Path) -> None:
    org = FakeOrg(tmp_path)

    assert cli._dispatch(org, "stop", as_json=True) is False
    assert org.calls == [("stop",)]


@pytest.mark.feature("F-CLI-004")
def test_shell_queries_emit_machine_readable_state(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    org = FakeOrg(tmp_path)

    cases = {
        "agents": [{"role": "pm", "state": "active"}],
        "tree": {"pm": {"reports_to": None, "state": "active", "children": ["dev"]}},
        "tasks": {"t1": {"id": "t1", "state": "succeeded"}},
        "task t1": {"id": "t1", "state": "succeeded"},
        "budget": {"agent": None, "limit": 10000, "used": 0},
        "budget pm": {"agent": "pm", "limit": 10000, "used": 0},
        "usage": {"agent": None, "limit": 10000, "used": 0, "calls": 0},
        "usage pm": {"agent": "pm", "limit": 10000, "used": 0, "calls": 0},
        "supervisor": {"state": "normal"},
        "violations pm": {"agent": "pm", "violations": 0},
        "kb policy/code-style": "value:policy/code-style",
        "received pm": [{"channel": "org/eng", "payload": "hi", "agent": "pm"}],
        "experiences pm": [
            {
                "id": "e1",
                "agent": "pm",
                "task": "t1",
                "kind": "failure",
                "goal": "实现登录接口",
                "acceptance": "单测通过",
                "reason": "缺少错误处理",
                "summary": "任务 t1 失败（缺少错误处理）：实现登录接口",
            }
        ],
    }
    for line, expected in cases.items():
        _dispatch(org, line)
        assert json.loads(capsys.readouterr().out) == expected


@pytest.mark.feature("F-EVO-001")
def test_shell_experiences_query_delegates_to_the_api(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    org = FakeOrg(tmp_path)

    _dispatch(org, "experiences dev")
    [entry] = json.loads(capsys.readouterr().out)
    assert entry["agent"] == "dev"
    assert entry["task"] == "t1"
    assert entry["kind"] == "failure"

    assert cli._dispatch(org, "experiences", as_json=True) is True
    captured = capsys.readouterr()
    assert "cli_error" in captured.err
    assert "experiences <agent>" in captured.err
    assert cli._dispatch(org, "agents", as_json=True) is True
    assert json.loads(capsys.readouterr().out) == [{"role": "pm", "state": "active"}]


@pytest.mark.feature("F-EVO-002")
def test_F_EVO_002_h_shell_evolutions_query_delegates_to_the_api(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    org = FakeOrg(tmp_path)

    _dispatch(org, "evolutions dev")
    [proposal] = json.loads(capsys.readouterr().out)
    assert proposal["agent"] == "dev"
    assert proposal["id"] == "p1"
    assert proposal["version"] == 1
    assert proposal["field"] == "duty"
    assert proposal["status"] == "proposed"

    assert cli._dispatch(org, "evolutions", as_json=True) is True
    captured = capsys.readouterr()
    assert "cli_error" in captured.err
    assert "evolutions <agent>" in captured.err
    assert cli._dispatch(org, "agents", as_json=True) is True
    assert json.loads(capsys.readouterr().out) == [{"role": "pm", "state": "active"}]


@pytest.mark.feature("F-CLI-005")
def test_shell_human_actions_delegate_to_the_api(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    org = FakeOrg(tmp_path)

    _dispatch(org, "submit --to pm --acceptance 可以登录 交付登录功能")
    assert json.loads(capsys.readouterr().out) == {"task": "t1", "id": "t1", "state": "succeeded"}

    _dispatch(org, "cancel t9")
    assert json.loads(capsys.readouterr().out) == {"cancelled": "t9"}

    _dispatch(org, 'takeover t1 deliver \'{"artifact": "manual"}\'')
    assert json.loads(capsys.readouterr().out) == {"id": "t1", "state": "succeeded"}

    _dispatch(org, "publish org/eng hello")
    assert json.loads(capsys.readouterr().out) == {"published": "org/eng"}

    assert org.calls == [
        ("submit", "交付登录功能", "可以登录", "pm"),
        ("cancel", "t9"),
        ("takeover", "t1", "deliver", {"artifact": "manual"}),
        ("publish", "org/eng", "hello"),
    ]


@pytest.mark.feature("F-CLI-005")
def test_shell_reports_a_rejected_action_without_exiting(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    org = FakeOrg(tmp_path)

    assert cli._dispatch(org, "cancel", as_json=True) is True
    captured = capsys.readouterr()
    assert "cli_error" in captured.err
    assert "用法" in captured.err

    assert cli._dispatch(org, "agents", as_json=True) is True
    assert json.loads(capsys.readouterr().out) == [{"role": "pm", "state": "active"}]


@pytest.mark.feature("F-CLI-006")
def test_shell_exports_and_reads_a_recording(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    org = FakeOrg(tmp_path)
    recording = tmp_path / "shell.json"

    _dispatch(org, f"export {recording}")
    assert "recording:" in capsys.readouterr().err

    _dispatch(org, f"recording {recording}")
    data = json.loads(capsys.readouterr().out)
    assert data["version"] == 1
    assert data["messages"] == []


@pytest.mark.feature("F-CLI-003")
def test_run_wait_timeout_exits_3_and_still_exports(tmp_path: Path) -> None:
    spec = _write(tmp_path / "org.yaml", SPEC)
    script = _write(tmp_path / "script.yaml", "pm:\n  - {action: wait}\n")
    recording = tmp_path / "timeout.json"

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
            "--export",
            str(recording),
            "--json",
        ],
        cwd=tmp_path,
    )

    assert result.returncode == 3
    assert "timeout" in result.stderr
    assert json.loads(result.stdout)["state"] in {"accepted", "running"}
    assert recording.exists()


@pytest.mark.feature("F-CLI-009")
def test_missing_recording_is_a_local_io_error(tmp_path: Path) -> None:
    result = _run(["replay", str(tmp_path / "missing.json")], cwd=tmp_path)

    assert result.returncode == 1
    assert "cli_error" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.feature("F-CLI-009")
def test_invalid_script_is_a_local_error(tmp_path: Path) -> None:
    spec = _write(tmp_path / "org.yaml", SPEC)
    script = _write(tmp_path / "script.yaml", "pm:\n  - {action: not-an-action}\n")

    result = _run(
        ["run", str(spec), "--script", str(script), "--record-dir", str(tmp_path / "recordings")],
        cwd=tmp_path,
    )

    assert result.returncode == 1
    assert "cli_error" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.feature("F-MEMBER-001")
def test_dispatch_tolerates_an_org_without_membership(capsys: pytest.CaptureFixture[str]) -> None:
    """Shell dispatch 不能假设 org 一定有 membership；旧 stub / 合并分支仍可用。"""

    class _StubOrg:
        def agents(self) -> list[dict[str, Any]]:
            return [{"role": "pm"}]

    assert cli._dispatch(_StubOrg(), "agents", as_json=True) is True  # type: ignore[arg-type]
    assert '"role": "pm"' in capsys.readouterr().out
