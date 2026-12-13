#!/usr/bin/env python3
"""安装后 smoke e2e：init → turn → task → replay。

脚本只通过真实 CLI 子进程工作，不 import ``platoon``。默认在临时目录生成一份最小组织声明，
然后依次验证：

1. **init**：写组织声明与回合脚本，校验声明、控制台入口与模块入口；
2. **turn**：运行 scripted 组织，确认 pm / dev / qa 的模型回合都执行了；
3. **task**：确认根任务 ``t1`` 成功交付 ``release-1``；
4. **replay**：回放导出的录制，确认 ``verified=true`` 且单任务过滤生效。

用法::

    python scripts/smoke_e2e.py
    python scripts/smoke_e2e.py --platoon .venv/bin/platoon --python .venv/bin/python
    python scripts/smoke_e2e.py --report docs/acceptance/w17-install-smoke.md --json

全部通过返回 0；任何阶段失败返回 1。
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
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REPORT = ROOT / "docs" / "acceptance" / "w17-install-smoke.md"

ORG_YAML = """\
org: demo
roles:
  pm:
    reports_to: null
    subscribe: ["org/eng/**"]
    budget: 10000
    model: scripted
  dev:
    reports_to: pm
    subscribe: ["org/eng/dev/**"]
    tools: [read_file, write_file]
    budget: 10000
    model: scripted
  qa:
    reports_to: pm
    subscribe: ["org/eng/qa/**"]
    tools: [read_file, run_tests]
    budget: 10000
    model: scripted
knowledge:
  policy/code-style:
    owner: pm
    value: "PEP 8"
supervision:
  heartbeat_timeout_s: 1.0
  max_rejections: 2
  max_violations: 2
  max_invalid_outputs: 2
"""

TURNS_YAML = """\
pm:
  - {action: delegate, to: dev, goal: 实现登录接口, acceptance: 单测通过}
  - {action: delegate, to: qa, goal: 回归测试, acceptance: 全部通过}
  - {action: wait}
  - {action: accept}
  - {action: wait}
  - {action: accept}
  - {action: deliver, status: success, artifact: release-1}
dev:
  - {action: report, progress: 完成接口实现}
  - {action: deliver, status: success, artifact: login.py}
qa:
  - {action: deliver, status: success, artifact: report.html}
"""

_TEMP_RE = re.compile(r"/tmp/platoon-w17-smoke-[A-Za-z0-9_]+")


@dataclass
class Phase:
    name: str
    title: str
    ok: bool
    detail: str
    duration_s: float


def _clean_env(*, source: bool = False) -> dict[str, str]:
    env = os.environ.copy()
    for name in ("PYTHONPATH", "PYTHONHOME"):
        env.pop(name, None)
    env["PYTHONNOUSERSITE"] = "1"
    # Windows 默认代码页不是 UTF-8；统一子进程的文本编码，避免中文输出乱码。
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    if source:
        # 仓库测试用：从未安装的源码树跑，避免被环境里残留的旧 platoon 干扰。
        # 安装后 smoke 不应传 --source，否则会掩盖安装问题。
        env["PYTHONPATH"] = str(ROOT / "src")
    return env


def _expected_version() -> str | None:
    path = ROOT / "pyproject.toml"
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return None
    version = data.get("project", {}).get("version")
    return str(version) if version else None


def _detail(result: subprocess.CompletedProcess[str]) -> str:
    parts = []
    if result.stdout.strip():
        parts.append(f"stdout: {result.stdout.strip()}")
    if result.stderr.strip():
        parts.append(f"stderr: {result.stderr.strip()}")
    text = "；".join(parts) or "无输出"
    return text if len(text) <= 260 else text[:257] + "..."


def _run(
    args: list[str], *, cwd: Path, timeout: int, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            args,
            cwd=cwd,
            env=env or _clean_env(),
            text=True,
            encoding="utf-8",
            errors="replace",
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


def _json(result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    try:
        data = json.loads(result.stdout)
    except (json.JSONDecodeError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def _sanitize(text: str, work: Path) -> str:
    return _TEMP_RE.sub("<tmp>", text).replace(str(work), "<work>").replace(str(ROOT), ".")


def _phase(name: str, title: str, started: float, *, ok: bool, detail: str) -> Phase:
    return Phase(name=name, title=title, ok=ok, detail=detail, duration_s=time.monotonic() - started)


def _init(
    work: Path,
    platoon: list[str],
    python: list[str],
    timeout: int,
    expected: str | None,
    env: dict[str, str],
) -> Phase:
    started = time.monotonic()
    (work / "org.yaml").write_text(ORG_YAML, encoding="utf-8")
    (work / "turns.yaml").write_text(TURNS_YAML, encoding="utf-8")

    validate = _run([*platoon, "validate", "org.yaml"], cwd=work, timeout=timeout, env=env)
    console = _run([*platoon, "--version"], cwd=work, timeout=timeout, env=env)
    module = _run([*python, "-m", "platoon", "--version"], cwd=work, timeout=timeout, env=env)

    version_ok = console.returncode == 0 and (
        console.stdout.strip() == f"platoon {expected}" if expected else console.stdout.startswith("platoon ")
    )
    module_ok = module.returncode == 0 and (
        module.stdout.strip() == f"platoon {expected}" if expected else module.stdout.startswith("platoon ")
    )
    validate_ok = (
        validate.returncode == 0
        and "org: demo" in validate.stdout
        and all(role in validate.stdout for role in ("pm", "dev", "qa"))
    )
    ok = version_ok and module_ok and validate_ok
    if ok:
        detail = f"version={expected or console.stdout.strip()}；org=demo；roles=pm/dev/qa"
    else:
        detail = "；".join(
            [
                f"console={_detail(console)}",
                f"module={_detail(module)}",
                f"validate={_detail(validate)}",
            ]
        )
    return _phase("init", "组织声明、控制台入口与模块入口可用", started, ok=ok, detail=detail)


def _turn(work: Path, platoon: list[str], timeout: int, env: dict[str, str]) -> tuple[Phase, dict[str, Any]]:
    started = time.monotonic()
    run = _run(
        [
            *platoon,
            "run",
            "org.yaml",
            "--script",
            "turns.yaml",
            "--record-dir",
            "recordings",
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
            "run.json",
            "--json",
        ],
        cwd=work,
        timeout=timeout,
        env=env,
    )
    recording: dict[str, Any] = {}
    recording_path = work / "run.json"
    if recording_path.exists():
        try:
            recording = json.loads(recording_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            recording = {}

    calls = recording.get("model_calls", [])
    roles = {call.get("role") for call in calls if isinstance(call, dict)}
    ok = run.returncode == 0 and recording_path.exists() and len(calls) >= 10 and roles == {"pm", "dev", "qa"}
    if ok:
        detail = f"scripted 回合={len(calls)}；roles=pm/dev/qa；录制=run.json"
    else:
        detail = f"回合={len(calls)}；roles={sorted(role for role in roles if role)}；{_detail(run)}"
    return _phase("turn", "运行组织并执行 pm / dev / qa 的 scripted 回合", started, ok=ok, detail=detail), {
        "run": run,
        "recording": recording,
    }


def _task(started: float, turn_context: dict[str, Any], work: Path) -> tuple[Phase, dict[str, Any]]:
    run: subprocess.CompletedProcess[str] = turn_context["run"]
    task = _json(run)
    ok = (
        task.get("id") == "t1"
        and task.get("state") == "succeeded"
        and task.get("result") == {"artifact": "release-1"}
        and task.get("children") == ["t2", "t3"]
    )
    detail = (
        f"t1={task.get('state')}；children={task.get('children')}；result={task.get('result')}"
        if ok
        else _detail(run)
        if not task
        else f"task={task}"
    )
    summary = {
        "id": task.get("id"),
        "state": task.get("state"),
        "result": task.get("result"),
        "children": task.get("children"),
    }
    phase = _phase(
        "task",
        "根任务 t1 成功交付 release-1",
        started,
        ok=ok,
        detail=_sanitize(detail, work),
    )
    return phase, summary


def _replay(
    work: Path, platoon: list[str], timeout: int, env: dict[str, str]
) -> tuple[Phase, dict[str, Any]]:
    started = time.monotonic()
    replay = _run(
        [*platoon, "replay", "run.json", "--task", "t1", "--json"],
        cwd=work,
        timeout=timeout,
        env=env,
    )
    data = _json(replay)
    tasks = data.get("tasks", {})
    ok = (
        replay.returncode == 0
        and data.get("verified") is True
        and set(tasks) == {"t1"}
        and tasks.get("t1", {}).get("state") == "succeeded"
    )
    detail = f"verified=true；model_calls={data.get('model_calls')}；tasks=[t1]" if ok else _detail(replay)
    summary = {
        "verified": data.get("verified"),
        "model_calls": data.get("model_calls"),
        "tasks": sorted(tasks) if isinstance(tasks, dict) else [],
    }
    return _phase("replay", "确定性回放并校验单任务过滤", started, ok=ok, detail=detail), summary


def _command_label(platoon: list[str], python: list[str]) -> str:
    if len(platoon) == 1:
        return platoon[0]
    return " ".join([python[0], "-m", "platoon"])


def _markdown(phases: list[Phase], *, task: dict[str, Any], replay: dict[str, Any], command: str) -> str:
    passed = sum(1 for phase in phases if phase.ok)
    status = "通过" if passed == len(phases) else "失败"
    now = datetime.now(UTC).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    lines = [
        "# W17 安装后 smoke e2e",
        "",
        f"> 生成时间：{now}",
        f"> 命令：`{command}`",
        f"> 环境：Python {platform.python_version()}，{platform.system()} {platform.release()}",
        f"> 结论：**{status}**（{passed}/{len(phases)}）",
        "",
        "## 四阶段",
        "",
        "| 阶段 | 检查 | 结果 | 详情 | 耗时 |",
        "| --- | --- | --- | --- | --- |",
    ]
    titles = {phase.name: phase.title for phase in phases}
    for phase in phases:
        outcome = "通过" if phase.ok else "失败"
        detail = phase.detail.replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| {phase.name} | {titles[phase.name]} | {outcome} | {detail} | {phase.duration_s:.2f}s |"
        )
    lines.extend(
        [
            "",
            "## 安装后闭环",
            "",
            "```text",
            "init  → 组织声明可校验，platoon / python -m platoon 入口可用",
            "turn  → scripted 模型完成 pm / dev / qa 回合并导出录制",
            "task  → 根任务 t1 成功，children=[t2, t3]，result={artifact: release-1}",
            "replay→ 确定性回放 verified=true，单任务过滤只输出 t1",
            "```",
            "",
            "## 结果摘要",
            "",
            f"- 根任务：`{json.dumps(task, ensure_ascii=False)}`",
            f"- 回放：`{json.dumps(replay, ensure_ascii=False)}`",
            "",
            "该报告由 `scripts/smoke_e2e.py` 在安装后的虚拟环境中生成，可直接作为一次安装验收证据。",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="安装后 smoke e2e：init → turn → task → replay")
    parser.add_argument(
        "--platoon",
        type=Path,
        help="已安装的 platoon 控制台入口；默认用当前 Python 执行 python -m platoon",
    )
    parser.add_argument("--python", type=Path, default=Path(sys.executable), help="用于模块入口检查的 Python")
    parser.add_argument("--report", type=Path, help="Markdown 报告路径")
    parser.add_argument(
        "--source",
        action="store_true",
        help="从当前源码树运行（仓库测试用）；安装后 smoke 不要使用，以免掩盖安装问题",
    )
    parser.add_argument("--json", action="store_true", help="向 stdout 输出 JSON 摘要")
    parser.add_argument("--timeout", type=int, default=120, help="单步超时秒数")
    args = parser.parse_args(argv)

    python = [str(args.python)]
    platoon = [str(args.platoon)] if args.platoon else [str(args.python), "-m", "platoon"]
    command = _command_label(platoon, python)
    expected = _expected_version()
    env = _clean_env(source=args.source)

    phases: list[Phase] = []
    task: dict[str, Any] = {}
    replay: dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="platoon-w17-smoke-") as tmp:
        work = Path(tmp)
        phases.append(_init(work, platoon, python, args.timeout, expected, env))
        turn_phase, turn_context = _turn(work, platoon, args.timeout, env)
        phases.append(turn_phase)
        task_phase, task = _task(time.monotonic(), turn_context, work)
        phases.append(task_phase)
        replay_phase, replay = _replay(work, platoon, args.timeout, env)
        phases.append(replay_phase)

        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(
                _markdown(phases, task=task, replay=replay, command=command),
                encoding="utf-8",
            )

    passed = sum(1 for phase in phases if phase.ok)
    summary = {
        "ok": passed == len(phases),
        "version": expected,
        "command": command,
        "python": str(args.python),
        "phases": [
            {
                "name": phase.name,
                "title": phase.title,
                "ok": phase.ok,
                "detail": phase.detail,
                "duration_s": round(phase.duration_s, 3),
            }
            for phase in phases
        ],
        "task": task,
        "replay": replay,
        "report": str(args.report) if args.report else None,
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        if args.report:
            print(f"smoke 报告：{args.report}")
        for phase in phases:
            print(f"{'PASS' if phase.ok else 'FAIL'} {phase.name}: {phase.detail}")
        print(f"结果：{passed}/{len(phases)} 通过")
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
