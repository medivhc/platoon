"""任务数据与状态机；唯一允许修改任务状态的地方。"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from .errors import (
    ERR_INVALID_REQUEST,
    ERR_TASK_ALREADY_ENDED,
    ERR_UNKNOWN_TASK,
    TERMINAL_TASK_STATES,
    InvalidTransition,
    PlatoonError,
)
from .experience import ExperienceBook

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


DEFAULT_PRIORITY = 0


def normalize_priority(value: Any) -> int:
    """任务优先级：整数（非 bool），数值越大越先执行；``None`` 视为默认 0。"""
    if value is None:
        return DEFAULT_PRIORITY
    if isinstance(value, bool) or not isinstance(value, int):
        raise PlatoonError(ERR_INVALID_REQUEST, reason="priority 必须是整数")
    return value


def parse_deadline(value: Any) -> datetime | None:
    """解析可选的 ISO 8601 截止时间；``None`` 表示没有截止时间。"""
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise PlatoonError(ERR_INVALID_REQUEST, reason="deadline 必须是 ISO 8601 时间字符串或 null")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        raise PlatoonError(
            ERR_INVALID_REQUEST,
            reason="deadline 必须是合法的 ISO 8601 时间，例如 2026-12-22T08:00:00Z",
        ) from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def normalize_deadline(value: Any) -> str | None:
    """校验截止时间并保留调用方原始文本，避免回放/快照改写时区写法。"""
    parse_deadline(value)
    return None if value is None else str(value)


def deadline_timestamp(value: Any) -> float | None:
    parsed = parse_deadline(value)
    return parsed.timestamp() if parsed is not None else None


@dataclass
class Task:
    id: str
    issuer: str | None
    assignee: str
    parent: str | None
    goal: str
    acceptance: str
    priority: int = DEFAULT_PRIORITY
    deadline: str | None = None
    state: str = "accepted"
    progress: list[str] = field(default_factory=list)
    rejection_reasons: list[str] = field(default_factory=list)
    result: dict[str, Any] | None = None
    failure_reason: str | None = None
    rejections: int = 0
    children: list[str] = field(default_factory=list)
    # F-COLLAB-001：该任务发出的平级协作请求及最新结果，按创建顺序；参与任务追溯链。
    collaborations: list[dict[str, Any]] = field(default_factory=list)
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
                "priority": self.priority,
                "deadline": self.deadline,
                "progress": self.progress,
                "result": self.result,
                "failure_reason": self.failure_reason,
                "rejections": self.rejections,
                "children": self.children,
                "collaborations": self.collaborations,
            }
        )

    def observation(self, event: str, **extra: Any) -> dict[str, Any]:
        """构造发给 agent 的观察 payload。"""
        return {"event": event, "task": self.snapshot(), **copy.deepcopy(extra)}


class TaskTable:
    """按创建顺序保存任务，并把所有状态转换收口到这里。"""

    def __init__(
        self,
        recorder: Any | None = None,
        experience: ExperienceBook | None = None,
    ) -> None:
        self._recorder = recorder
        self._experience = experience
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
        priority: Any = DEFAULT_PRIORITY,
        deadline: Any = None,
    ) -> Task:
        task = Task(
            id=task_id,
            issuer=issuer,
            assignee=assignee,
            parent=parent,
            goal=goal,
            acceptance=acceptance,
            priority=normalize_priority(priority),
            deadline=normalize_deadline(deadline),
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
        if task.state == "succeeded" and self._experience is not None:
            self._experience.record_success(task)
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
        if self._experience is not None:
            self._experience.record_rejection(task, reason)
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
        failed = self.transition(task_id, "failed")
        if self._experience is not None:
            self._experience.record_failure(failed, reason)
        return failed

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

    def add_collaboration(self, task_id: str, snapshot: dict[str, Any]) -> Task:
        task = self.get(task_id)
        task.collaborations.append(copy.deepcopy(snapshot))
        task.revision += 1
        return task

    def update_collaboration(
        self,
        task_id: str,
        request_id: str,
        *,
        status: str,
        response: str | None,
        reason: str | None,
    ) -> Task:
        task = self.get(task_id)
        for item in task.collaborations:
            if item.get("id") == request_id:
                item["status"] = status
                item["response"] = response
                item["reason"] = reason
                task.revision += 1
                return task
        raise KeyError(f"任务 {task_id} 未记录协作请求 {request_id}")

    def children(self, task_id: str) -> list[str]:
        return list(self.get(task_id).children)

    def _record_state(self, task: Task) -> None:
        if self._recorder is not None:
            self._recorder.record_task_event(task.id, task.state)
