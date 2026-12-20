"""F-BUDGET-003 任务优先级的 CLI 与 HTTP 入口。

e2e 用例验证调度语义；这里用真实子进程确认 `platoon run`、交互 shell 的 submit 以及
HTTP `/tasks` `/webhook` 都会把可选的 priority / deadline 透传到任务快照并拒绝非法值。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.support import load_json, run_cli, write_text
from tests.support.http import request_json, serve_org

pytestmark = [pytest.mark.feature("F-BUDGET-003"), pytest.mark.later]

SPEC = """\
org: priority-entry
roles:
  pm:
    reports_to: null
    budget: 10000
    model: scripted
"""

SCRIPT = """\
pm:
  - {action: wait}
  - {action: wait}
"""


def test_F_BUDGET_003_cli_run_passes_priority_and_deadline(tmp_path: Path) -> None:
    spec = write_text(tmp_path / "org.yaml", SPEC)
    script = write_text(tmp_path / "script.yaml", SCRIPT)
    recording = tmp_path / "run.json"
    result = run_cli(
        [
            "run",
            str(spec),
            "--script",
            str(script),
            "--record-dir",
            str(tmp_path / "recordings"),
            "--submit",
            "高优任务",
            "--acceptance",
            "验收",
            "--to",
            "pm",
            "--priority",
            "5",
            "--deadline",
            "2026-12-22T08:00:00Z",
            "--wait",
            "0",
            "--export",
            str(recording),
            "--json",
        ],
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    task = json.loads(result.stdout)
    assert task["priority"] == 5
    assert task["deadline"] == "2026-12-22T08:00:00Z"

    data = load_json(recording)
    assert data["tasks"]["t1"]["priority"] == 5
    assert data["tasks"]["t1"]["deadline"] == "2026-12-22T08:00:00Z"
    submit = next(item for item in data["human_actions"] if item["action"] == "submit")
    assert submit["payload"]["priority"] == 5
    assert submit["payload"]["deadline"] == "2026-12-22T08:00:00Z"


def test_F_BUDGET_003_cli_run_rejects_bad_priority_or_deadline_before_launch(tmp_path: Path) -> None:
    spec = write_text(tmp_path / "org.yaml", SPEC)
    for flag, value, fragment in (
        ("--priority", "high", "整数"),
        ("--deadline", "not-a-date", "ISO 8601"),
    ):
        record_dir = tmp_path / f"bad-{flag.removeprefix('--')}"
        result = run_cli(
            [
                "run",
                str(spec),
                "--record-dir",
                str(record_dir),
                "--submit",
                "坏任务",
                "--to",
                "pm",
                flag,
                value,
            ],
            cwd=tmp_path,
        )
        assert result.returncode == 2
        assert fragment in result.stderr
        assert not record_dir.exists(), "参数非法时不应先创建录制目录"


def test_F_BUDGET_003_shell_submit_passes_priority_and_deadline(tmp_path: Path) -> None:
    spec = write_text(tmp_path / "org.yaml", SPEC)
    recording = tmp_path / "shell.json"
    result = run_cli(
        [
            "run",
            str(spec),
            "--record-dir",
            str(tmp_path / "recordings"),
            "--export",
            str(recording),
            "--json",
        ],
        cwd=tmp_path,
        input_text=(
            "submit --to pm --acceptance 验收 --priority 8 "
            "--deadline 2026-12-22T08:00:00+08:00 高优任务\nquit\n"
        ),
    )
    assert result.returncode == 0, result.stderr
    data = load_json(recording)
    assert data["tasks"]["t1"]["priority"] == 8
    assert data["tasks"]["t1"]["deadline"] == "2026-12-22T08:00:00+08:00"
    submit = next(item for item in data["human_actions"] if item["action"] == "submit")
    assert submit["payload"]["priority"] == 8
    assert submit["payload"]["deadline"] == "2026-12-22T08:00:00+08:00"


def test_F_BUDGET_003_http_tasks_and_webhook_expose_and_validate_schedule(tmp_path: Path) -> None:
    spec = write_text(tmp_path / "org.yaml", SPEC)
    script = write_text(tmp_path / "script.yaml", SCRIPT)
    server = serve_org(
        cwd=tmp_path,
        spec_path=spec,
        script_path=script,
        record_dir=tmp_path / "recordings",
    )
    url = next(server)
    try:
        status, body = request_json(
            f"{url}/tasks",
            method="POST",
            payload={
                "goal": "高优任务",
                "to": "pm",
                "priority": 3,
                "deadline": "2026-12-22T00:00:00Z",
            },
        )
        assert status == 202, body
        assert body["priority"] == 3
        assert body["deadline"] == "2026-12-22T00:00:00Z"
        status, detail = request_json(f"{url}/tasks/{body['task']}")
        assert status == 200
        assert detail["priority"] == 3
        assert detail["deadline"] == "2026-12-22T00:00:00Z"

        status, webhook = request_json(
            f"{url}/webhook",
            method="POST",
            payload={"goal": "默认任务", "to": "pm"},
        )
        assert status == 202, webhook
        assert webhook["priority"] == 0
        assert webhook["deadline"] is None

        for bad in (
            {"goal": "坏任务", "to": "pm", "priority": "high"},
            {"goal": "坏任务", "to": "pm", "deadline": "not-a-date"},
        ):
            status, error = request_json(f"{url}/tasks", method="POST", payload=bad)
            assert status == 400, error
            assert error["error"] == "invalid_request"
    finally:
        server.close()


def test_F_BUDGET_003_http_rejects_direct_unsupported_schedule_types(tmp_path: Path) -> None:
    """HTTP JSON 里 bool / 浮点优先级也被拒绝，而不是被 Python 真值悄悄当成 0/1。"""
    spec = write_text(tmp_path / "org.yaml", SPEC)
    script = write_text(tmp_path / "script.yaml", SCRIPT)
    server = serve_org(
        cwd=tmp_path,
        spec_path=spec,
        script_path=script,
        record_dir=tmp_path / "recordings",
    )
    url = next(server)
    try:
        payloads: list[dict[str, Any]] = [
            {"goal": "坏任务", "to": "pm", "priority": True},
            {"goal": "坏任务", "to": "pm", "priority": 1.5},
            {"goal": "坏任务", "to": "pm", "deadline": 123},
        ]
        for payload in payloads:
            status, error = request_json(f"{url}/tasks", method="POST", payload=payload)
            assert status == 400, error
            assert error["error"] == "invalid_request"
    finally:
        server.close()
