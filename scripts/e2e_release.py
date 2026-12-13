#!/usr/bin/env python3
"""P11 一键发布验收：录制 → 回放 → 错误路径 → 运行期故障恢复。

用法::

    python scripts/e2e_release.py
    python scripts/e2e_release.py --report docs/acceptance/p11-release-e2e.md
    python scripts/e2e_release.py --skip-runtime --json

脚本只通过真实 CLI 子进程工作，不 import ``platoon`` 的内部模块。默认会把 Markdown 报告写到
``docs/acceptance/p11-release-e2e.md``；``--report`` 可改路径。任何一步失败都会返回 1。
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "demo"
DEFAULT_REPORT = ROOT / "docs" / "acceptance" / "p11-release-e2e.md"
RUNTIME_TEST = (
    "tests/e2e/test_agent.py::test_F_AGENT_001_c_runtime_model_failure_fails_the_task_and_keeps_the_org_alive"
)


@dataclass
class Check:
    section: str
    title: str
    expected: str
    ok: bool
    detail: str


def _env() -> dict[str, str]:
    env = os.environ.copy()
    pythonpath = [str(ROOT / "src"), str(ROOT)]
    if env.get("PYTHONPATH"):
        pythonpath.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(pythonpath)
    return env


def _run(args: list[str], *, cwd: Path, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=cwd,
        env=_env(),
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def _platoon(args: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    return _run([sys.executable, "-m", "platoon", *args], cwd=cwd)


def _detail(result: subprocess.CompletedProcess[str]) -> str:
    parts = []
    if result.stdout.strip():
        parts.append(f"stdout: {result.stdout.strip()}")
    if result.stderr.strip():
        parts.append(f"stderr: {result.stderr.strip()}")
    text = "；".join(parts) or "无输出"
    return text if len(text) <= 240 else text[:237] + "..."


def _check(
    section: str,
    title: str,
    expected: str,
    result: subprocess.CompletedProcess[str],
    *,
    condition: bool,
    expect_code: int = 0,
    detail: str | None = None,
) -> Check:
    ok = result.returncode == expect_code and condition
    return Check(
        section=section,
        title=title,
        expected=expected,
        ok=ok,
        detail=detail if ok and detail else _detail(result),
    )


def _json(result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _task_signature(data: dict[str, Any]) -> dict[str, Any]:
    """只取回放结局字段，忽略耗时等非确定性信息。"""
    fields = ("state", "issuer", "assignee", "result", "failure_reason", "rejections", "children")
    return {
        task_id: {field: snapshot.get(field) for field in fields}
        for task_id, snapshot in data.get("tasks", {}).items()
    }


def _collect(tmp: Path, *, skip_runtime: bool) -> list[Check]:
    checks: list[Check] = []

    validate = _platoon(["validate", str(DEMO / "org.yaml")], cwd=tmp)
    checks.append(
        _check(
            "准备",
            "示例组织声明可校验",
            "退出码 0，输出 org: demo",
            validate,
            condition="org: demo" in validate.stdout and "pm" in validate.stdout,
            detail="org: demo；roles: pm/dev/qa",
        )
    )

    recording = tmp / "run.json"
    run = _platoon(
        [
            "run",
            str(DEMO / "org.yaml"),
            "--script",
            str(DEMO / "turns.yaml"),
            "--record-dir",
            str(tmp / "recordings"),
            "--submit",
            "交付登录功能",
            "--acceptance",
            "可以登录",
            "--to",
            "pm",
            "--wait",
            "10",
            "--wait-state",
            "succeeded",
            "--export",
            str(recording),
            "--json",
        ],
        cwd=tmp,
    )
    task = _json(run)
    checks.append(
        _check(
            "录制",
            "运行示例组织并导出录制",
            "t1 succeeded，result.artifact=release-1，children=[t2, t3]",
            run,
            condition=(
                recording.exists()
                and task.get("state") == "succeeded"
                and task.get("result") == {"artifact": "release-1"}
                and task.get("children") == ["t2", "t3"]
            ),
            detail="t1=succeeded；children=[t2, t3]；artifact=release-1",
        )
    )

    replay = _platoon(["replay", str(recording), "--json"], cwd=tmp)
    replay_data = _json(replay)
    checks.append(
        _check(
            "回放",
            "确定性回放并校验一致性",
            "verified=true，t1 succeeded",
            replay,
            condition=(
                replay_data.get("verified") is True
                and replay_data.get("tasks", {}).get("t1", {}).get("state") == "succeeded"
            ),
            detail=f"verified=true；model_calls={replay_data.get('model_calls')}；t1=succeeded",
        )
    )

    selected = _platoon(["replay", str(recording), "--task", "t1", "--json"], cwd=tmp)
    selected_data = _json(selected)
    checks.append(
        _check(
            "回放",
            "单任务回放过滤",
            "只输出 t1",
            selected,
            condition=set(selected_data.get("tasks", {})) == {"t1"},
            detail="tasks=[t1]",
        )
    )

    committed = _platoon(["replay", str(DEMO / "run.json"), "--json"], cwd=tmp)
    committed_data = _json(committed)
    checks.append(
        _check(
            "回放",
            "回放随包示例录制",
            "verified=true",
            committed,
            condition=committed_data.get("verified") is True,
            detail="verified=true；随包录制无需先运行组织",
        )
    )

    compare = _platoon(["compare", str(recording), "--json"], cwd=tmp)
    compare_data = _json(compare)
    checks.append(
        _check(
            "回放",
            "同配置回放对比无差异",
            "changed=false",
            compare,
            condition=compare_data.get("changed") is False,
            detail="changed=false",
        )
    )

    replay_again = _platoon(["replay", str(recording), "--json"], cwd=tmp)
    again_data = _json(replay_again)
    checks.append(
        _check(
            "回放",
            "重复回放结果稳定",
            "两次回放的 tasks/消息/事件/人类操作完全一致",
            replay_again,
            condition=(
                replay_again.returncode == 0
                and again_data.get("verified") is True
                and _task_signature(again_data) == _task_signature(replay_data)
                and again_data.get("message_count") == replay_data.get("message_count")
                and again_data.get("task_event_count") == replay_data.get("task_event_count")
                and again_data.get("human_action_count") == replay_data.get("human_action_count")
            ),
            detail="两次回放 tasks/messages/events/actions 一致",
        )
    )

    missing_recording = _platoon(["replay", str(tmp / "missing-recording.json")], cwd=tmp)
    checks.append(
        _check(
            "错误恢复",
            "缺失录制文件返回稳定错误",
            "退出码 1，cli_error，无 traceback",
            missing_recording,
            condition=(
                missing_recording.returncode == 1
                and "cli_error" in missing_recording.stderr
                and "Traceback" not in missing_recording.stderr
            ),
            expect_code=1,
            detail="退出码 1；cli_error；无 traceback",
        )
    )

    schema_only = tmp / "schema-only.json"
    schema_only.write_text(json.dumps({"version": 1}), encoding="utf-8")
    schema_replay = _platoon(["replay", str(schema_only)], cwd=tmp)
    checks.append(
        _check(
            "错误恢复",
            "结构缺失录制返回稳定错误",
            "退出码 2，invalid_recording，指出缺少 messages",
            schema_replay,
            condition=(
                schema_replay.returncode == 2
                and "invalid_recording" in schema_replay.stderr
                and "messages" in schema_replay.stderr
                and "Traceback" not in schema_replay.stderr
            ),
            expect_code=2,
            detail="退出码 2；invalid_recording；缺少 messages",
        )
    )

    empty = tmp / "empty.json"
    empty.write_text("", encoding="utf-8")
    empty_replay = _platoon(["replay", str(empty)], cwd=tmp)
    checks.append(
        _check(
            "错误恢复",
            "空录制返回稳定错误",
            "退出码 2，invalid_recording，无 traceback",
            empty_replay,
            condition=(
                empty_replay.returncode == 2
                and "invalid_recording" in empty_replay.stderr
                and "JSON" in empty_replay.stderr
                and "Traceback" not in empty_replay.stderr
            ),
            expect_code=2,
            detail="退出码 2；invalid_recording；不是合法 JSON",
        )
    )

    unknown_task = _platoon(["replay", str(recording), "--task", "t404", "--json"], cwd=tmp)
    checks.append(
        _check(
            "错误恢复",
            "未知任务过滤返回稳定错误",
            "退出码 2，unknown_task，无 traceback",
            unknown_task,
            condition=(
                unknown_task.returncode == 2
                and "unknown_task" in unknown_task.stderr
                and "Traceback" not in unknown_task.stderr
            ),
            expect_code=2,
            detail="退出码 2；unknown_task；无 traceback",
        )
    )

    missing = _platoon(["validate", str(tmp / "missing.yaml")], cwd=tmp)
    checks.append(
        _check(
            "错误恢复",
            "缺失组织声明返回稳定错误",
            "退出码 2，invalid_org_spec，无 traceback",
            missing,
            condition=(
                missing.returncode == 2
                and "invalid_org_spec" in missing.stderr
                and "Traceback" not in missing.stderr
            ),
            expect_code=2,
            detail="退出码 2；invalid_org_spec；无 traceback",
        )
    )

    broken = tmp / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    broken_replay = _platoon(["replay", str(broken)], cwd=tmp)
    checks.append(
        _check(
            "错误恢复",
            "损坏录制返回稳定错误",
            "退出码 2，invalid_recording，无 traceback",
            broken_replay,
            condition=(
                broken_replay.returncode == 2
                and "invalid_recording" in broken_replay.stderr
                and "Traceback" not in broken_replay.stderr
            ),
            expect_code=2,
            detail="退出码 2；invalid_recording；无 traceback",
        )
    )

    data = json.loads(recording.read_text(encoding="utf-8"))
    data["task_events"].pop()
    tampered = tmp / "tampered.json"
    tampered.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    diverged = _platoon(["replay", str(tampered)], cwd=tmp)
    checks.append(
        _check(
            "错误恢复",
            "分叉录制定位到 task_events",
            "退出码 2，replay_diverged",
            diverged,
            condition=(
                diverged.returncode == 2
                and "replay_diverged" in diverged.stderr
                and "task_events" in diverged.stderr
            ),
            expect_code=2,
            detail="退出码 2；replay_diverged；task_events",
        )
    )

    if not skip_runtime:
        runtime = _run([sys.executable, "-m", "pytest", RUNTIME_TEST, "-q"], cwd=ROOT, timeout=180)
        checks.append(
            _check(
                "运行期恢复",
                "模型运行期故障不拖垮组织",
                "目标用例通过",
                runtime,
                condition=runtime.returncode == 0 and "1 passed" in runtime.stdout,
                detail="1 passed",
            )
        )

    return checks


def _git(*args: str) -> str:
    result = _run(["git", *args], cwd=ROOT, timeout=30)
    return result.stdout.strip() if result.returncode == 0 else "unknown"


_TMP_RE = re.compile(r"/tmp/platoon-p11-(?:e2e|wheel)-[A-Za-z0-9_]+")


def _sanitize(text: str) -> str:
    return _TMP_RE.sub("<tmp>", text).replace(str(ROOT), ".")


def _escape(text: str) -> str:
    return _sanitize(text).replace("|", "\\|").replace("\n", " ")


def _render(checks: list[Check], *, started: float) -> str:
    passed = sum(1 for check in checks if check.ok)
    failed = len(checks) - passed
    status = "通过" if failed == 0 else "失败"
    now = datetime.now(UTC).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    branch = _git("rev-parse", "--abbrev-ref", "HEAD")
    commit = _git("rev-parse", "--short", "HEAD")

    lines = [
        "# P11 发布端到端验收报告",
        "",
        f"> 生成时间：{now}",
        f"> 分支 / 提交：`{branch}` / `{commit}`",
        f"> 环境：Python {platform.python_version()}，{platform.system()} {platform.release()}",
        "> 命令：`python scripts/e2e_release.py`",
        f"> 结论：**{status}**（{passed}/{len(checks)}）",
        "",
        "## 检查明细",
        "",
        "| # | 工作包 | 检查 | 期望 | 实际 | 结果 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for index, check in enumerate(checks, 1):
        outcome = "通过" if check.ok else "失败"
        lines.append(
            f"| {index} | {_escape(check.section)} | {_escape(check.title)} | "
            f"{_escape(check.expected)} | {_escape(check.detail)} | {outcome} |"
        )

    lines.extend(
        [
            "",
            "## 汇总",
            "",
            f"- 检查项：{len(checks)}",
            f"- 通过：{passed}",
            f"- 失败：{failed}",
            f"- 耗时：{time.monotonic() - started:.1f}s",
            "",
            "多 Python 版本证据见 [`p11-python-matrix.md`](p11-python-matrix.md)。",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P11 一键发布验收")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT, help="Markdown 报告路径")
    parser.add_argument("--skip-runtime", action="store_true", help="跳过运行期故障 pytest 用例")
    parser.add_argument("--json", action="store_true", help="向 stdout 输出 JSON 摘要")
    args = parser.parse_args(argv)

    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="platoon-p11-e2e-") as tmp:
        checks = _collect(Path(tmp), skip_runtime=args.skip_runtime)

    report = args.report
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(_render(checks, started=started), encoding="utf-8")

    passed = sum(1 for check in checks if check.ok)
    summary = {
        "ok": passed == len(checks),
        "total": len(checks),
        "passed": passed,
        "failed": len(checks) - passed,
        "report": str(report),
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(f"验收报告：{report}")
        print(f"结果：{passed}/{len(checks)} 通过")
        for check in checks:
            if not check.ok:
                print(f"FAIL {check.section} / {check.title}: {check.detail}", file=sys.stderr)
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
