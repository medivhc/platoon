"""Platoon 启动与任务延迟基准。

用法（在仓库根目录）::

    python tools/bench.py --repeat 20 --agents 3 8
    python tools/bench.py --repeat 20 --agents 3 8 --workspace --json

说明：

- 所有测量都在本进程内通过公开 API ``platoon.api.launch`` 完成，不 import 测试夹具。
- ``workspace`` 场景会临时创建一个已有提交的 git 仓库，并为每个 agent 创建 worktree；
  测量只覆盖 ``launch()`` 返回前的启动路径，``stop()`` 与清理不计入。
- 任务延迟覆盖两种真实路径：人类直接下发（交付即成功）与 PM 委派后验收并回交人类。
- 结果是墙钟时间，受机器、文件系统、git 版本影响；文档中的数字应同时记录环境。
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from collections import deque
from pathlib import Path
from typing import Any

import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from platoon.api import launch  # noqa: E402

TERMINAL = {"succeeded", "failed", "cancelled"}


class Scripted:
    """最小脚本模型：按角色消费预排回合，用尽后返回 wait。"""

    def __init__(self, scripts: dict[str, list[dict[str, Any]]] | None = None) -> None:
        self._scripts = {role: deque(turns) for role, turns in (scripts or {}).items()}

    def script(self, role: str, *turns: dict[str, Any]) -> None:
        self._scripts.setdefault(role, deque()).extend(turns)

    def next_turn(self, role: str, observation: Any) -> dict[str, Any]:
        queue = self._scripts.get(role)
        if not queue:
            return {"action": "wait"}
        return queue.popleft()


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


def _make_repo(root: Path) -> Path:
    repo = root / "repo"
    repo.mkdir(parents=True)
    (repo / "ok.txt").write_text("no\n", encoding="utf-8")
    (repo / "check.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init")
    return repo


def _spec_dict(agents: int, workspace: Path | None) -> dict[str, Any]:
    roles: dict[str, Any] = {
        "pm": {"reports_to": None, "budget": 10_000, "model": "scripted"},
    }
    for index in range(1, agents):
        roles[f"w{index}"] = {"reports_to": "pm", "budget": 10_000, "model": "scripted"}
    spec: dict[str, Any] = {"org": f"bench-{agents}", "roles": roles}
    if workspace is not None:
        spec["workspace"] = {"repo": str(workspace), "test": f"{sys.executable} check.py"}
    return spec


def _stats(samples_ms: list[float]) -> dict[str, float]:
    ordered = sorted(samples_ms)
    index = min(len(ordered) - 1, round(0.95 * (len(ordered) - 1)))
    return {
        "min": round(ordered[0], 3),
        "median": round(statistics.median(ordered), 3),
        "mean": round(statistics.fmean(ordered), 3),
        "p95": round(ordered[index], 3),
        "max": round(ordered[-1], 3),
    }


def bench_launch(*, agents: int, repeat: int, workspace_repo: Path | None) -> dict[str, Any]:
    samples: list[float] = []
    for _ in range(repeat):
        with tempfile.TemporaryDirectory(prefix="platoon-bench-") as tmp:
            spec_path = Path(tmp) / "org.yaml"
            spec_path.write_text(
                yaml.safe_dump(_spec_dict(agents, workspace_repo), allow_unicode=True),
                encoding="utf-8",
            )
            model = Scripted()
            started = time.perf_counter()
            org = launch(spec_path, model=model, record_dir=Path(tmp) / "rec")
            elapsed_ms = (time.perf_counter() - started) * 1000
            org.stop()
        samples.append(elapsed_ms)
    return {
        "scenario": "launch-workspace" if workspace_repo is not None else "launch",
        "agents": agents,
        **_stats(samples),
        "samples_ms": [round(value, 3) for value in samples],
    }


def _wait_terminal(org: Any, task_id: str, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if org.task(task_id)["state"] in TERMINAL:
            return
        time.sleep(0.001)
    raise TimeoutError(f"任务 {task_id} 未在 {timeout}s 内结束：{org.task(task_id)}")


def _task_org(tmp: Path) -> tuple[Any, Scripted]:
    spec_path = tmp / "org.yaml"
    spec_path.write_text(yaml.safe_dump(_spec_dict(2, None), allow_unicode=True), encoding="utf-8")
    model = Scripted()
    return launch(spec_path, model=model, record_dir=tmp / "rec"), model


def bench_direct_task(*, repeat: int) -> dict[str, Any]:
    """人类直接下发：dev 交付成功即完成。"""
    samples: list[float] = []
    with tempfile.TemporaryDirectory(prefix="platoon-bench-task-") as tmp:
        org, model = _task_org(Path(tmp))
        try:
            for index in range(repeat):
                model.script("w1", {"action": "deliver", "status": "success", "artifact": f"a{index}"})
                started = time.perf_counter()
                task_id = org.submit("实现登录接口", "单测通过", to="w1")
                _wait_terminal(org, task_id)
                samples.append((time.perf_counter() - started) * 1000)
        finally:
            org.stop()
    return {"scenario": "task-direct-deliver", **_stats(samples), "samples_ms": samples}


def bench_pm_task(*, repeat: int) -> dict[str, Any]:
    """PM 委派 → 下级交付 → PM 验收 → PM 回交人类。"""
    samples: list[float] = []
    with tempfile.TemporaryDirectory(prefix="platoon-bench-task-") as tmp:
        org, model = _task_org(Path(tmp))
        try:
            for index in range(repeat):
                model.script(
                    "pm",
                    {"action": "delegate", "to": "w1", "goal": "写代码", "acceptance": "能跑"},
                    {"action": "wait"},
                    {"action": "accept"},
                    {"action": "deliver", "status": "success", "artifact": f"release-{index}"},
                )
                model.script("w1", {"action": "deliver", "status": "success", "artifact": f"c{index}"})
                started = time.perf_counter()
                task_id = org.submit("交付登录功能", "可以登录", to="pm")
                _wait_terminal(org, task_id)
                samples.append((time.perf_counter() - started) * 1000)
        finally:
            org.stop()
    return {"scenario": "task-pm-acceptance", **_stats(samples), "samples_ms": samples}


def bench_cli(*, repeat: int) -> dict[str, Any]:
    env = {"PYTHONPATH": str(REPO / "src")}
    samples: list[float] = []
    for _ in range(repeat):
        started = time.perf_counter()
        subprocess.run(
            [sys.executable, "-m", "platoon", "--version"],
            cwd=REPO,
            env={**os.environ, **env},
            check=True,
            capture_output=True,
            text=True,
        )
        samples.append((time.perf_counter() - started) * 1000)
    return {"scenario": "cli-cold-start", "agents": 0, **_stats(samples), "samples_ms": samples}


def _print_table(rows: list[dict[str, Any]]) -> None:
    headers = ["scenario", "agents", "median ms", "p95 ms", "min ms", "max ms"]
    keys = ["scenario", "agents", "median", "p95", "min", "max"]
    print("| " + " | ".join(headers) + " |")
    print("| " + " | ".join("---" for _ in headers) + " |")
    for row in rows:
        print("| " + " | ".join(str(row[key]) for key in keys) + " |")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=20, help="每个场景的测量次数")
    parser.add_argument("--agents", type=int, nargs="+", default=[3, 8], help="启动场景的角色数")
    parser.add_argument("--workspace", action="store_true", help="额外测带 git worktree 的启动")
    parser.add_argument("--tasks", action="store_true", help="测任务端到端延迟")
    parser.add_argument("--cli", action="store_true", help="测 CLI 冷启动")
    parser.add_argument("--json", action="store_true", help="输出 JSON 而不是 Markdown 表")
    args = parser.parse_args(argv)

    rows: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="platoon-bench-repo-") as tmp:
        workspace_repo = _make_repo(Path(tmp)) if args.workspace else None
        for agents in args.agents:
            rows.append(bench_launch(agents=agents, repeat=args.repeat, workspace_repo=None))
            if workspace_repo is not None:
                rows.append(bench_launch(agents=agents, repeat=args.repeat, workspace_repo=workspace_repo))
    if args.tasks:
        rows.append(bench_direct_task(repeat=args.repeat))
        rows.append(bench_pm_task(repeat=args.repeat))
    if args.cli:
        rows.append(bench_cli(repeat=max(3, args.repeat // 2)))

    metadata = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "repo": str(REPO),
        "git_head": subprocess.run(
            ["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip(),
    }
    payload = {"metadata": metadata, "results": rows}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"Python {metadata['python']} · {metadata['platform']} · HEAD {metadata['git_head']}")
        _print_table(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
