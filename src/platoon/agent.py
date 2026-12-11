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
        self._name = name
        self._role = role
        self._model = model
        self._llm = llm
        self._budget = budget
        self._workspace = workspace
        self._clock = clock
        self._supervisor = supervisor
        self._recorder = recorder
        self._state = "standby"
        self._last_seen = clock.now()
        self._hung = False

    @property
    def name(self) -> str:
        return self._name

    @property
    def state(self) -> str:
        return self._state

    @property
    def last_seen(self) -> float:
        return self._last_seen

    def run_turn(self, event: dict[str, Any]) -> None:
        """同步跑完由 ``event`` 触发的一轮。"""
        raise NotImplementedError("AgentRunner.run_turn 尚未实现")

    def refresh_liveness(self, now: float) -> None:
        raise NotImplementedError("AgentRunner.refresh_liveness 尚未实现")

    def set_state(self, state: str) -> None:
        self._state = state

    def hang(self) -> None:
        raise NotImplementedError("AgentRunner.hang 尚未实现")

    def is_hung(self) -> bool:
        raise NotImplementedError("AgentRunner.is_hung 尚未实现")

    def is_active(self) -> bool:
        raise NotImplementedError("AgentRunner.is_active 尚未实现")

    def snapshot(self) -> dict[str, Any]:
        return {
            "role": self._role.name,
            "reports_to": self._role.reports_to,
            "state": self._state,
            "model": self._role.model,
            "duty": self._role.duty,
        }

    def close(self) -> None:
        raise NotImplementedError("AgentRunner.close 尚未实现")

    def _decision_loop(self) -> DecisionLoop:
        raise NotImplementedError("AgentRunner._decision_loop 尚未实现")
