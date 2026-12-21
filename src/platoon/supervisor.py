"""监督者：失联、违规/暂停、降级/人工接管、事件列表与状态聚合。"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SupervisorEvent:
    kind: str
    agent: str | None = None
    task: str | None = None
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        event: dict[str, Any] = {"kind": self.kind, "agent": self.agent, "task": self.task}
        if self.reason is not None:
            event["reason"] = self.reason
        return event


class Supervisor:
    def __init__(
        self,
        *,
        heartbeat_timeout_s: float = 0.5,
        max_rejections: int = 2,
        max_violations: int = 2,
        max_invalid_outputs: int = 2,
    ) -> None:
        self.heartbeat_timeout_s = heartbeat_timeout_s
        self.max_rejections = max_rejections
        self.max_violations = max_violations
        self.max_invalid_outputs = max_invalid_outputs
        self._violations: dict[str, int] = {}
        self._events: list[SupervisorEvent] = []
        self._lost: set[str] = set()

    def record_violation(self, agent: str) -> int:
        """记一次违规并返回累计次数。"""
        count = self._violations.get(agent, 0) + 1
        self._violations[agent] = count
        return count

    def violations(self, agent: str) -> int:
        return self._violations.get(agent, 0)

    def is_lost(self, agent: str) -> bool:
        return agent in self._lost

    def check_heartbeats(self, agents: Mapping[str, Any], now: float) -> list[str]:
        """返回本轮判定为失联的 agent（按角色名排序，保证确定性）。"""
        lost: list[str] = []
        for name in sorted(agents):
            runner = agents[name]
            if getattr(runner, "state", None) == "exited":
                continue
            last_seen = float(getattr(runner, "last_seen", now))
            if now - last_seen <= self.heartbeat_timeout_s:
                self._lost.discard(name)
                continue
            if name in self._lost:
                continue
            self._lost.add(name)
            self.add_event("agent_lost", agent=name)
            lost.append(name)
        return lost

    def on_task_state(self, task: Any) -> None:
        """任务进入需要人工关注的状态时记录事件。"""
        if getattr(task, "state", None) == "awaiting_human":
            self.add_event(
                "task_degraded", agent=getattr(task, "assignee", None), task=getattr(task, "id", None)
            )

    def add_event(
        self,
        kind: str,
        agent: str | None = None,
        task: str | None = None,
        reason: str | None = None,
    ) -> None:
        self._events.append(SupervisorEvent(kind=kind, agent=agent, task=task, reason=reason))

    def snapshot(self, tasks: Iterable[Any]) -> dict[str, Any]:
        waiting = [task for task in tasks if getattr(task, "state", None) == "awaiting_human"]
        if waiting:
            first = waiting[0]
            state = "awaiting_human"
            task_id: str | None = first.id
            reason: str | None = (
                f"任务 {first.id} 连续打回 {first.rejections} 次，"
                f"超过上限 {self.max_rejections}，等待人工接管"
            )
        else:
            state = "normal"
            task_id = None
            reason = None
        return {
            "state": state,
            "reason": reason,
            "task": task_id,
            "events": [event.to_dict() for event in self._events],
        }
