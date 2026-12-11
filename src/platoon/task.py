"""任务数据与状态机；唯一允许修改任务状态的地方。"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from .errors import (
    ERR_TASK_ALREADY_ENDED,
    ERR_UNKNOWN_TASK,
    TERMINAL_TASK_STATES,
    InvalidTransition,
    PlatoonError,
)

_ALLOWED_TRANSITIONS = {
    ("accepted", "running"),
    ("running", "delivered"),
    ("running", "succeeded"),
    ("running", "failed"),
    ("delivered", "running"),
    ("delivered", "succeeded"),
    ("delivered", "degraded"),
    ("degraded", "awaiting_human"),
    ("awaiting_human", "running"),
    ("awaiting_human", "succeeded"),
}


@dataclass
class Task:
    id: str
    issuer: str | None
    assignee: str
    parent: str | None
    goal: str
    acceptance: str
    state: str = "accepted"
    progress: list[str] = field(default_factory=list)
    rejection_reasons: list[str] = field(default_factory=list)
    result: dict[str, Any] | None = None
    failure_reason: str | None = None
    rejections: int = 0
    children: list[str] = field(default_factory=list)
    # 快照缓存版本号：只在任务内容变化时递增，避免每次发布快照都深拷贝全部历史任务。
    revision: int = 0

    def snapshot(self) -> dict[str, Any]:
        """返回对调用方可见的深拷贝。"""
        return copy.deepcopy(
            {
                "id": self.id,
                "state": self.state,
                "issuer": self.issuer,
                "assignee": self.assignee,
                "goal": self.goal,
                "acceptance": self.acceptance,
                "progress": self.progress,
                "result": self.result,
                "failure_reason": self.failure_reason,
                "rejections": self.rejections,
                "children": self.children,
            }
        )

    def observation(self, event: str, **extra: Any) -> dict[str, Any]:
        """构造发给 agent 的观察 payload。"""
        return {"event": event, "task": self.snapshot(), **copy.deepcopy(extra)}


class TaskTable:
    """按创建顺序保存任务，并把所有状态转换收口到这里。"""

    def __init__(self, recorder: Any | None = None) -> None:
        self._recorder = recorder
        self._tasks: dict[str, Task] = {}

    def create(
        self,
        *,
        task_id: str,
        issuer: str | None,
        assignee: str,
        goal: str,
        acceptance: str,
        parent: str | None = None,
    ) -> Task:
        task = Task(
            id=task_id,
            issuer=issuer,
            assignee=assignee,
            parent=parent,
            goal=goal,
            acceptance=acceptance,
        )
        self._tasks[task_id] = task
        self._record_state(task)
        return task

    def get(self, task_id: str) -> Task:
        try:
            return self._tasks[task_id]
        except KeyError:
            raise PlatoonError(ERR_UNKNOWN_TASK, reason=f"未定义任务 {task_id}") from None

    def snapshot(self, task_id: str) -> dict[str, Any]:
        return self.get(task_id).snapshot()

    def all_tasks(self) -> list[Task]:
        return list(self._tasks.values())

    def non_terminal(self) -> list[Task]:
        return [task for task in self._tasks.values() if task.state not in TERMINAL_TASK_STATES]

    def transition(self, task_id: str, new_state: str) -> Task:
        task = self.get(task_id)
        if (task.state, new_state) not in _ALLOWED_TRANSITIONS:
            raise InvalidTransition(f"非法任务状态转换 {task.state} -> {new_state}")
        if task.state in {"delivered", "awaiting_human"} and new_state == "running":
            task.result = None
        task.state = new_state
        task.revision += 1
        self._record_state(task)
        return task

    def add_progress(self, task_id: str, text: str) -> None:
        task = self.get(task_id)
        task.progress.append(text)
        task.revision += 1

    def add_rejection_reason(self, task_id: str, reason: str) -> None:
        task = self.get(task_id)
        task.rejection_reasons.append(reason)
        task.revision += 1

    def set_result(self, task_id: str, result: dict[str, Any] | None) -> None:
        task = self.get(task_id)
        task.result = copy.deepcopy(result)
        task.revision += 1

    def reject(self, task_id: str, reason: str, *, max_rejections: int) -> Task:
        task = self.get(task_id)
        if task.state != "delivered":
            raise InvalidTransition(f"任务 {task_id} 不在 delivered 状态，不能打回")
        task.rejections += 1
        task.rejection_reasons.append(reason)
        if task.rejections > max_rejections:
            task = self.transition(task_id, "degraded")
            return self.transition(task_id, "awaiting_human")
        return self.transition(task_id, "running")

    def fail(self, task_id: str, reason: str) -> Task:
        task = self.get(task_id)
        if task.state == "accepted":
            task = self.transition(task_id, "running")
        task.failure_reason = reason
        task.result = None
        return self.transition(task_id, "failed")

    def cancel(self, task_id: str, *, reason: str | None = None) -> list[Task]:
        """递归取消任务，返回本次被取消的任务（子任务在前）。"""
        task = self.get(task_id)
        if task.state in TERMINAL_TASK_STATES:
            raise PlatoonError(ERR_TASK_ALREADY_ENDED, reason=f"任务 {task_id} 已结束")

        cancelled: list[Task] = []
        for child_id in list(task.children):
            child = self.get(child_id)
            if child.state not in TERMINAL_TASK_STATES:
                cancelled.extend(self.cancel(child_id, reason=reason))
        task.state = "cancelled"
        task.failure_reason = reason
        task.revision += 1
        self._record_state(task)
        cancelled.append(task)
        return cancelled

    def add_child(self, parent_id: str, child_id: str) -> None:
        task = self.get(parent_id)
        task.children.append(child_id)
        task.revision += 1

    def children(self, task_id: str) -> list[str]:
        return list(self.get(task_id).children)

    def _record_state(self, task: Task) -> None:
        if self._recorder is not None:
            self._recorder.record_task_event(task.id, task.state)
