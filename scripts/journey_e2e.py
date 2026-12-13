#!/usr/bin/env python3
"""P27 用户旅程 e2e：安装 → 创建组织 → 下发任务 → 审批/返工 → 回放。

脚本像真实用户一样工作，不 import ``platoon`` 的内部模块：

1. 在临时目录执行仓库根目录的 ``install.sh``，得到安装后的 ``platoon``；
2. 用户自己写一份组织声明与 scripted 回合脚本，并用 ``platoon validate`` 校验；
3. 用 ``platoon run --submit ... --export ...`` 下发目标；
4. 从录制中核对 PM 对 dev 交付的「打回 → 返工 → 验收通过」审批闭环；
5. 用安装后的 ``platoon replay`` 回放同一份录制，确认 ``verified=true``。

默认把 Markdown 报告写到 ``docs/acceptance/p27-user-journey.md``；``--report`` 可改路径。
任何一步失败都会返回 1，并尽可能把失败阶段写进报告。

用法::

    python scripts/journey_e2e.py
    python scripts/journey_e2e.py --report docs/acceptance/p27-user-journey.md
    python scripts/journey_e2e.py --platoon .venv/bin/platoon --json
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
INSTALL = ROOT / "install.sh"
DEFAULT_REPORT = ROOT / "docs" / "acceptance" / "p27-user-journey.md"

ORG_YAML = """\
org: journey
roles:
  pm:
    reports_to: null
    budget: 1000
    model: scripted
  dev:
    reports_to: pm
    budget: 1000
    model: scripted
supervision:
  max_rejections: 2
"""

TURNS_YAML = """\
pm:
  - {action: delegate, to: dev, goal: 实现 hello 功能, acceptance: 文件内容为 hello}
  - {action: wait}
  - {action: reject, reason: 第一次交付缺少验收说明}
  - {action: wait}
  - {action: accept}
  - {action: deliver, status: success, artifact: hello-v2}
dev:
  - {action: report, progress: 第一次实现完成}
  - {action: deliver, status: success, artifact: hello-v1}
  - {action: deliver, status: success, artifact: hello-v2}
"""

GOAL = "交付 hello 功能"
ACCEPTANCE = "文件内容为 hello"
EXPECTED_ARTIFACT = "hello-v2"


@dataclass
class Phase:
    name: str
    title: str
    ok: bool
    detail: str
    duration_s: float


def _clean_env() -> dict[str, str]:
    """去掉测试进程的 PYTHONPATH，确保用的是安装后的包。"""
    env = os.environ.copy()
    for name in ("PYTHONPATH", "PYTHONHOME"):
        env.pop(name, None)
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return env


def _run(
    args: list[str], *, cwd: Path, env: dict[str, str], timeout: float
) -> subprocess.CompletedProcess[str]:
    """执行子进程；超时或入口不存在时返回可诊断的失败结果，而不是抛 traceback。

    验收脚本本身也要能“失败得可读”：安装失败或 ``--platoon`` 指向不存在的文件时，
    仍应完成报告并返回 1，而不是把 FileNotFoundError 抛给用户。
    """
    try:
        return subprocess.run(
            args,
            cwd=cwd,
            env=env,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout or ""
        stderr = exc.stderr or ""
        if isinstance(stdout, bytes):
            stdout = stdout.decode(errors="replace")
        if isinstance(stderr, bytes):
            stderr = stderr.decode(errors="replace")
        return subprocess.CompletedProcess(args, 124, stdout, f"{stderr}\ntimeout after {timeout}s")
    except OSError as exc:
        return subprocess.CompletedProcess(args, 127, "", f"{type(exc).__name__}: {exc}")


def _output(result: subprocess.CompletedProcess[str]) -> str:
    parts = []
    if result.stdout.strip():
        parts.append(f"stdout:\n{result.stdout.strip()}")
    if result.stderr.strip():
        parts.append(f"stderr:\n{result.stderr.strip()}")
    return "\n".join(parts) or "无输出"


def _last_json(text: str) -> dict[str, Any]:
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        value = None
    if isinstance(value, dict):
        return value
    for line in reversed([line for line in text.splitlines() if line.strip()]):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise ValueError(f"没有找到 JSON 输出：{text!r}")


def _venv_bin(venv: Path, name: str) -> Path:
    directory = "Scripts" if os.name == "nt" else "bin"
    suffix = ".exe" if os.name == "nt" else ""
    return venv / directory / f"{name}{suffix}"


def _install(
    venv: Path, python: Path, *, env: dict[str, str], timeout: float
) -> tuple[Phase, Path, dict[str, Any]]:
    started = time.monotonic()
    result = _run(
        [str(INSTALL), "--venv", str(venv), "--python", str(python), "--json"],
        cwd=ROOT,
        env=env,
        timeout=timeout,
    )
    platoon = _venv_bin(venv, "platoon")
    venv_python = _venv_bin(venv, "python")
    try:
        summary = _last_json(result.stdout)
    except ValueError:
        summary = {}
    ok = result.returncode == 0 and summary.get("ok") is True and platoon.is_file() and venv_python.is_file()
    detail = (
        f"platoon={platoon.name}；版本={summary.get('version', '?')}；"
        f"安装后 smoke={'通过' if summary.get('ok') else '失败'}"
        if ok
        else _output(result)
    )
    return (
        Phase("install", "安装到干净 venv 并跑安装后 smoke", ok, detail, time.monotonic() - started),
        platoon,
        summary,
    )


def _create_org(
    work: Path, platoon: Path, *, env: dict[str, str], timeout: float
) -> tuple[Phase, dict[str, Any], Path, Path]:
    started = time.monotonic()
    org = work / "org.yaml"
    turns = work / "turns.yaml"
    org.write_text(ORG_YAML, encoding="utf-8")
    turns.write_text(TURNS_YAML, encoding="utf-8")
    result = _run([str(platoon), "validate", str(org), "--json"], cwd=work, env=env, timeout=timeout)
    try:
        summary = _last_json(result.stdout)
    except ValueError:
        summary = {}
    ok = result.returncode == 0 and summary.get("org") == "journey" and summary.get("roles") == ["pm", "dev"]
    detail = f"org=journey；roles=pm/dev；声明={org.name}" if ok else _output(result)
    return Phase("org", "创建组织声明并校验", ok, detail, time.monotonic() - started), summary, org, turns


def _run_journey(
    work: Path,
    platoon: Path,
    org: Path,
    turns: Path,
    *,
    env: dict[str, str],
    timeout: float,
) -> tuple[Phase, dict[str, Any], Path]:
    started = time.monotonic()
    recording = work / "journey.json"
    result = _run(
        [
            str(platoon),
            "run",
            str(org),
            "--script",
            str(turns),
            "--record-dir",
            str(work / "recordings"),
            "--submit",
            GOAL,
            "--acceptance",
            ACCEPTANCE,
            "--to",
            "pm",
            "--wait",
            "30",
            "--wait-state",
            "succeeded",
            "--export",
            str(recording),
            "--json",
        ],
        cwd=work,
        env=env,
        timeout=timeout,
    )
    try:
        task = _last_json(result.stdout)
    except ValueError:
        task = {}
    ok = (
        result.returncode == 0
        and task.get("state") == "succeeded"
        and task.get("result") == {"artifact": EXPECTED_ARTIFACT}
        and task.get("children") == ["t2"]
    )
    detail = (
        f"t1={task.get('state')}；children={task.get('children')}；result={task.get('result')}"
        if ok
        else _output(result)
    )
    return Phase("submit", "下发任务并等待成功交付", ok, detail, time.monotonic() - started), task, recording


def _approval(recording: Path) -> tuple[Phase, dict[str, Any], dict[str, Any]]:
    started = time.monotonic()
    data = json.loads(recording.read_text(encoding="utf-8"))
    tasks = data.get("tasks", {})
    t1 = tasks.get("t1", {})
    t2 = tasks.get("t2", {})
    events = [entry.get("state") for entry in data.get("task_events", []) if entry.get("task") == "t2"]
    human_actions = data.get("human_actions", [])
    expected_events = ["accepted", "running", "delivered", "running", "delivered", "succeeded"]
    ok = (
        t1.get("state") == "succeeded"
        and t1.get("result") == {"artifact": EXPECTED_ARTIFACT}
        and t1.get("issuer") == "human"
        and t2.get("state") == "succeeded"
        and t2.get("issuer") == "pm"
        and t2.get("assignee") == "dev"
        and t2.get("rejections") == 1
        and t2.get("result") == {"artifact": EXPECTED_ARTIFACT}
        and t2.get("failure_reason") is None
        and events == expected_events
        and len(human_actions) == 1
        and human_actions[0].get("action") == "submit"
        and human_actions[0].get("actor") == "human"
        and human_actions[0].get("payload", {}).get("to") == "pm"
    )
    approval = {
        "t1": t1,
        "t2": t2,
        "events": events,
        "human_actions": human_actions,
        "recording": {
            "version": data.get("version"),
            "task_count": len(tasks),
            "model_calls": len(data.get("model_calls", [])),
            "human_actions": human_actions,
        },
    }
    detail = (
        f"t2 交付→打回→返工→验收；事件序列={events}；rejections={t2.get('rejections')}；"
        f"最终产物={t2.get('result')}"
        if ok
        else f"t1={t1.get('state')}；t2={t2.get('state')}；events={events}；human={human_actions}"
    )
    return (
        Phase("approval", "PM 审批：打回、返工并验收通过", ok, detail, time.monotonic() - started),
        approval,
        data,
    )


def _replay(
    work: Path, platoon: Path, recording: Path, *, env: dict[str, str], timeout: float
) -> tuple[Phase, dict[str, Any]]:
    started = time.monotonic()
    result = _run(
        [str(platoon), "replay", str(recording), "--json"],
        cwd=work,
        env=env,
        timeout=timeout,
    )
    try:
        summary = _last_json(result.stdout)
    except ValueError:
        summary = {}
    recorded = json.loads(recording.read_text(encoding="utf-8"))
    expected_messages = len(recorded.get("messages", []))
    expected_events = len(recorded.get("task_events", []))
    expected_actions = len(recorded.get("human_actions", []))
    tasks = summary.get("tasks", {})

    subset = _run(
        [str(platoon), "replay", str(recording), "--task", "t2", "--json"],
        cwd=work,
        env=env,
        timeout=timeout,
    )
    try:
        subset_summary = _last_json(subset.stdout)
    except ValueError:
        subset_summary = {}
    subset_tasks = subset_summary.get("tasks", {})
    subset_t2 = subset_tasks.get("t2", {})
    subset_ok = (
        subset.returncode == 0
        and subset_summary.get("verified") is True
        and set(subset_tasks) == {"t2"}
        and subset_t2.get("state") == "succeeded"
        and subset_t2.get("rejections") == 1
        and subset_t2.get("result") == {"artifact": EXPECTED_ARTIFACT}
    )

    unknown = _run(
        [str(platoon), "replay", str(recording), "--task", "t404", "--json"],
        cwd=work,
        env=env,
        timeout=timeout,
    )
    unknown_ok = (
        unknown.returncode == 2 and "unknown_task" in unknown.stderr and "Traceback" not in unknown.stderr
    )

    ok = (
        result.returncode == 0
        and summary.get("verified") is True
        and summary.get("message_count") == expected_messages
        and summary.get("task_event_count") == expected_events
        and summary.get("human_action_count") == expected_actions
        and tasks.get("t1", {}).get("state") == "succeeded"
        and tasks.get("t2", {}).get("state") == "succeeded"
        and tasks.get("t2", {}).get("rejections") == 1
        and tasks.get("t2", {}).get("result") == {"artifact": EXPECTED_ARTIFACT}
        and subset_ok
        and unknown_ok
    )
    detail = (
        f"verified={summary.get('verified')}；model_calls={summary.get('model_calls')}；"
        f"messages={summary.get('message_count')}/{expected_messages}；"
        f"events={summary.get('task_event_count')}/{expected_events}；t1/t2 均为 succeeded；"
        f"t2 子集回放 rejections={subset_t2.get('rejections')}；未知任务退出码={unknown.returncode}"
        if ok
        else (f"{_output(result)}\n子集回放：{_output(subset)}\n未知任务：{_output(unknown)}")
    )
    summary["approval_subset"] = {
        "verified": subset_summary.get("verified"),
        "tasks": sorted(subset_tasks),
        "rejections": subset_t2.get("rejections"),
        "result": subset_t2.get("result"),
    }
    summary["unknown_task"] = {
        "exit_code": unknown.returncode,
        "error": "unknown_task" if "unknown_task" in unknown.stderr else None,
        "traceback": "Traceback" in unknown.stderr,
    }
    return Phase("replay", "确定性回放并核对审批结果", ok, detail, time.monotonic() - started), summary


def _git(*args: str) -> str:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return result.stdout.strip() or "unknown"


def _sanitize(text: str, work: Path) -> str:
    return text.replace(str(work), "<work>").replace(str(ROOT), ".").replace("|", "\\|").replace("\n", " ")


def _render(
    phases: list[Phase],
    *,
    install_summary: dict[str, Any],
    org_summary: dict[str, Any],
    task: dict[str, Any],
    approval: dict[str, Any],
    replay: dict[str, Any],
    work: Path,
    started: float,
) -> str:
    passed = sum(1 for phase in phases if phase.ok)
    status = "通过" if passed == len(phases) else "失败"
    now = datetime.now(UTC).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    branch = _git("rev-parse", "--abbrev-ref", "HEAD")
    commit = _git("rev-parse", "--short", "HEAD")
    t2 = approval.get("t2", {})
    recording = approval.get("recording", {})
    replay_tasks = replay.get("tasks", {})

    lines = [
        "# P27 用户旅程 e2e：安装 → 创建组织 → 下发 → 审批 → 回放",
        "",
        f"> 生成时间：{now}",
        f"> 分支 / 提交：`{branch}` / `{commit}`",
        f"> 环境：Python {platform.python_version()}，{platform.system()} {platform.release()}",
        "> 命令：`python scripts/journey_e2e.py`",
        f"> 结论：**{status}**（{passed}/{len(phases)}）",
        "",
        "## 旅程阶段",
        "",
        "| 阶段 | 用户操作 | 结果 | 证据 | 耗时 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for phase in phases:
        outcome = "通过" if phase.ok else "失败"
        lines.append(
            f"| {phase.name} | {_sanitize(phase.title, work)} | {outcome} | "
            f"{_sanitize(phase.detail, work)} | {phase.duration_s:.2f}s |"
        )

    install_evidence = (
        f"`{install_summary.get('version', '?')}`，安装后 smoke `{install_summary.get('ok')}`"
        if install_summary
        else "复用已安装 CLI（跳过 install.sh）"
    )
    org_evidence = f"`org={org_summary.get('org', '?')}`，roles=`{org_summary.get('roles', [])}`"
    t1_evidence = (
        f"`state={task.get('state')}`，result=`{task.get('result')}`，children=`{task.get('children')}`"
    )
    t2_evidence = (
        f"`state={t2.get('state')}`，rejections=`{t2.get('rejections')}`，result=`{t2.get('result')}`"
    )
    recording_evidence = (
        f"`version={recording.get('version')}`，tasks=`{recording.get('task_count')}`，"
        f"model_calls=`{recording.get('model_calls')}`"
    )
    human_actions = [action.get("action") for action in recording.get("human_actions", [])]
    replay_evidence = (
        f"`verified={replay.get('verified')}`，model_calls=`{replay.get('model_calls')}`，"
        f"messages=`{replay.get('message_count')}`，events=`{replay.get('task_event_count')}`"
    )
    replay_t2 = replay_tasks.get("t2", {})
    replay_tasks_evidence = (
        f"`t1={replay_tasks.get('t1', {}).get('state')}`，t2=`{replay_t2.get('state')}`，"
        f"t2.rejections=`{replay_t2.get('rejections')}`"
    )
    approval_subset = replay.get("approval_subset", {})
    unknown_task = replay.get("unknown_task", {})

    lines.extend(
        [
            "",
            "## 任务闭环",
            "",
            "```text",
            "human",
            f"  └─ t1 {GOAL}（pm）",
            "       └─ t2 实现 hello 功能（dev）",
            "            ├─ 第一次交付 hello-v1 → PM 打回",
            "            └─ 第二次交付 hello-v2 → PM 验收通过",
            f"  → t1 成功交付 {EXPECTED_ARTIFACT}",
            "```",
            "",
            "## 关键证据",
            "",
            "| 检查项 | 实际结果 |",
            "| --- | --- |",
            f"| 安装版本 | {install_evidence} |",
            f"| 组织声明 | {org_evidence} |",
            f"| t1 根任务 | {t1_evidence} |",
            f"| t2 审批 | {t2_evidence} |",
            f"| t2 状态事件 | `{approval.get('events', [])}` |",
            f"| 录制 | {recording_evidence} |",
            f"| 人类操作 | `{human_actions}` |",
            f"| 回放 | {replay_evidence} |",
            f"| 回放任务 | {replay_tasks_evidence} |",
            f"| 审批子集回放 | `tasks={approval_subset.get('tasks', '—')}`，"
            f"`verified={approval_subset.get('verified', '—')}`，"
            f"`rejections={approval_subset.get('rejections', '—')}` |",
            f"| 未知任务回放 | 退出码 `{unknown_task.get('exit_code', '—')}`，"
            f"`{unknown_task.get('error', '—')}`，"
            f"traceback=`{unknown_task.get('traceback', '—')}` |",
            "",
            "## 复现",
            "",
            "```bash",
            "python scripts/journey_e2e.py --report docs/acceptance/p27-user-journey.md",
            "```",
            "",
            "脚本在临时目录中创建 org.yaml / turns.yaml / recordings，不会改写仓库里的示例或录制；",
            "所有操作都通过安装后的 `platoon` 子进程完成。",
            "",
            f"本次旅程总耗时：{time.monotonic() - started:.1f}s。",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P27 用户旅程 e2e：安装 → 创建组织 → 下发 → 审批 → 回放")
    parser.add_argument("--venv", type=Path, help="安装到哪个 venv；默认使用临时目录")
    parser.add_argument("--python", type=Path, default=Path(sys.executable), help="创建 venv 的 Python")
    parser.add_argument("--platoon", type=Path, help="复用已安装的 platoon，跳过 install.sh")
    parser.add_argument("--workdir", type=Path, help="保留工作目录（org/turns/录制）；默认使用临时目录")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT, help="Markdown 报告路径")
    parser.add_argument("--timeout", type=float, default=180, help="单步超时秒数")
    parser.add_argument("--json", action="store_true", help="向 stdout 输出 JSON 摘要")
    args = parser.parse_args(argv)

    started = time.monotonic()
    env = _clean_env()
    phases: list[Phase] = []
    install_summary: dict[str, Any] = {}
    org_summary: dict[str, Any] = {}
    task: dict[str, Any] = {}
    approval: dict[str, Any] = {}
    replay: dict[str, Any] = {}

    if args.workdir is not None:
        args.workdir = args.workdir.resolve()
        args.workdir.mkdir(parents=True, exist_ok=True)
        cleanup: Any = contextlib.nullcontext(str(args.workdir))
    else:
        cleanup = tempfile.TemporaryDirectory(prefix="platoon-p27-journey-")

    with cleanup as tmp:
        work = Path(tmp)
        if args.platoon is not None:
            platoon = args.platoon.resolve()
            installed = platoon.is_file()
            phases.append(
                Phase(
                    "install",
                    "复用已安装 CLI（跳过 install.sh）" if installed else "检查已安装 CLI",
                    installed,
                    f"platoon={platoon}" if installed else f"platoon 不存在：{platoon}",
                    0.0,
                )
            )
        else:
            venv = args.venv.resolve() if args.venv is not None else work / "venv"
            install_phase, platoon, install_summary = _install(
                venv, args.python.resolve(), env=env, timeout=args.timeout
            )
            phases.append(install_phase)
            if not install_phase.ok:
                platoon = _venv_bin(venv, "platoon")

        org_phase, org_summary, org, turns = _create_org(work, platoon, env=env, timeout=args.timeout)
        phases.append(org_phase)

        if org_phase.ok:
            submit_phase, task, recording = _run_journey(
                work, platoon, org, turns, env=env, timeout=args.timeout
            )
            phases.append(submit_phase)
            if submit_phase.ok:
                approval_phase, approval, _ = _approval(recording)
                phases.append(approval_phase)
                replay_phase, replay = _replay(work, platoon, recording, env=env, timeout=args.timeout)
                phases.append(replay_phase)
            else:
                phases.append(Phase("approval", "PM 审批：打回、返工并验收通过", False, "上游失败", 0.0))
                phases.append(Phase("replay", "确定性回放并核对审批结果", False, "上游失败", 0.0))
        else:
            phases.append(Phase("submit", "下发任务并等待成功交付", False, "上游失败", 0.0))
            phases.append(Phase("approval", "PM 审批：打回、返工并验收通过", False, "上游失败", 0.0))
            phases.append(Phase("replay", "确定性回放并核对审批结果", False, "上游失败", 0.0))

        report = args.report
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(
            _render(
                phases,
                install_summary=install_summary,
                org_summary=org_summary,
                task=task,
                approval=approval,
                replay=replay,
                work=work,
                started=started,
            ),
            encoding="utf-8",
        )

    ok = all(phase.ok for phase in phases)
    summary = {
        "ok": ok,
        "phases": [{"name": phase.name, "ok": phase.ok, "detail": phase.detail} for phase in phases],
        "org": org_summary,
        "task": task,
        "approval": approval,
        "replay": {
            "verified": replay.get("verified"),
            "model_calls": replay.get("model_calls"),
            "tasks": replay.get("tasks", {}),
            "approval_subset": replay.get("approval_subset"),
            "unknown_task": replay.get("unknown_task"),
        },
        "report": str(args.report),
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(f"旅程报告：{args.report}")
        print(f"结果：{sum(1 for phase in phases if phase.ok)}/{len(phases)} 阶段通过")
        for phase in phases:
            if not phase.ok:
                print(f"FAIL {phase.name}: {phase.detail}", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
