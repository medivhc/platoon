"""用户视角验收：启动 → 发送 → 取消 → 回放 → 错误路径 → 清理。

这些用例不 import ``platoon`` 的内部模块，而是像用户一样执行 README 里的单命令脚本或
``python -m platoon``。它们是发布前的最后一道产品闸门，和按功能点拆分的 ``tests/e2e`` 互补。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "scripts"
DEMO = REPO / "examples" / "demo"

CANCEL_ORG = """\
org: acceptance-cancel
roles:
  dev:
    reports_to: null
    budget: 10000
    model: scripted
"""

CANCEL_TURNS = """\
dev:
  - {action: wait}
"""

pytestmark = pytest.mark.skipif(
    os.name == "nt",
    reason="这些用例执行 POSIX shell 单命令脚本；Windows 路径由 test_windows_scripts.py 覆盖",
)


def _run(
    cmd: list[str],
    *,
    cwd: Path = REPO,
    input_text: str | None = None,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    pythonpath = [str(REPO / "src"), str(REPO)]
    if env.get("PYTHONPATH"):
        pythonpath.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(pythonpath)
    # 让脚本使用当前测试解释器，避免用户机器上 .venv 与 CI 解释器不一致。
    env.setdefault("PLATOON_PYTHON", sys.executable)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        input=input_text,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_five_minute_demo_runs_and_replays(tmp_path: Path) -> None:
    """README 的第一条命令：跑示例组织、导出录制、立即确定性回放。"""
    out = tmp_path / "demo"

    result = _run([str(SCRIPTS / "demo.sh")], extra_env={"PLATOON_DEMO_OUT": str(out)})

    assert result.returncode == 0, result.stderr
    assert "succeeded" in result.stdout
    assert "verified: true" in result.stdout

    recording = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert recording["human_actions"][0]["action"] == "submit"
    assert recording["model_calls"]
    assert recording["tasks"]["t1"]["state"] == "succeeded"
    assert recording["tasks"]["t1"]["children"] == ["t2", "t3"]


def test_user_can_launch_send_cancel_and_replay(tmp_path: Path) -> None:
    """真实用户路径：启动组织 → 下发任务 → 取消 → 导出 → 回放取消结果。"""
    org = _write(tmp_path / "org.yaml", CANCEL_ORG)
    turns = _write(tmp_path / "turns.yaml", CANCEL_TURNS)
    recording = tmp_path / "cancelled.json"

    commands = f"submit --to dev --acceptance 能运行 实现登录\ncancel t1\nexport {recording}\nquit\n"
    started = _run(
        [
            str(SCRIPTS / "launch.sh"),
            str(org),
            "--script",
            str(turns),
            "--record-dir",
            str(tmp_path / "recordings"),
            "--json",
        ],
        input_text=commands,
    )

    assert started.returncode == 0, started.stderr
    assert '"task": "t1"' in started.stdout
    assert '"cancelled": "t1"' in started.stdout
    assert recording.exists(), started.stderr

    replay = _run([sys.executable, "-m", "platoon", "replay", str(recording), "--json"])

    assert replay.returncode == 0, replay.stderr
    summary = json.loads(replay.stdout)
    assert summary["verified"] is True
    assert summary["tasks"]["t1"]["state"] == "cancelled"


def test_committed_demo_recording_replays_without_the_original_run() -> None:
    """示例录制随发布包一起提供，用户不需要先跑一遍组织就能回放。"""
    recording = DEMO / "run.json"

    result = _run([sys.executable, "-m", "platoon", "replay", str(recording), "--json"])

    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary["verified"] is True
    assert summary["tasks"]["t1"]["state"] == "succeeded"
    assert summary["tasks"]["t1"]["result"] == {"artifact": "release-1"}
    assert len(summary["tasks"]["t1"]["children"]) == 2


def test_user_gets_actionable_errors_without_traceback(tmp_path: Path) -> None:
    """错误路径：声明错误、录制损坏都以稳定错误码退出，不把 traceback 甩给用户。"""
    missing = _run(
        [
            str(SCRIPTS / "launch.sh"),
            str(tmp_path / "missing.yaml"),
            "--record-dir",
            str(tmp_path / "recordings"),
        ]
    )
    assert missing.returncode == 2
    assert "invalid_org_spec" in missing.stderr
    assert "Traceback" not in missing.stderr

    bad_spec = _write(tmp_path / "bad.yaml", "org: bad\nroles:\n  pm:\n    budget: 10\n")
    validate = _run([sys.executable, "-m", "platoon", "validate", str(bad_spec)])
    assert validate.returncode == 2
    assert "invalid_org_spec" in validate.stderr
    assert "Traceback" not in validate.stderr

    broken = _write(tmp_path / "broken.json", "{not json")
    replay = _run([sys.executable, "-m", "platoon", "replay", str(broken)])
    assert replay.returncode == 2
    assert "invalid_recording" in replay.stderr
    assert "Traceback" not in replay.stderr


def test_clean_removes_generated_artifacts_without_touching_venv(tmp_path: Path) -> None:
    """clean 默认清掉录制与缓存，保留 .venv；--all 才连虚拟环境一起删。"""
    root = tmp_path / "repo"
    _write(root / "recordings" / "demo" / "run.json", "{}")
    _write(root / "dist" / "platoon.whl", "")
    _write(root / "src" / "platoon" / "__pycache__" / "x.pyc", "")
    (root / ".venv" / "bin").mkdir(parents=True)
    _write(root / ".venv" / "bin" / "python", "")

    cleaned = _run([str(SCRIPTS / "clean.sh")], extra_env={"PLATOON_ROOT": str(root)})

    assert cleaned.returncode == 0, cleaned.stderr
    assert not (root / "recordings").exists()
    assert not (root / "dist").exists()
    assert not (root / "src" / "platoon" / "__pycache__").exists()
    assert (root / ".venv" / "bin" / "python").exists()

    all_cleaned = _run([str(SCRIPTS / "clean.sh"), "--all"], extra_env={"PLATOON_ROOT": str(root)})

    assert all_cleaned.returncode == 0, all_cleaned.stderr
    assert not (root / ".venv").exists()
