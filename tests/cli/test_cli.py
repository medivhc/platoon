"""CLI 集成测试：通过真实子进程启动组织、下发任务、查询状态。"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest

import platoon.cli as cli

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

APPROVAL_SPEC = """\
org: cli-approval
roles:
  pm:
    reports_to: null
    budget: 10000
    model: scripted
  dev:
    reports_to: pm
    budget: 10000
    model: scripted
supervision:
  max_rejections: 1
"""

APPROVAL_TURNS = """\
pm:
  - {action: delegate, to: dev, goal: 写代码, acceptance: 能跑}
  - {action: wait}
  - {action: reject, reason: 第一次不接受}
  - {action: wait}
  - {action: reject, reason: 第二次不接受}
  - {action: wait}
dev:
  - {action: deliver, status: success, artifact: login-v1.py}
  - {action: deliver, status: success, artifact: login-v2.py}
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


@pytest.mark.feature("F-CLI-009")
def test_help_lists_run_validate_replay_and_compare(tmp_path: Path) -> None:
    result = _run(["--help"], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert "run" in result.stdout
    assert "validate" in result.stdout
    assert "replay" in result.stdout
    assert "compare" in result.stdout


@pytest.mark.feature("F-CLI-009")
def test_version_prints_the_declared_version(tmp_path: Path) -> None:
    data = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    result = _run(["--version"], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert data["project"]["version"] in result.stdout


@pytest.mark.feature("F-CLI-001")
def test_validate_accepts_a_good_spec(tmp_path: Path) -> None:
    spec = _write(tmp_path / "org.yaml", SPEC)
    result = _run(["validate", str(spec)], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert "cli-demo" in result.stdout


@pytest.mark.feature("F-CLI-001")
def test_validate_reports_invalid_spec_with_exit_code(tmp_path: Path) -> None:
    spec = _write(tmp_path / "bad.yaml", "org: bad\nroles:\n  pm:\n    budget: 10\n")
    result = _run(["validate", str(spec)], cwd=tmp_path)
    assert result.returncode == 2
    assert "invalid_org_spec" in result.stderr


@pytest.mark.feature("F-CLI-003")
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


@pytest.mark.feature("F-CLI-003")
def test_run_announces_when_a_task_needs_human_approval(tmp_path: Path) -> None:
    """等待超时时明确提示审批阻塞与后续动作，而不是只报一个裸 timeout。"""
    spec = _write(tmp_path / "approval.yaml", APPROVAL_SPEC)
    script = _write(tmp_path / "approval-turns.yaml", APPROVAL_TURNS)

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
            "--to",
            "pm",
            "--wait",
            "1",
            "--wait-state",
            "succeeded",
            "--json",
        ],
        cwd=tmp_path,
    )

    assert result.returncode == 3, result.stderr
    assert "timeout" in result.stderr
    assert "approval_required" in result.stderr
    assert "t2" in result.stderr
    assert "approvals" in result.stderr
    assert "takeover t2 continue|deliver|cancel" in result.stderr
    assert "交互式 shell" in result.stderr
    assert "不会保留" in result.stderr
    assert "原因：" in result.stderr
    assert "连续打回" in result.stderr
    task = json.loads(result.stdout)
    assert task["state"] == "running"
    assert task["children"] == ["t2"]


@pytest.mark.feature("F-SUP-003")
def test_approvals_command_emits_waiting_tasks(capsys: pytest.CaptureFixture[str]) -> None:
    """交互式 shell 的 approvals 命令直接列出等待人工接管的任务。"""

    class _StubOrg:
        def approvals(self) -> list[dict[str, Any]]:
            return [
                {
                    "id": "t2",
                    "state": "awaiting_human",
                    "rejections": 3,
                    "reason": "连续打回 3 次（上限 2），最近一次：还是不行",
                }
            ]

    assert cli._dispatch(_StubOrg(), "approvals", as_json=True) is True  # type: ignore[arg-type]
    emitted = json.loads(capsys.readouterr().out)
    assert emitted[0]["reason"].startswith("连续打回 3 次")
    assert emitted[0]["id"] == "t2"


@pytest.mark.feature("F-SUP-003")
def test_approvals_command_prints_takeover_hint(capsys: pytest.CaptureFixture[str]) -> None:
    """人类可读模式下，approvals 输出后追加下一步 takeover 提示。"""

    class _StubOrg:
        def approvals(self) -> list[dict[str, Any]]:
            return [{"id": "t2", "state": "awaiting_human", "reason": "人工介入"}]

    assert cli._dispatch(_StubOrg(), "approvals", as_json=False) is True  # type: ignore[arg-type]
    out = capsys.readouterr().out
    assert "takeover <id> continue|deliver|cancel" in out
    assert "reason" in out


@pytest.mark.feature("F-SUP-003")
def test_approvals_command_says_when_nothing_is_waiting(capsys: pytest.CaptureFixture[str]) -> None:
    class _StubOrg:
        def approvals(self) -> list[dict[str, Any]]:
            return []

    assert cli._dispatch(_StubOrg(), "approvals", as_json=False) is True  # type: ignore[arg-type]
    assert "没有等待人工审批的任务" in capsys.readouterr().out


@pytest.mark.feature("F-CLI-002")
@pytest.mark.feature("F-CLI-004")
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


@pytest.mark.feature("F-CLI-002")
@pytest.mark.feature("F-LIFE-003")
def test_shell_quit_exports_unfinished_tasks_as_cancelled(tmp_path: Path) -> None:
    """quit / EOF 与 stop 一样先停止组织，导出的录制不能留下仍在运行的任务。"""
    spec = _write(tmp_path / "org.yaml", SPEC)
    turns = _write(tmp_path / "turns.yaml", "dev:\n  - {action: wait}\n")
    recording = tmp_path / "quit.json"

    result = _run(
        [
            "run",
            str(spec),
            "--script",
            str(turns),
            "--record-dir",
            str(tmp_path / "recordings"),
            "--export",
            str(recording),
        ],
        cwd=tmp_path,
        input_text="submit --to dev --acceptance 能运行 实现登录\nquit\n",
    )

    assert result.returncode == 0, result.stderr
    data = json.loads(recording.read_text(encoding="utf-8"))
    assert data["tasks"]["t1"]["state"] == "cancelled"
    assert data["tasks"]["t1"]["failure_reason"] == "org_stopped"


@pytest.mark.feature("F-CLI-009")
def test_run_rejects_non_scripted_roles_without_a_provider(tmp_path: Path) -> None:
    spec = _write(tmp_path / "org.yaml", SPEC.replace("model: scripted", "model: gpt-demo"))
    result = _run(["run", str(spec), "--record-dir", str(tmp_path / "recordings")], cwd=tmp_path)
    assert result.returncode == 2
    assert "model_unavailable" in result.stderr
    assert "gpt-demo" in result.stderr


def _exported_run(tmp_path: Path) -> Path:
    """跑一次最小组织闭环并导出录制，返回录制路径。"""
    spec = _write(tmp_path / "org.yaml", SPEC)
    script = _write(tmp_path / "script.yaml", SCRIPT)
    recording = tmp_path / "run.json"
    run = _run(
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
    assert run.returncode == 0, run.stderr
    return recording


@pytest.mark.feature("F-CLI-007")
def test_replay_command_reproduces_an_exported_run(tmp_path: Path) -> None:
    recording = _exported_run(tmp_path)

    replay = _run(["replay", str(recording), "--json"], cwd=tmp_path)
    assert replay.returncode == 0, replay.stderr
    summary = json.loads(replay.stdout)
    assert summary["verified"] is True
    assert summary["org"] == "cli-demo"
    assert summary["tasks"]
    assert {task["state"] for task in summary["tasks"].values()} == {"succeeded"}
    recorded = json.loads(recording.read_text(encoding="utf-8"))
    assert summary["message_count"] == len(recorded["messages"])
    assert summary["task_event_count"] == len(recorded["task_events"])
    assert summary["human_action_count"] == len(recorded["human_actions"])

    selected = _run(["replay", str(recording), "--task", "t1", "--json"], cwd=tmp_path)
    assert selected.returncode == 0, selected.stderr
    assert set(json.loads(selected.stdout)["tasks"]) == {"t1"}


@pytest.mark.feature("F-CLI-007")
def test_replay_command_reports_a_diverged_recording(tmp_path: Path) -> None:
    recording = _exported_run(tmp_path)
    data = json.loads(recording.read_text(encoding="utf-8"))
    data["task_events"].pop()
    tampered = tmp_path / "tampered.json"
    tampered.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    result = _run(["replay", str(tampered)], cwd=tmp_path)
    assert result.returncode == 2
    assert "replay_diverged" in result.stderr
    assert "task_events" in result.stderr


@pytest.mark.feature("F-CLI-007")
def test_replay_command_reports_a_message_divergence(tmp_path: Path) -> None:
    """消息被裁剪或篡改时回放必须报分叉，而不是静默漏掉这层证据。"""
    recording = _exported_run(tmp_path)
    data = json.loads(recording.read_text(encoding="utf-8"))
    data["messages"].pop()
    tampered = tmp_path / "tampered-message.json"
    tampered.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    result = _run(["replay", str(tampered)], cwd=tmp_path)
    assert result.returncode == 2
    assert "replay_diverged" in result.stderr
    assert "messages" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.feature("F-CLI-007")
def test_replay_command_reports_an_invalid_recording(tmp_path: Path) -> None:
    recording = _write(
        tmp_path / "broken.json",
        json.dumps({"version": 1, "messages": [], "task_events": [], "model_calls": []}),
    )
    result = _run(["replay", str(recording)], cwd=tmp_path)
    assert result.returncode == 2
    assert "invalid_recording" in result.stderr


@pytest.mark.feature("F-CLI-007")
def test_replay_command_reports_a_malformed_human_action(tmp_path: Path) -> None:
    recording = _write(
        tmp_path / "broken-action.json",
        json.dumps(
            {
                "version": 1,
                "org": {
                    "org": "broken",
                    "roles": {"pm": {"reports_to": None, "budget": 1000, "model": "scripted"}},
                },
                "messages": [],
                "task_events": [],
                "model_calls": [],
                "human_actions": [
                    {"action": "submit", "payload": {"to": "pm"}, "after_seq": 0},
                ],
            }
        ),
    )
    result = _run(["replay", str(recording)], cwd=tmp_path)
    assert result.returncode == 2
    assert "invalid_recording" in result.stderr
    assert "human_actions" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.feature("F-CLI-007")
def test_replay_command_recovers_after_a_schema_error_is_repaired(tmp_path: Path) -> None:
    """版本缺失是语义损坏而非分叉；修复同一文件后可恢复为正常回放。"""
    recording = _exported_run(tmp_path)
    valid = recording.read_text(encoding="utf-8")
    data = json.loads(valid)
    data.pop("version")
    recording.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    broken = _run(["replay", str(recording)], cwd=tmp_path)
    assert broken.returncode == 2
    assert "invalid_recording" in broken.stderr
    assert "version" in broken.stderr
    assert "Traceback" not in broken.stderr

    recording.write_text(valid, encoding="utf-8")
    repaired = _run(["replay", str(recording), "--json"], cwd=tmp_path)
    assert repaired.returncode == 0, repaired.stderr
    assert json.loads(repaired.stdout)["verified"] is True


@pytest.mark.feature("F-CLI-007")
def test_replay_command_reports_a_malformed_model_call(tmp_path: Path) -> None:
    """模型调用元素字段损坏时指出 model_calls 下标，而不是降级成回放分叉。"""
    recording = _exported_run(tmp_path)
    data = json.loads(recording.read_text(encoding="utf-8"))
    data["model_calls"][0]["observation"] = "not-an-object"
    tampered = tmp_path / "bad-model-call.json"
    tampered.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    result = _run(["replay", str(tampered)], cwd=tmp_path)
    assert result.returncode == 2
    assert "invalid_recording" in result.stderr
    assert "model_calls[0]" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.feature("F-CLI-007")
def test_replay_command_reports_a_human_action_beyond_the_recording(tmp_path: Path) -> None:
    """人类操作 after_seq 越过录制终点时立即报分叉，不等待回放超时。"""
    recording = _exported_run(tmp_path)
    data = json.loads(recording.read_text(encoding="utf-8"))
    data.setdefault("human_actions", []).append({"action": "stop", "payload": {}, "after_seq": 999})
    tampered = tmp_path / "beyond.json"
    tampered.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    result = _run(["replay", str(tampered)], cwd=tmp_path)
    assert result.returncode == 2
    assert "replay_diverged" in result.stderr
    assert "after_seq=999" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.feature("F-CLI-009")
def test_replay_command_reports_an_unknown_task_selection(tmp_path: Path) -> None:
    """--task 指向不存在的任务时返回稳定契约错误，不影响已完成的回放校验。"""
    recording = _exported_run(tmp_path)

    result = _run(["replay", str(recording), "--task", "t404"], cwd=tmp_path)
    assert result.returncode == 2
    assert "unknown_task" in result.stderr
    assert "t404" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.feature("F-CLI-008")
def test_compare_command_reports_no_differences(tmp_path: Path) -> None:
    recording = _exported_run(tmp_path)

    result = _run(["compare", str(recording), "--json"], cwd=tmp_path)

    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary["changed"] is False
    assert summary["differences"] == []
    assert summary["org"] == "cli-demo"
    assert {task["state"] for task in summary["baseline"]["tasks"].values()} == {"succeeded"}
    assert summary["human_actions"] == {"recorded": 1, "applied": 1}


@pytest.mark.feature("F-CLI-008")
def test_compare_command_reports_a_budget_change(tmp_path: Path) -> None:
    recording = _exported_run(tmp_path)
    candidate = _write(
        tmp_path / "candidate.yaml",
        SPEC.replace("    budget: 10000", "    budget: 0", 1),
    )

    result = _run(["compare", str(recording), "--org", str(candidate), "--json"], cwd=tmp_path)

    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary["changed"] is True
    diffs = summary["differences"]
    assert any(
        item["kind"] == "task"
        and item["task"] == "t1"
        and item["field"] == "state"
        and item["baseline"] == "succeeded"
        and item["candidate"] == "failed"
        for item in diffs
    )
    assert any(
        item["kind"] == "budget"
        and item["agent"] == "pm"
        and item["field"] == "limit"
        and item["baseline"] == 10_000
        and item["candidate"] == 0
        for item in diffs
    )

    human = _run(["compare", str(recording), "--org", str(candidate)], cwd=tmp_path)
    assert human.returncode == 0, human.stderr
    assert "差异" in human.stdout
    assert "t1" in human.stdout


@pytest.mark.feature("F-CLI-008")
def test_compare_command_reports_an_invalid_recording(tmp_path: Path) -> None:
    recording = _write(
        tmp_path / "broken.json",
        json.dumps({"version": 1, "messages": [], "task_events": [], "model_calls": []}),
    )

    result = _run(["compare", str(recording)], cwd=tmp_path)

    assert result.returncode == 2
    assert "invalid_recording" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.feature("F-CLI-003")
def test_run_validates_submit_arguments_before_launch(tmp_path: Path) -> None:
    spec = _write(tmp_path / "org.yaml", SPEC)
    result = _run(
        ["run", str(spec), "--record-dir", str(tmp_path / "recordings"), "--submit", "缺少目标角色"],
        cwd=tmp_path,
    )
    assert result.returncode == 2
    assert "--to" in result.stderr
    assert not (tmp_path / "recordings").exists()


@pytest.mark.feature("F-CLI-006")
@pytest.mark.feature("F-CLI-009")
def test_run_interrupt_exports_recording_and_exits_130(tmp_path: Path, monkeypatch) -> None:
    class _FakeOrg:
        spec = type("Spec", (), {"name": "fake"})()

        def __init__(self) -> None:
            self.stopped = False
            self.exported: list[Path] = []

        def stop(self) -> None:
            self.stopped = True

        def export_recording(self, path: Path) -> Path:
            Path(path).write_text("{}", encoding="utf-8")
            self.exported.append(Path(path))
            return Path(path)

    fake = _FakeOrg()

    def _launch(*args: Any, **kwargs: Any) -> _FakeOrg:
        return fake

    def _interrupt(*args: Any, **kwargs: Any) -> int:
        raise KeyboardInterrupt

    monkeypatch.setattr("platoon.api.launch", _launch)
    monkeypatch.setattr(cli, "_repl", _interrupt)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    recording = tmp_path / "interrupted.json"
    spec = _write(tmp_path / "org.yaml", SPEC)

    code = cli.main(
        [
            "run",
            str(spec),
            "--record-dir",
            str(tmp_path / "recordings"),
            "--export",
            str(recording),
        ]
    )

    assert code == 130
    assert fake.stopped is True
    assert recording.exists()


def test_replay_command_reports_an_unsupported_version(tmp_path: Path) -> None:
    recording = _exported_run(tmp_path)
    data = json.loads(recording.read_text(encoding="utf-8"))
    data["version"] = 999
    tampered = tmp_path / "future.json"
    tampered.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    result = _run(["replay", str(tampered)], cwd=tmp_path)
    assert result.returncode == 2
    assert "invalid_recording" in result.stderr
    assert "版本" in result.stderr
    assert "Traceback" not in result.stderr


def test_replay_command_reports_a_missing_required_list(tmp_path: Path) -> None:
    recording = _exported_run(tmp_path)
    data = json.loads(recording.read_text(encoding="utf-8"))
    data.pop("task_events")
    tampered = tmp_path / "missing-list.json"
    tampered.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    result = _run(["replay", str(tampered)], cwd=tmp_path)
    assert result.returncode == 2
    assert "invalid_recording" in result.stderr
    assert "task_events" in result.stderr
    assert "Traceback" not in result.stderr


def test_replay_command_recovers_after_the_recording_is_repaired(tmp_path: Path) -> None:
    recording = _exported_run(tmp_path)
    valid = recording.read_text(encoding="utf-8")

    recording.write_text("{broken", encoding="utf-8")
    broken = _run(["replay", str(recording)], cwd=tmp_path)
    assert broken.returncode == 2
    assert "invalid_recording" in broken.stderr

    recording.write_text(valid, encoding="utf-8")
    repaired = _run(["replay", str(recording), "--json"], cwd=tmp_path)
    assert repaired.returncode == 0, repaired.stderr
    assert json.loads(repaired.stdout)["verified"] is True
