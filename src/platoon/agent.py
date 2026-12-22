"""AgentRunner：事件 → 轮次 → 动作；生命周期与 hang/心跳标记。"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from .actions import ActionContext, execute_action
from .budget import BudgetBook
from .bus import ChannelBus
from .clock import Clock
from .collab import CollabTable
from .errors import (
    ERR_MODEL_UNAVAILABLE,
    REASON_AGENT_SUSPENDED,
    REASON_BUDGET_EXHAUSTED,
    REASON_INVALID_OUTPUT,
    REASON_MODEL_UNAVAILABLE,
    TERMINAL_TASK_STATES,
    InternalError,
    PlatoonError,
)
from .evolution import EvolutionBook
from .experience import ExperienceBook
from .ids import Ids
from .kb import KnowledgeBase
from .llm import DecisionLoop, LLMProvider
from .recorder import Recorder
from .spec import RoleSpec
from .supervisor import Supervisor
from .task import Task, TaskTable
from .tracing import stage_end, stage_start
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
        experience: ExperienceBook | None = None,
        evolutions: EvolutionBook | None = None,
        subordinates: frozenset[str] = frozenset(),
        agents: frozenset[str] = frozenset(),
        notify: Callable[[str, dict[str, Any]], None] | None = None,
        max_rejections: int = 2,
        max_invalid_outputs: int = 2,
        idle_timeout_s: float = 0.0,
        collabs: CollabTable | None = None,
        collab_timeout_s: float = 30.0,
        replay: bool = False,
        role_capabilities: Mapping[str, tuple[str, ...]] | None = None,
        agent_runners: Mapping[str, "AgentRunner"] | None = None,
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
        self._experience = experience
        self._evolutions = evolutions
        self._subordinates = subordinates
        self._agents = agents
        self._notify = notify
        self._max_rejections = max_rejections
        self._max_invalid_outputs = max_invalid_outputs
        self._idle_timeout_s = idle_timeout_s
        self._collabs = collabs
        self._collab_timeout_s = collab_timeout_s
        self._replay = replay
        self._role_capabilities = role_capabilities or {}
        # 保留 Org 传入的字典引用：运行时它会被逐个角色填充。
        self._agent_runners = agent_runners if agent_runners is not None else {}
        self._state = "standby"
        self._busy = False
        self._idle_since: float | None = None
        self._last_seen = clock.now()
        self._hung = False
        self._invalid_count = 0
        self._decision_loop_impl: DecisionLoop | None = None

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
        """跑完一轮，并记录 ``agent.turn`` 的起止。"""
        payload = event.get("task")
        task_id = payload.get("id") if isinstance(payload, dict) else None
        started = stage_start("agent.turn", role=self._name, task=task_id)
        try:
            self._run_turn(event)
        finally:
            stage_end("agent.turn", started, role=self._name, task=task_id)

    def _run_turn(self, event: dict[str, Any]) -> None:
        """同步跑完由 ``event`` 触发的一轮。"""
        if self._state in {"suspended", "exited"} or self._hung:
            return
        if self._tasks is None or self._ids is None or self._notify is None:
            raise InternalError("AgentRunner 未接入任务运行时")

        event_task, current_task = self._tasks_for_event(event)
        target_task = current_task or event_task
        collab_request_id = _collab_request_id(event)
        if self._budget.is_exhausted(self._name):
            self._fail_tasks(REASON_BUDGET_EXHAUSTED)
            return
        self._mark_busy()
        observation = event
        while True:
            turn: dict[str, Any] | None
            if self._replay:
                turn = self._model.next_turn(self._name, observation)
                if isinstance(turn, dict) and turn.get("action") == "__invalid__":
                    if not self._count_invalid(target_task):
                        break
                    continue
                self._invalid_count = 0
            elif self._role.model == "scripted":
                turn = self._model.next_turn(self._name, observation)
                self._budget.charge_model(self._name, 0)
                self._record_model_call(observation, turn)
            else:
                outcome, turn = self._llm_turn(target_task, observation)
                if outcome == "stop":
                    break
                if outcome == "retry":
                    continue

            if turn is None:
                break
            action = turn.get("action")
            if action == "wait":
                break

            action_task = event_task if action in {"accept", "reject"} else current_task
            result = execute_action(
                turn,
                self._action_context(
                    action_task,
                    observation,
                    collab_request_id=collab_request_id,
                ),
            )
            observation = result
            if action == "hang":
                self.hang()
                break
            if self._state == "suspended":
                break
            if self._budget.is_exhausted(self._name):
                self._fail_tasks(REASON_BUDGET_EXHAUSTED)
                break
            if action == "deliver":
                break

    def _llm_turn(self, task: Task | None, observation: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
        """走一次 LLM 决策；返回（状态，回合），状态为 ``turn`` / ``retry`` / ``stop``。"""
        loop = self._decision_loop()
        experiences = (
            self._experience.matching(self._name, task.goal)
            if self._experience is not None and task is not None
            else None
        )
        messages = loop.build_messages(
            task=task,
            observation=observation,
            progress=list(task.progress) if task is not None else None,
            rejection_reasons=list(task.rejection_reasons) if task is not None else None,
            knowledge=self._kb.read_history(self._name) if self._kb is not None else None,
            experiences=experiences,
            last_action_result=observation if observation.get("event") == "action_result" else None,
            instruction=observation.get("text") if observation.get("event") == "instruction" else None,
        )
        try:
            attempt = loop.decide(messages)
        except Exception as exc:
            # 启动检查之后模型服务仍可能中断。此时让当前任务失败并通知发起方，
            # 但保留调度线程和组织，避免一次模型故障拖垮整个运行。
            self._budget.charge_model(self._name, 0)
            if self._recorder is not None:
                self._recorder.record_model_call(
                    role=self._name,
                    observation=observation,
                    turn=None,
                    text=f"model_unavailable: {exc}",
                    cost=0,
                    messages=messages,
                )
            if task is not None:
                self._fail_task(task, REASON_MODEL_UNAVAILABLE)
            else:
                self._fail_tasks(REASON_MODEL_UNAVAILABLE)
            return "stop", None
        self._budget.charge_model(self._name, attempt.cost)
        if self._recorder is not None:
            self._recorder.record_model_call(
                role=self._name,
                observation=observation,
                turn=attempt.turn,
                invalid=attempt.invalid,
                text=attempt.text,
                cost=attempt.cost,
                messages=messages,
                engine=attempt.engine,
            )
        if self._budget.is_exhausted(self._name):
            self._fail_tasks(REASON_BUDGET_EXHAUSTED)
            return "stop", None
        if attempt.invalid:
            if not self._count_invalid(task):
                return "stop", None
            return "retry", None
        self._invalid_count = 0
        return "turn", attempt.turn

    def _count_invalid(self, task: Task | None) -> bool:
        """累计连续无效输出；超限时失败任务并返回 False（结束本轮）。"""
        self._invalid_count += 1
        if self._invalid_count > self._max_invalid_outputs:
            self._fail_task(task, REASON_INVALID_OUTPUT)
            return False
        return True

    def _record_model_call(self, observation: dict[str, Any], turn: dict[str, Any] | None) -> None:
        if self._recorder is None:
            return
        self._recorder.record_model_call(role=self._name, observation=observation, turn=turn)

    def _fail_task(self, task: Task | None, reason: str) -> None:
        if task is None or task.state in TERMINAL_TASK_STATES:
            return
        failed = self._tasks.fail(task.id, reason) if self._tasks is not None else task
        issuer_is_human = failed.issuer in {None, "human"} or (
            bool(self._agents) and failed.issuer not in self._agents
        )
        if not issuer_is_human and self._notify is not None:
            self._notify(str(failed.issuer), failed.observation("task_failed"))

    def _fail_tasks(self, reason: str) -> None:
        if self._tasks is None or self._notify is None:
            return
        for task in list(self._tasks.all_tasks()):
            if task.assignee != self._name or task.state not in {"accepted", "running"}:
                continue
            self._fail_task(task, reason)

    def _on_violation(self) -> bool:
        """记录一次违规；超过上限时暂停 agent。返回是否已暂停。"""
        count = self._supervisor.record_violation(self._name)
        if count <= self._supervisor.max_violations:
            return False
        if self._state != "suspended":
            self._state = "suspended"
            self._supervisor.add_event("agent_suspended", agent=self._name)
            self._fail_tasks(REASON_AGENT_SUSPENDED)
        return True

    def _tasks_for_event(self, event: dict[str, Any]) -> tuple[Task | None, Task | None]:
        """由事件推导（事件任务，当前任务）；accept/reject 作用于事件任务，其余作用于当前任务。"""
        if self._tasks is None:
            return None, None
        # 协作请求不把发起方任务变成被请求方的当前任务，也不改变任何一方的任务状态。
        if event.get("event") == "collab_requested":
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

    def _action_context(
        self,
        task: Task | None,
        event: dict[str, Any],
        *,
        collab_request_id: str | None = None,
    ) -> ActionContext:
        agent_states = {name: runner.state for name, runner in self._agent_runners.items()}
        unavailable = frozenset(
            name
            for name, runner in self._agent_runners.items()
            if runner.is_hung() or self._supervisor.is_lost(name)
        )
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
            agents=self._agents,
            max_rejections=self._max_rejections,
            workspace=self._workspace,
            violate=self._on_violation,
            on_task_state=self._supervisor.on_task_state,
            collabs=self._collabs,
            collab_request_id=collab_request_id,
            collab_timeout_s=self._collab_timeout_s,
            clock=self._clock,
            role_capabilities=self._role_capabilities,
            agent_states=agent_states,
            unavailable_agents=unavailable,
            experience=self._experience,
            evolutions=self._evolutions,
        )

    def _mark_busy(self) -> None:
        """本轮有实际工作：置为激活并重置空闲计时（F-LIFE-002）。"""
        self._state = "active"
        self._busy = True
        self._idle_since = None

    def sync_activity(self, has_active_task: bool, now: float) -> None:
        """按“是否仍有接受中/执行中任务”同步生命周期状态。

        - 有任务：保持 ``active`` 并重置空闲计时；
        - 刚从忙碌变为空闲：从当前时刻开始计时；阈值为 0 时立即回到 ``standby``；
        - 正阈值：保持 ``active``，由 ``check_idle`` 在到期后转入 ``standby``；
        - 从未激活或已休眠的 agent 保持 ``standby``，不会被状态重算误唤醒。
        """
        if self._state in {"suspended", "exited"}:
            self._busy = False
            self._idle_since = None
            return
        if has_active_task:
            self._mark_busy()
            return
        if self._busy:
            self._busy = False
            self._idle_since = now
        elif self._state == "active":
            if self._idle_since is None:
                self._idle_since = now
        else:
            self._state = "standby"
            self._idle_since = None
            return
        if self._idle_timeout_s <= 0:
            self._state = "standby"
            self._idle_since = None
            return
        self._state = "active"

    def check_idle(self, now: float) -> bool:
        """空闲到期时转 `待命` 并返回 True；每个空闲段最多触发一次休眠事件。"""
        if (
            self._state != "active"
            or self._busy
            or self._hung
            or self._idle_timeout_s <= 0
            or self._idle_since is None
        ):
            return False
        if now - self._idle_since < self._idle_timeout_s:
            return False
        self._state = "standby"
        self._idle_since = None
        return True

    def refresh_liveness(self, now: float) -> None:
        if self._hung or self._state == "exited":
            return
        self._last_seen = now

    def set_state(self, state: str) -> None:
        self._state = state
        if state != "active":
            self._busy = False
            self._idle_since = None

    def hang(self) -> None:
        self._hung = True
        self._last_seen = self._clock.now()

    def is_hung(self) -> bool:
        return self._hung

    def restart(self) -> None:
        """崩溃后的重启钩子：清掉本轮的临时故障状态，回到待命（F-SUP-007）。"""
        self._hung = False
        self._invalid_count = 0
        self._last_seen = self._clock.now()
        if self._state not in {"suspended", "exited"}:
            self._state = "standby"
            self._busy = False
            self._idle_since = None

    def is_active(self) -> bool:
        return self._state == "active"

    def snapshot(self) -> dict[str, Any]:
        return {
            "role": self._role.name,
            "reports_to": self._role.reports_to,
            "state": self._state,
            "model": self._role.model,
            "duty": self._role.duty,
        }

    def close(self) -> None:
        self._state = "exited"
        self._busy = False
        self._idle_since = None

    def _decision_loop(self) -> DecisionLoop:
        if self._decision_loop_impl is None:
            if self._llm is None:
                raise PlatoonError(
                    ERR_MODEL_UNAVAILABLE,
                    reason=f"未提供模型服务：{self._role.model}",
                )
            self._decision_loop_impl = DecisionLoop(
                self._llm,
                self._role.model,
                duty=self._role.duty,
                tools=tuple(self._role.tools),
                max_invalid_outputs=self._max_invalid_outputs,
            )
        return self._decision_loop_impl


def _collab_request_id(event: dict[str, Any]) -> str | None:
    """从触发本轮的事件里取出待答复协作请求 ID；只在 ``collab_requested`` 轮次有效。"""
    if event.get("event") != "collab_requested":
        return None
    request = event.get("request")
    request_id = request.get("id") if isinstance(request, dict) else None
    return str(request_id) if request_id is not None else None
