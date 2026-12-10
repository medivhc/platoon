"""任务数据与状态机；唯一允许修改任务状态的地方。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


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

    def snapshot(self) -> dict[str, Any]:
        """返回对调用方可见的深拷贝。"""
        raise NotImplementedError("Task.snapshot 尚未实现")

    def observation(self, event: str, **extra: Any) -> dict[str, Any]:
        """构造发给 agent 的观察 payload。"""
        raise NotImplementedError("Task.observation 尚未实现")


class TaskTable:
    """按创建顺序保存任务，并把所有状态转换收口到这里。"""

    def __init__(self, recorder: Any | None = None) -> None:
        raise NotImplementedError("TaskTable 尚未实现")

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
        raise NotImplementedError("TaskTable.create 尚未实现")

    def get(self, task_id: str) -> Task:
        raise NotImplementedError("TaskTable.get 尚未实现")

    def snapshot(self, task_id: str) -> dict[str, Any]:
        raise NotImplementedError("TaskTable.snapshot 尚未实现")

    def all_tasks(self) -> list[Task]:
        raise NotImplementedError("TaskTable.all_tasks 尚未实现")

    def non_terminal(self) -> list[Task]:
        raise NotImplementedError("TaskTable.non_terminal 尚未实现")

    def transition(self, task_id: str, new_state: str) -> Task:
        raise NotImplementedError("TaskTable.transition 尚未实现")

    def add_progress(self, task_id: str, text: str) -> None:
        raise NotImplementedError("TaskTable.add_progress 尚未实现")

    def add_rejection_reason(self, task_id: str, reason: str) -> None:
        raise NotImplementedError("TaskTable.add_rejection_reason 尚未实现")

    def set_result(self, task_id: str, result: dict[str, Any] | None) -> None:
        raise NotImplementedError("TaskTable.set_result 尚未实现")

    def add_child(self, parent_id: str, child_id: str) -> None:
        raise NotImplementedError("TaskTable.add_child 尚未实现")

    def children(self, task_id: str) -> list[str]:
        raise NotImplementedError("TaskTable.children 尚未实现")
