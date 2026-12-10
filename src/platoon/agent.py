"""AgentRunner：事件 → 轮次 → 动作；生命周期与 hang/心跳标记。"""

from __future__ import annotations

from typing import Any

from .budget import BudgetBook
from .clock import Clock
from .llm import DecisionLoop, LLMProvider
from .recorder import Recorder
from .spec import RoleSpec
from .supervisor import Supervisor
from .workspace import Workspace


class AgentRunner:
    def __init__(
        self,
        *,
        name: str,
        role: RoleSpec,
        model: Any,
        llm: LLMProvider | None,
        budget: BudgetBook,
        workspace: Workspace | None,
        clock: Clock,
        supervisor: Supervisor,
        recorder: Recorder,
    ) -> None:
        raise NotImplementedError("AgentRunner 尚未实现")

    @property
    def name(self) -> str:
        raise NotImplementedError("AgentRunner.name 尚未实现")

    @property
    def state(self) -> str:
        raise NotImplementedError("AgentRunner.state 尚未实现")

    @property
    def last_seen(self) -> float:
        raise NotImplementedError("AgentRunner.last_seen 尚未实现")

    def run_turn(self, event: dict[str, Any]) -> None:
        """同步跑完由 ``event`` 触发的一轮。"""
        raise NotImplementedError("AgentRunner.run_turn 尚未实现")

    def refresh_liveness(self, now: float) -> None:
        raise NotImplementedError("AgentRunner.refresh_liveness 尚未实现")

    def set_state(self, state: str) -> None:
        raise NotImplementedError("AgentRunner.set_state 尚未实现")

    def hang(self) -> None:
        raise NotImplementedError("AgentRunner.hang 尚未实现")

    def is_hung(self) -> bool:
        raise NotImplementedError("AgentRunner.is_hung 尚未实现")

    def is_active(self) -> bool:
        raise NotImplementedError("AgentRunner.is_active 尚未实现")

    def snapshot(self) -> dict[str, Any]:
        raise NotImplementedError("AgentRunner.snapshot 尚未实现")

    def close(self) -> None:
        raise NotImplementedError("AgentRunner.close 尚未实现")

    def _decision_loop(self) -> DecisionLoop:
        raise NotImplementedError("AgentRunner._decision_loop 尚未实现")
