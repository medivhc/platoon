"""Org：实现 OrgHandle，持有全部运行时状态，并把人类作为组织根节点。"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from .agent import AgentRunner
from .budget import BudgetBook
from .bus import ChannelBus
from .clock import Clock, RealClock
from .errors import (
    ERR_KB_NOT_FOUND,
    ERR_UNKNOWN_AGENT,
    ERR_UNKNOWN_TASK,
    REASON_ORG_STOPPED,
    TERMINAL_TASK_STATES,
    PlatoonError,
)
from .ids import Ids
from .kb import KnowledgeBase, KnowledgeEntry
from .llm import LLMProvider
from .recorder import Recorder
from .scheduler import Scheduler
from .spec import OrgSpec
from .supervisor import Supervisor
from .task import TaskTable
from .workspace import WorkspaceManager

HUMAN = "human"


class Org:
    """一个运行中（或已停止）的组织。"""

    spec: OrgSpec
    model: Any
    llm: LLMProvider | None
    record_dir: Path
    clock: Clock
    ids: Ids
    recorder: Recorder
    scheduler: Scheduler
    tasks: TaskTable
    bus: ChannelBus
    kb: KnowledgeBase
    budgets: BudgetBook
    supervisor_impl: Supervisor
    workspaces: WorkspaceManager | None
    agents_by_name: dict[str, AgentRunner]

    def __init__(
        self,
        spec: OrgSpec,
        *,
        model: Any,
        llm: LLMProvider | None,
        record_dir: Path,
        replay: bool = False,
    ) -> None:
        self.spec = spec
        self.model = model
        self.llm = llm
        self.record_dir = Path(record_dir)
        self.replay = replay
        self.clock = RealClock()
        self.ids = Ids()
        self.scheduler = Scheduler(self.clock)
        self.tasks = TaskTable()
        self.kb = KnowledgeBase(
            {
                entry.key: KnowledgeEntry(
                    value=copy.deepcopy(entry.value),
                    version=1,
                    owner=entry.owner,
                )
                for entry in spec.knowledge.values()
            }
        )
        self.bus = ChannelBus()
        self.budgets = BudgetBook({name: role.budget for name, role in spec.roles.items()})
        self.agents_by_name = {}
        self._started = False
        self._stopped = False
        self._snapshot: dict[str, Any] = {
            "agents": {},
            "tree": {"name": HUMAN, "children": []},
            "tasks": {},
            "knowledge": {},
            "received": {},
            "budget": {"agents": {}, "total": {"used": 0, "limit": 0}},
        }
        self.scheduler.event_handler = self._handle_event
        self._build_runtime()

    # ---- 组织与生命周期 ------------------------------------------------
    def start(self) -> None:
        if self._started:
            return
        self._publish_snapshot()
        self.scheduler.start()
        self._started = True

    def agents(self) -> dict[str, dict[str, Any]]:
        return copy.deepcopy(self._snapshot["agents"])

    def tree(self) -> dict[str, Any]:
        return copy.deepcopy(self._snapshot["tree"])

    def stop(self) -> None:
        if self._stopped:
            return
        self.scheduler.call(self._stop)
        self.scheduler.stop()

    # ---- 任务 ----------------------------------------------------------
    def submit(self, goal: str, acceptance: str, to: str) -> str:
        if to not in self.agents_by_name:
            raise PlatoonError(ERR_UNKNOWN_AGENT, reason=f"未定义角色 {to}")
        return self.scheduler.call(lambda: self._submit(goal, acceptance, to))

    def task(self, task_id: str) -> dict[str, Any]:
        try:
            return copy.deepcopy(self._snapshot["tasks"][task_id])
        except KeyError:
            raise PlatoonError(ERR_UNKNOWN_TASK, reason=f"未定义任务 {task_id}") from None

    def cancel(self, task_id: str) -> None:
        self.scheduler.call(lambda: self._cancel(task_id))

    # ---- 监督与人工接管 ------------------------------------------------
    def supervisor(self) -> dict[str, Any]:
        raise NotImplementedError("Org.supervisor 尚未实现")

    def takeover(self, task_id: str, decision: str, payload: Any = None) -> None:
        raise NotImplementedError("Org.takeover 尚未实现")

    def violations(self, agent: str) -> int:
        raise NotImplementedError("Org.violations 尚未实现")

    # ---- 频道、知识、预算 ----------------------------------------------
    def publish(self, channel: str, body: Any) -> None:
        self.scheduler.call(lambda: self._publish(channel, body))

    def received(self, agent: str) -> list[dict[str, Any]]:
        return copy.deepcopy(self._snapshot["received"].get(agent, []))

    def kb_get(self, key: str) -> dict[str, Any]:
        try:
            return copy.deepcopy(self._snapshot["knowledge"][key])
        except KeyError:
            raise PlatoonError(ERR_KB_NOT_FOUND, reason=f"未定义共享知识 {key}") from None

    def budget(self, agent: str | None = None) -> dict[str, int]:
        snapshot = self._snapshot["budget"]
        if agent is None:
            return copy.deepcopy(snapshot["total"])
        try:
            return copy.deepcopy(snapshot["agents"][agent])
        except KeyError:
            raise PlatoonError(ERR_UNKNOWN_AGENT, reason=f"未定义角色 {agent}") from None

    # ---- 录制 ----------------------------------------------------------
    def export_recording(self, path: Path) -> Path:
        raise NotImplementedError("Org.export_recording 尚未实现")

    # ---- 调度线程内部 --------------------------------------------------
    def _run_loop(self) -> None:
        raise NotImplementedError("Org._run_loop 尚未实现")

    def _handle_event(self, event: dict[str, Any]) -> None:
        target = event["target"]
        runner = self.agents_by_name.get(target)
        if runner is not None:
            runner.run_turn(event["payload"])
        self._recompute_agent_states()
        self._publish_snapshot()

    def _handle_command(self, command: Any) -> Any:
        raise NotImplementedError("Org._handle_command 尚未实现")

    def _notify(self, target: str, event: dict[str, Any]) -> None:
        self.scheduler.post_event({"target": target, "payload": event})

    def _publish_snapshot(self) -> None:
        agents = {name: runner.snapshot() for name, runner in self.agents_by_name.items()}
        self._snapshot = {
            "agents": agents,
            "tree": {
                "name": HUMAN,
                "children": [self._tree_node(name) for name in self.spec.top_level_roles()],
            },
            "tasks": {task.id: task.snapshot() for task in self.tasks.all_tasks()},
            "knowledge": self.kb.snapshot(),
            "received": self.bus.received_all(),
            "budget": {
                "agents": {name: self.budgets.for_agent(name) for name in self.spec.roles},
                "total": self.budgets.total(),
            },
        }

    def _recompute_agent_states(self) -> None:
        tasks = self.tasks.all_tasks()
        for name, runner in self.agents_by_name.items():
            if runner.state in {"suspended", "exited"}:
                continue
            active = any(task.assignee == name and task.state in {"accepted", "running"} for task in tasks)
            runner.set_state("active" if active else "standby")

    def _build_runtime(self) -> None:
        for name, role in self.spec.roles.items():
            for pattern in role.subscribe:
                self.bus.subscribe(name, pattern)

        for name, role in self.spec.roles.items():
            self.agents_by_name[name] = AgentRunner(
                name=name,
                role=role,
                model=self.model,
                llm=self.llm,
                budget=self.budgets,
                workspace=None,
                clock=self.clock,
                supervisor=None,  # type: ignore[arg-type]  # W-24 负责监督者
                recorder=None,  # type: ignore[arg-type]  # W-30 负责录制
                tasks=self.tasks,
                ids=self.ids,
                kb=self.kb,
                subordinates=frozenset(self.spec.subordinates(name)),
                notify=self._notify,
                max_rejections=self.spec.supervision.max_rejections,
            )

    def _submit(self, goal: str, acceptance: str, to: str) -> str:
        task = self.tasks.create(
            task_id=self.ids.next_task(),
            issuer=HUMAN,
            assignee=to,
            goal=goal,
            acceptance=acceptance,
        )
        self._notify(to, task.observation("task_assigned"))
        self._publish_snapshot()
        return task.id

    def _cancel(self, task_id: str) -> None:
        for task in self.tasks.cancel(task_id):
            self._notify(task.assignee, task.observation("task_cancelled"))
        self._publish_snapshot()

    def _publish(self, channel: str, body: Any) -> None:
        self.bus.publish(channel, body)
        self._publish_snapshot()

    def _stop(self) -> None:
        if self._stopped:
            return
        for task in self.tasks.non_terminal():
            if task.state in TERMINAL_TASK_STATES:
                continue
            for cancelled in self.tasks.cancel(task.id, reason=REASON_ORG_STOPPED):
                self._notify(cancelled.assignee, cancelled.observation("task_cancelled"))
        for runner in self.agents_by_name.values():
            runner.set_state("exited")
        self._stopped = True
        self._publish_snapshot()

    def _tree_node(self, name: str) -> dict[str, Any]:
        runner = self.agents_by_name[name]
        return {
            "name": name,
            "state": runner.state,
            "children": [self._tree_node(child) for child in self.spec.subordinates(name)],
        }
