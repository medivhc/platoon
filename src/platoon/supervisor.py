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


class Supervisor:
    def __init__(
        self,
        *,
        heartbeat_timeout_s: float = 0.5,
        max_rejections: int = 2,
        max_violations: int = 2,
        max_invalid_outputs: int = 2,
    ) -> None:
        raise NotImplementedError("Supervisor 尚未实现")

    def record_violation(self, agent: str) -> int:
        """记一次违规并返回累计次数。"""
        raise NotImplementedError("Supervisor.record_violation 尚未实现")

    def violations(self, agent: str) -> int:
        raise NotImplementedError("Supervisor.violations 尚未实现")

    def check_heartbeats(self, agents: Mapping[str, Any], now: float) -> list[str]:
        """返回本轮判定为失联的 agent。"""
        raise NotImplementedError("Supervisor.check_heartbeats 尚未实现")

    def on_task_state(self, task: Any) -> None:
        raise NotImplementedError("Supervisor.on_task_state 尚未实现")

    def add_event(self, kind: str, agent: str | None = None, task: str | None = None) -> None:
        raise NotImplementedError("Supervisor.add_event 尚未实现")

    def snapshot(self, tasks: Iterable[Any]) -> dict[str, Any]:
        raise NotImplementedError("Supervisor.snapshot 尚未实现")
