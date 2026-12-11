"""AgentRunner：事件 → 轮次 → 动作；生命周期与 hang/心跳标记。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .actions import ActionContext, execute_action
from .budget import BudgetBook
from .bus import ChannelBus
from .clock import Clock
from .ids import Ids
from .kb import KnowledgeBase
from .llm import DecisionLoop, LLMProvider
from .recorder import Recorder
from .spec import RoleSpec
from .supervisor import Supervisor
from .task import Task, TaskTable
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
        tasks: TaskTable | None = None,
        ids: Ids | None = None,
        bus: ChannelBus | None = None,
        kb: KnowledgeBase | None = None,
        subordinates: frozenset[str] = frozenset(),
        notify: Callable[[str, dict[str, Any]], None] | None = None,
        max_rejections: int = 2,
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
        self._tasks = tasks
        self._ids = ids
        self._bus = bus
        self._kb = kb
        self._subordinates = subordinates
        self._notify = notify
        self._max_rejections = max_rejections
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
        if self._state in {"suspended", "exited"} or self._hung:
            return
        if self._tasks is None or self._ids is None or self._notify is None:
            raise NotImplementedError("AgentRunner 尚未接入任务运行时")

        task = self._task_from_event(event)
        self._state = "active"
        observation = event
        while True:
            if self._role.model != "scripted":
                raise NotImplementedError("非 scripted 模型的决策循环尚未实现")
            turn = self._model.next_turn(self._name, observation)
            if turn is None:
                break
            action = turn.get("action")
            if action == "wait":
                break
            result = execute_action(turn, self._action_context(task, observation))
            observation = result
            if action in {"deliver", "hang"}:
                break

    def _task_from_event(self, event: dict[str, Any]) -> Task | None:
        if self._tasks is None:
            return None
        payload = event.get("task")
        if not isinstance(payload, dict) or "id" not in payload:
            return None
        task = self._tasks.get(str(payload["id"]))
        if task.state == "accepted":
            task = self._tasks.transition(task.id, "running")
        return task

    def _action_context(self, task: Task | None, event: dict[str, Any]) -> ActionContext:
        return ActionContext(
            actor=self._name,
            task=task,
            event=event,
            tasks=self._tasks,  # type: ignore[arg-type]
            bus=self._bus,  # type: ignore[arg-type]
            kb=self._kb,  # type: ignore[arg-type]
            budget=self._budget,
            workspaces={},
            ids=self._ids,  # type: ignore[arg-type]
            tool_names=frozenset(self._role.tools),
            notify=self._notify,  # type: ignore[arg-type]
            subordinates=self._subordinates,
            max_rejections=self._max_rejections,
        )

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
