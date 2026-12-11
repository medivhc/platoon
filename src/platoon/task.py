"""任务数据与状态机；唯一允许修改任务状态的地方。"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from .errors import ERR_UNKNOWN_TASK, PlatoonError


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
        raise NotImplementedError("TaskTable.non_terminal 尚未实现")

    def transition(self, task_id: str, new_state: str) -> Task:
        task = self.get(task_id)
        if task.state == "accepted" and new_state == "running":
            task.state = new_state
            self._record_state(task)
            return task
        raise NotImplementedError(f"任务状态转换 {task.state} -> {new_state} 尚未实现")

    def add_progress(self, task_id: str, text: str) -> None:
        raise NotImplementedError("TaskTable.add_progress 尚未实现")

    def add_rejection_reason(self, task_id: str, reason: str) -> None:
        raise NotImplementedError("TaskTable.add_rejection_reason 尚未实现")

    def set_result(self, task_id: str, result: dict[str, Any] | None) -> None:
        raise NotImplementedError("TaskTable.set_result 尚未实现")

    def add_child(self, parent_id: str, child_id: str) -> None:
        self.get(parent_id).children.append(child_id)

    def children(self, task_id: str) -> list[str]:
        return list(self.get(task_id).children)

    def _record_state(self, task: Task) -> None:
        if self._recorder is not None:
            self._recorder.record_task_event(task.id, task.state)
