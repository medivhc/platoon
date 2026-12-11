"""AgentRunner：事件 → 轮次 → 动作；生命周期与 hang/心跳标记。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .actions import ActionContext, execute_action
from .budget import BudgetBook
from .bus import ChannelBus
from .clock import Clock
from .errors import REASON_BUDGET_EXHAUSTED, TERMINAL_TASK_STATES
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

        event_task, current_task = self._tasks_for_event(event)
        if self._budget.is_exhausted(self._name):
            self._fail_for_budget()
            return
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
            target = event_task if action in {"accept", "reject"} else current_task
            result = execute_action(turn, self._action_context(target, observation))
            observation = result
            if self._budget.is_exhausted(self._name):
                self._fail_for_budget()
                break
            if action in {"deliver", "hang"}:
                break

    def _fail_for_budget(self) -> None:
        if self._tasks is None or self._notify is None:
            return
        for task in self._tasks.all_tasks():
            if task.assignee != self._name or task.state not in {"accepted", "running"}:
                continue
            if task.state == "accepted":
                task = self._tasks.transition(task.id, "running")
            self._tasks.fail(task.id, REASON_BUDGET_EXHAUSTED)
            if task.issuer not in {None, "human"}:
                self._notify(str(task.issuer), task.observation("task_failed"))

    def _tasks_for_event(self, event: dict[str, Any]) -> tuple[Task | None, Task | None]:
        """由事件推导（事件任务，当前任务）；accept/reject 作用于事件任务，其余作用于当前任务。"""
        if self._tasks is None:
            return None, None
        payload = event.get("task")
        if not isinstance(payload, dict) or "id" not in payload:
            return None, None
        event_task = self._tasks.get(str(payload["id"]))
        if event_task.state == "accepted":
            event_task = self._tasks.transition(event_task.id, "running")

        current_task = event_task
        if event.get("event") in {"task_delivered", "task_failed", "task_cancelled"}:
            parent_id = event_task.parent
            if parent_id is not None:
                parent = self._tasks.get(parent_id)
                if parent.assignee == self._name and parent.state not in TERMINAL_TASK_STATES:
                    current_task = parent
        return event_task, current_task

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
