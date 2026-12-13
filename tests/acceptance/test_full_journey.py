"""P27 完整用户旅程：安装 → 创建组织 → 下发 → 审批/返工 → 回放。

用例只执行 ``scripts/journey_e2e.py``，由脚本像真实用户一样运行 ``install.sh``、安装后的
``platoon`` 子进程与回放命令；不 import ``platoon`` 的内部模块，也不使用 e2e harness。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
JOURNEY = REPO / "scripts" / "journey_e2e.py"

pytestmark = pytest.mark.skipif(
    os.name == "nt",
    reason="完整旅程通过 POSIX install.sh 安装；Windows 由 test_windows_scripts.py 覆盖",
)


def test_install_create_org_submit_approve_and_replay(tmp_path: Path) -> None:
    report = tmp_path / "p27-user-journey.md"
    result = subprocess.run(
        [
            sys.executable,
            str(JOURNEY),
            "--venv",
            str(tmp_path / "venv"),
            "--python",
            sys.executable,
            "--report",
            str(report),
            "--json",
        ],
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=300,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(result.stdout)

    assert summary["ok"] is True
    phases = {phase["name"]: phase for phase in summary["phases"]}
    assert set(phases) == {"install", "org", "submit", "approval", "replay"}
    assert all(phase["ok"] for phase in phases.values()), phases

    assert summary["org"]["org"] == "journey"
    assert summary["org"]["roles"] == ["pm", "dev"]
    assert summary["task"]["state"] == "succeeded"
    assert summary["task"]["result"] == {"artifact": "hello-v2"}
    assert summary["task"]["children"] == ["t2"]

    assert summary["approval"]["t2"]["state"] == "succeeded"
    assert summary["approval"]["t2"]["rejections"] == 1
    assert summary["approval"]["t2"]["result"] == {"artifact": "hello-v2"}
    assert summary["approval"]["events"] == [
        "accepted",
        "running",
        "delivered",
        "running",
        "delivered",
        "succeeded",
    ]

    assert summary["replay"]["verified"] is True
    assert summary["replay"]["tasks"]["t1"]["state"] == "succeeded"
    assert summary["replay"]["tasks"]["t2"]["state"] == "succeeded"
    assert summary["replay"]["tasks"]["t2"]["rejections"] == 1
    assert summary["replay"]["approval_subset"] == {
        "verified": True,
        "tasks": ["t2"],
        "rejections": 1,
        "result": {"artifact": "hello-v2"},
    }
    assert summary["replay"]["unknown_task"] == {
        "exit_code": 2,
        "error": "unknown_task",
        "traceback": False,
    }

    text = report.read_text(encoding="utf-8")
    for needle in (
        "安装到干净 venv",
        "创建组织声明并校验",
        "下发任务并等待成功交付",
        "PM 审批：打回、返工并验收通过",
        "确定性回放并核对审批结果",
        "审批子集回放",
        "未知任务回放",
    ):
        assert needle in text
