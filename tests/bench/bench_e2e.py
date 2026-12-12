"""端到端基准：真实调度线程上的任务延迟、吞吐与 pipeline 阶段拆解。

微基准隔离了单个函数的成本；这里通过公开 API 驱动完整组织，观察从人类下发到
任务终态的墙钟延迟，并用带时间戳的脚本模型把一条委派链拆成可解释的阶段。
"""

from __future__ import annotations

import tempfile
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

import yaml

from platoon.api import launch

from .bench_spec import build_spec_data
from .support import BenchmarkResult, result

TERMINAL = {"succeeded", "failed", "cancelled"}

_DIRECT_TURNS = (lambda index: {"action": "deliver", "status": "success", "artifact": f"a{index}"},)
_PM_TURNS = (
    lambda index: {"action": "delegate", "to": "w1", "goal": "写代码", "acceptance": "能跑"},
    lambda index: {"action": "wait"},
    lambda index: {"action": "accept"},
    lambda index: {"action": "deliver", "status": "success", "artifact": f"release-{index}"},
)
_WORKER_TURNS = (lambda index: {"action": "deliver", "status": "success", "artifact": f"c{index}"},)


class ScriptedModel:
    """按角色消费预排回合；用尽后返回 wait。"""

    def __init__(self) -> None:
        self._queues: dict[str, deque[dict[str, Any]]] = defaultdict(deque)

    def script(self, role: str, *turns: dict[str, Any]) -> None:
        self._queues[role].extend(turns)

    def next_turn(self, role: str, observation: Any) -> dict[str, Any]:
        queue = self._queues.get(role)
        if not queue:
            return {"action": "wait"}
        return queue.popleft()


class TimedScriptedModel(ScriptedModel):
    """在每次模型调用时记下角色、动作与时间戳，用于拆解 pipeline 阶段。"""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[str, str, int]] = []

    def next_turn(self, role: str, observation: Any) -> dict[str, Any]:
        queue = self._queues.get(role)
        turn = queue.popleft() if queue else {"action": "wait"}
        action = str(turn.get("action"))
        self.calls.append((role, action, time.perf_counter_ns()))
        return turn


def _spec_file(tmp: Path, *, roles: int, name: str) -> Path:
    data = build_spec_data(roles)
    data["org"] = name
    path = tmp / f"{name}.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return path


def _new_org(tmp: Path, *, roles: int, name: str, model: Any) -> Any:
    spec_path = _spec_file(tmp, roles=roles, name=name)
    return launch(spec_path, model=model, record_dir=tmp / f"{name}-rec")


def _wait_terminal(org: Any, task_id: str, *, timeout: float = 10.0) -> None:
    """等待任务终态；前 1ms 用 sleep(0) 让出 GIL，之后退化为 0.2ms 轮询。"""
    deadline = time.monotonic() + timeout
    spin_until = time.monotonic() + 0.001
    while time.monotonic() < deadline:
        state = org.task(task_id)["state"]
        if state in TERMINAL:
            return
        if time.monotonic() < spin_until:
            time.sleep(0)
        else:
            time.sleep(0.0002)
    raise TimeoutError(f"任务 {task_id} 未在 {timeout}s 内结束：{org.task(task_id)}")


def bench_launch(*, roles: tuple[int, ...] = (1, 8), repeat: int = 30) -> list[BenchmarkResult]:
    results: list[BenchmarkResult] = []
    for role_count in roles:
        samples: list[float] = []
        for index in range(repeat):
            with tempfile.TemporaryDirectory(prefix="platoon-bench-launch-") as tmp:
                root = Path(tmp)
                model = ScriptedModel()
                started = time.perf_counter_ns()
                org = _new_org(root, roles=role_count, name=f"bench-launch-{index}", model=model)
                elapsed_ns = time.perf_counter_ns() - started
                org.stop()
            samples.append(elapsed_ns / 1_000_000)
        results.append(result("e2e", "launch", samples, params={"roles": role_count}, number=1))
    return results


def bench_direct(*, repeat: int = 30) -> BenchmarkResult:
    samples: list[float] = []
    with tempfile.TemporaryDirectory(prefix="platoon-bench-direct-") as tmp:
        root = Path(tmp)
        model = ScriptedModel()
        org = _new_org(root, roles=2, name="bench-direct", model=model)
        try:
            for index in range(repeat):
                for turn in _DIRECT_TURNS:
                    model.script("w1", turn(index))
                started = time.perf_counter_ns()
                task_id = org.submit("实现登录接口", "单测通过", to="w1")
                _wait_terminal(org, task_id)
                samples.append((time.perf_counter_ns() - started) / 1_000_000)
                state = org.task(task_id)["state"]
                if state != "succeeded":
                    raise RuntimeError(f"直接交付任务未成功：{state}")
        finally:
            org.stop()
    return result("e2e", "task-direct", samples, params={"path": "human->w1"})


def bench_pm(*, repeat: int = 30) -> BenchmarkResult:
    samples: list[float] = []
    with tempfile.TemporaryDirectory(prefix="platoon-bench-pm-") as tmp:
        root = Path(tmp)
        model = ScriptedModel()
        org = _new_org(root, roles=2, name="bench-pm", model=model)
        try:
            for index in range(repeat):
                for turn in _PM_TURNS:
                    model.script("pm", turn(index))
                for turn in _WORKER_TURNS:
                    model.script("w1", turn(index))
                started = time.perf_counter_ns()
                task_id = org.submit("交付登录功能", "可以登录", to="pm")
                _wait_terminal(org, task_id)
                samples.append((time.perf_counter_ns() - started) / 1_000_000)
                state = org.task(task_id)["state"]
                if state != "succeeded":
                    raise RuntimeError(f"PM 交付任务未成功：{state}")
        finally:
            org.stop()
    return result("e2e", "task-pm", samples, params={"path": "human->pm->w1->pm"})


def bench_throughput(*, tasks: int = 500, rounds: int = 5) -> BenchmarkResult:
    """每个样本启动一个全新组织，顺序完成 ``tasks`` 条直接交付任务。"""
    if tasks <= 0 or rounds <= 0:
        raise ValueError("tasks 与 rounds 必须为正整数")
    per_task_ms: list[float] = []
    with tempfile.TemporaryDirectory(prefix="platoon-bench-throughput-") as tmp:
        root = Path(tmp)
        for round_index in range(rounds):
            model = ScriptedModel()
            org = _new_org(root, roles=2, name=f"bench-throughput-{round_index}", model=model)
            try:
                for index in range(tasks):
                    for turn in _DIRECT_TURNS:
                        model.script("w1", turn(index))
                started = time.perf_counter_ns()
                for _ in range(tasks):
                    task_id = org.submit("实现登录接口", "单测通过", to="w1")
                    _wait_terminal(org, task_id)
                elapsed_ns = time.perf_counter_ns() - started
            finally:
                org.stop()
            per_task_ms.append(elapsed_ns / 1_000_000 / tasks)
    return result(
        "e2e",
        "task-throughput",
        per_task_ms,
        params={"tasks_per_round": tasks, "rounds": rounds},
    )


def bench_stage_breakdown(*, repeat: int = 30) -> list[BenchmarkResult]:
    """把 PM 委派链拆成阶段；阶段耗时全部来自调度线程内的真实时间戳。"""
    direct_stages: dict[str, list[float]] = {
        "total": [],
        "submit-to-dispatch": [],
        "deliver-to-terminal": [],
    }
    pm_stages: dict[str, list[float]] = {
        "total": [],
        "submit-to-dispatch": [],
        "delegate-to-worker": [],
        "deliver-to-accept": [],
        "accept-to-deliver": [],
        "deliver-to-terminal": [],
    }

    with tempfile.TemporaryDirectory(prefix="platoon-bench-stages-") as tmp:
        root = Path(tmp)
        direct_model = TimedScriptedModel()
        direct_org = _new_org(root, roles=2, name="bench-stage-direct", model=direct_model)
        try:
            for index in range(repeat):
                direct_model.calls.clear()
                for turn in _DIRECT_TURNS:
                    direct_model.script("w1", turn(index))
                started = time.perf_counter_ns()
                task_id = direct_org.submit("实现登录接口", "单测通过", to="w1")
                _wait_terminal(direct_org, task_id)
                ended = time.perf_counter_ns()
                _record_direct_stages(direct_model.calls, started, ended, direct_stages)
        finally:
            direct_org.stop()

        pm_model = TimedScriptedModel()
        pm_org = _new_org(root, roles=2, name="bench-stage-pm", model=pm_model)
        try:
            for index in range(repeat):
                pm_model.calls.clear()
                for turn in _PM_TURNS:
                    pm_model.script("pm", turn(index))
                for turn in _WORKER_TURNS:
                    pm_model.script("w1", turn(index))
                started = time.perf_counter_ns()
                task_id = pm_org.submit("交付登录功能", "可以登录", to="pm")
                _wait_terminal(pm_org, task_id)
                ended = time.perf_counter_ns()
                _record_pm_stages(pm_model.calls, started, ended, pm_stages)
        finally:
            pm_org.stop()

    results = [
        result(
            "e2e",
            f"stage-{name}",
            samples,
            params={"pipeline": "human->w1"},
        )
        for name, samples in direct_stages.items()
    ]
    results.extend(
        result(
            "e2e",
            f"stage-{name}",
            samples,
            params={"pipeline": "human->pm->w1->pm"},
        )
        for name, samples in pm_stages.items()
    )
    return results


def _record_direct_stages(
    calls: list[tuple[str, str, int]],
    started: int,
    ended: int,
    stages: dict[str, list[float]],
) -> None:
    expected = [("w1", "deliver")]
    actual = [(role, action) for role, action, _ in calls]
    if actual != expected:
        raise RuntimeError(f"直接交付的模型调用序列不符合预期：{actual}")
    dispatch = calls[0][2]
    stages["total"].append((ended - started) / 1_000_000)
    stages["submit-to-dispatch"].append((dispatch - started) / 1_000_000)
    stages["deliver-to-terminal"].append((ended - dispatch) / 1_000_000)


def _record_pm_stages(
    calls: list[tuple[str, str, int]],
    started: int,
    ended: int,
    stages: dict[str, list[float]],
) -> None:
    expected = [
        ("pm", "delegate"),
        ("pm", "wait"),
        ("w1", "deliver"),
        ("pm", "accept"),
        ("pm", "deliver"),
    ]
    actual = [(role, action) for role, action, _ in calls]
    if actual != expected:
        raise RuntimeError(f"PM 交付的模型调用序列不符合预期：{actual}")
    delegate = calls[0][2]
    worker = calls[2][2]
    accept = calls[3][2]
    deliver = calls[4][2]
    stages["total"].append((ended - started) / 1_000_000)
    stages["submit-to-dispatch"].append((delegate - started) / 1_000_000)
    stages["delegate-to-worker"].append((worker - delegate) / 1_000_000)
    stages["deliver-to-accept"].append((accept - worker) / 1_000_000)
    stages["accept-to-deliver"].append((deliver - accept) / 1_000_000)
    stages["deliver-to-terminal"].append((ended - deliver) / 1_000_000)


def run(
    *,
    repeat: int = 30,
    launch_roles: tuple[int, ...] = (1, 8),
    throughput_tasks: int = 500,
    throughput_rounds: int = 5,
) -> list[BenchmarkResult]:
    results = bench_launch(roles=launch_roles, repeat=repeat)
    results.append(bench_direct(repeat=repeat))
    results.append(bench_pm(repeat=repeat))
    results.append(bench_throughput(tasks=throughput_tasks, rounds=throughput_rounds))
    results.extend(bench_stage_breakdown(repeat=repeat))
    return results


# 供冒烟测试使用的小规模入口，避免在默认 pytest 里跑完整基准。
def quick() -> list[BenchmarkResult]:
    results = bench_launch(roles=(1,), repeat=2)
    results.append(bench_direct(repeat=2))
    results.append(bench_pm(repeat=2))
    results.append(bench_throughput(tasks=10, rounds=1))
    results.extend(bench_stage_breakdown(repeat=2))
    return results


__all__ = [
    "ScriptedModel",
    "TimedScriptedModel",
    "bench_direct",
    "bench_launch",
    "bench_pm",
    "bench_stage_breakdown",
    "bench_throughput",
    "quick",
    "run",
]
