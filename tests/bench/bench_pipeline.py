"""pipeline 各阶段基准：调度派发、动作执行、任务状态机、快照与录制导出。

这些阶段都在调度线程内串行执行，是单条任务延迟的主要构成。基准使用项目内部
组件直接测量，避免端到端等待把某个阶段的成本淹没在轮询/线程切换里。
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from pathlib import Path
from time import perf_counter_ns
from typing import Any

from platoon.actions import ActionContext, execute_action
from platoon.budget import BudgetBook
from platoon.bus import ChannelBus
from platoon.clock import RealClock
from platoon.ids import Ids
from platoon.kb import KnowledgeBase
from platoon.org import Org
from platoon.recorder import Recorder
from platoon.scheduler import Scheduler
from platoon.spec import parse_spec
from platoon.task import Task, TaskTable

from .bench_spec import build_spec_data
from .support import BenchmarkResult, measure_prepared, result


class _NullModel:
    def next_turn(self, role: str, observation: Any) -> dict[str, Any]:
        return {"action": "wait"}


def _notify(target: str, event: dict[str, Any]) -> None:
    return None


def _new_context(
    task: Task,
    *,
    tasks: TaskTable,
    actor: str,
    ids: Ids | None = None,
    subordinates: frozenset[str] = frozenset(),
) -> ActionContext:
    return ActionContext(
        actor=actor,
        task=task,
        event={"event": "task_assigned", "task": task.snapshot()},
        tasks=tasks,
        bus=ChannelBus(),
        kb=KnowledgeBase(),
        budget=BudgetBook({actor: 1_000_000, "w1": 1_000_000, "pm": 1_000_000}),
        workspaces={},
        ids=ids or Ids(),
        tool_names=frozenset(),
        notify=_notify,
        subordinates=subordinates,
    )


def _create(
    tasks: TaskTable,
    task_id: str,
    *,
    issuer: str | None = "human",
    assignee: str = "w1",
    parent: str | None = None,
) -> Task:
    return tasks.create(
        task_id=task_id,
        issuer=issuer,
        assignee=assignee,
        goal="实现登录接口并补齐单元测试",
        acceptance="pytest 通过",
        parent=parent,
    )


def _prepare_create(number: int) -> Callable[[], None]:
    table = TaskTable()

    def operation() -> None:
        for index in range(number):
            _create(table, f"t{index}")

    return operation


def _prepare_lifecycle(number: int) -> Callable[[], None]:
    def operation() -> None:
        for index in range(number):
            table = TaskTable()
            task = _create(table, f"t{index}")
            table.transition(task.id, "running")
            table.transition(task.id, "delivered")
            table.transition(task.id, "succeeded")

    return operation


def _prepare_transition(number: int) -> Callable[[], None]:
    table = TaskTable()
    task_ids = [_create(table, f"t{index}").id for index in range(number)]

    def operation() -> None:
        for task_id in task_ids:
            table.transition(task_id, "running")

    return operation


def _prepare_progress(number: int) -> Callable[[], None]:
    table = TaskTable()
    task = _create(table, "t0")

    def operation() -> None:
        for index in range(number):
            table.add_progress(task.id, f"进度 {index}")

    return operation


def _prepare_result(number: int) -> Callable[[], None]:
    table = TaskTable()
    task = _create(table, "t0")
    payload = {"artifact": "login.py", "summary": "s" * 200, "tests": 42}

    def operation() -> None:
        for _ in range(number):
            table.set_result(task.id, payload)

    return operation


def _prepare_snapshot(number: int) -> Callable[[], None]:
    table = TaskTable()
    task = _create(table, "t0")
    task.progress = ["已完成接口", "已补测试", "已自测"]
    task.result = {"artifact": "login.py", "tests": 42}

    def operation() -> None:
        for _ in range(number):
            task.snapshot()

    return operation


def _prepare_cancel(number: int) -> Callable[[], None]:
    table = TaskTable()
    roots: list[str] = []
    for index in range(number):
        parent = _create(table, f"p{index}", issuer="pm", assignee="pm")
        child = _create(table, f"c{index}", issuer="pm", assignee="w1", parent=parent.id)
        table.add_child(parent.id, child.id)
        roots.append(parent.id)

    def operation() -> None:
        for task_id in roots:
            table.cancel(task_id)

    return operation


def _prepare_delegate(number: int) -> Callable[[], None]:
    tasks = TaskTable()
    ids = Ids()
    contexts: list[ActionContext] = []
    for index in range(number):
        parent = _create(tasks, f"p{index}", issuer="human", assignee="pm")
        contexts.append(
            _new_context(
                parent,
                tasks=tasks,
                actor="pm",
                ids=ids,
                subordinates=frozenset({"w1"}),
            )
        )

    def operation() -> None:
        for context in contexts:
            execute_action(
                {"action": "delegate", "to": "w1", "goal": "写代码", "acceptance": "能跑"},
                context,
            )

    return operation


def _prepare_report(number: int) -> Callable[[], None]:
    tasks = TaskTable()
    task = _create(tasks, "t0")
    context = _new_context(task, tasks=tasks, actor="w1")

    def operation() -> None:
        for index in range(number):
            execute_action({"action": "report", "progress": f"进度 {index}"}, context)

    return operation


def _prepare_deliver(number: int) -> Callable[[], None]:
    tasks = TaskTable()
    contexts: list[ActionContext] = []
    for index in range(number):
        task = _create(tasks, f"t{index}")
        task.state = "running"
        contexts.append(_new_context(task, tasks=tasks, actor="w1"))

    def operation() -> None:
        for context in contexts:
            execute_action(
                {"action": "deliver", "status": "success", "artifact": "login.py"},
                context,
            )

    return operation


def _prepare_accept(number: int) -> Callable[[], None]:
    tasks = TaskTable()
    contexts: list[ActionContext] = []
    for index in range(number):
        task = _create(tasks, f"t{index}", issuer="pm", assignee="w1")
        task.state = "delivered"
        contexts.append(_new_context(task, tasks=tasks, actor="pm"))

    def operation() -> None:
        for context in contexts:
            execute_action({"action": "accept"}, context)

    return operation


def _prepare_publish(number: int) -> Callable[[], None]:
    bus = ChannelBus()
    for index in range(8):
        bus.subscribe(f"w{index}", "/build/**")
    body = {"artifact": "login.py", "status": "success"}

    def operation() -> None:
        for index in range(number):
            bus.publish(f"/build/step-{index}", body)

    return operation


def _prepare_org_snapshot(number: int, *, root: Path, cache: str = "cold") -> Callable[[], None]:
    spec = parse_spec(build_spec_data(8))
    # W-81 的 Org 会把成员/审计状态写到 record_dir/members.json。基准必须为每个样本
    # 使用独立的临时目录，不能复用固定的 /tmp 路径，否则上一次运行的成员状态（甚至
    # 其他用户的文件权限）会污染下一次基准并让 smoke 随机失败。
    record_dir = Path(tempfile.mkdtemp(prefix="org-", dir=root))
    org = Org(spec, model=_NullModel(), llm=None, record_dir=record_dir)
    for index in range(number):
        task = _create(org.tasks, f"t{index}")
        task.progress = ["已完成接口", "已补测试"]
        task.result = {"artifact": "login.py", "tests": 42}
        task.state = "succeeded"
    if cache == "warm":
        # 预热一次，让每个任务的快照进入 revision 缓存；之后的发布只做浅层映射重建。
        org._publish_snapshot()

    def operation() -> None:
        org._publish_snapshot()

    return operation


def _prepare_recorder_export(number: int, directory: Path) -> Callable[[], None]:
    recorder = Recorder(build_spec_data(8))
    for index in range(number):
        recorder.record_message(
            source="pm",
            target="w1",
            event="task_assigned",
            task=f"t{index}",
            payload={"goal": "实现登录接口", "acceptance": "pytest 通过"},
        )
        recorder.record_task_event(f"t{index}", "running")
        recorder.record_model_call(
            role="w1",
            observation={"event": "task_assigned", "task": f"t{index}"},
            turn={"action": "deliver", "status": "success"},
        )
    target = directory / "recording.json"

    def operation() -> None:
        recorder.export(target)

    return operation


def _measure_scheduler_calls(*, repeat: int, number: int) -> list[float]:
    samples: list[float] = []
    for _ in range(max(1, repeat // 10)):
        scheduler = Scheduler(RealClock())
        scheduler.start()
        try:
            for _ in range(number):
                scheduler.call(_noop)
        finally:
            scheduler.stop()
    for _ in range(repeat):
        scheduler = Scheduler(RealClock())
        scheduler.start()
        try:
            started = perf_counter_ns()
            for _ in range(number):
                scheduler.call(_noop)
            elapsed_ns = perf_counter_ns() - started
        finally:
            scheduler.stop()
        samples.append(elapsed_ns / 1_000_000 / number)
    return samples


def _noop() -> None:
    return None


def run(*, repeat: int = 30, snapshot_sizes: tuple[int, ...] = (10, 100, 1000)) -> list[BenchmarkResult]:
    results: list[BenchmarkResult] = []

    phases = [
        ("task-create", _prepare_create, {"unit": "task"}),
        ("task-lifecycle", _prepare_lifecycle, {"unit": "task"}),
        ("task-transition", _prepare_transition, {"unit": "transition"}),
        ("task-progress", _prepare_progress, {"unit": "report"}),
        ("task-result", _prepare_result, {"unit": "result"}),
        ("task-snapshot", _prepare_snapshot, {"unit": "snapshot"}),
        ("task-cancel", _prepare_cancel, {"unit": "tree"}),
        ("action-delegate", _prepare_delegate, {"unit": "delegate"}),
        ("action-report", _prepare_report, {"unit": "report"}),
        ("action-deliver", _prepare_deliver, {"unit": "deliver"}),
        ("action-accept", _prepare_accept, {"unit": "accept"}),
        ("action-publish", _prepare_publish, {"unit": "publish"}),
    ]
    for scenario, prepare, params in phases:
        number = 50
        results.append(
            result(
                "pipeline",
                scenario,
                measure_prepared(prepare, repeat=repeat, number=number),
                params=params,
                number=number,
            )
        )

    results.append(
        result(
            "pipeline",
            "scheduler-call",
            _measure_scheduler_calls(repeat=repeat, number=50),
            params={"unit": "call"},
            number=50,
        )
    )

    with tempfile.TemporaryDirectory(prefix="platoon-bench-org-snapshot-") as snapshot_root:
        for tasks in snapshot_sizes:
            for cache in ("cold", "warm"):
                results.append(
                    result(
                        "pipeline",
                        "snapshot-publish",
                        measure_prepared(
                            lambda size, mode=cache: _prepare_org_snapshot(
                                size, root=Path(snapshot_root), cache=mode
                            ),
                            repeat=repeat,
                            number=tasks,
                            ops_per_sample=1,
                        ),
                        params={"tasks": tasks, "cache": cache},
                    )
                )

    with tempfile.TemporaryDirectory(prefix="platoon-bench-export-") as tmp:
        directory = Path(tmp)
        export_number = 200
        results.append(
            result(
                "pipeline",
                "recorder-export",
                measure_prepared(
                    lambda _: _prepare_recorder_export(export_number, directory),
                    repeat=repeat,
                    number=export_number,
                    ops_per_sample=1,
                ),
                params={"messages": export_number},
            )
        )

    return results
