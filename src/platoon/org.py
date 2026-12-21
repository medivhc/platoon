"""Org：实现 OrgHandle，持有全部运行时状态，并把人类作为组织根节点。"""

from __future__ import annotations

import copy
from dataclasses import replace
from pathlib import Path
from typing import Any

from .agent import AgentRunner
from .alerts import evaluate_alerts
from .budget import BudgetBook
from .bus import ChannelBus
from .clock import Clock, LogicalClock, RealClock
from .collab import REASON_TIMEOUT, CollabTable
from .errors import (
    ERR_INVALID_RECORDING,
    ERR_INVALID_REQUEST,
    ERR_INVALID_STATE,
    ERR_KB_NOT_FOUND,
    ERR_TASK_ALREADY_ENDED,
    ERR_UNKNOWN_AGENT,
    ERR_UNKNOWN_TASK,
    REASON_AGENT_CRASHED,
    REASON_ASSIGNEE_LOST,
    REASON_ORG_STOPPED,
    TERMINAL_TASK_STATES,
    PlatoonError,
)
from .experience import ExperienceBook, select_experiences
from .ids import Ids
from .kb import KnowledgeBase, KnowledgeEntry
from .llm import LLMProvider
from .membership import (
    ACTION_CANCEL_TASK,
    ACTION_PUBLISH,
    ACTION_SUBMIT_TASK,
    ACTION_TAKEOVER_TASK,
    ACTION_VIEW_ORG,
    MemberRegistry,
)
from .ratelimit import RateLimiter
from .recorder import Recorder
from .scheduler import Scheduler
from .spec import OrgSpec
from .supervisor import Supervisor
from .task import DEFAULT_PRIORITY, TaskTable, deadline_timestamp, normalize_deadline, normalize_priority
from .tracing import collect_trace, stage_end, stage_start
from .tracing import emit as trace_emit
from .workspace import WorkspaceManager

HUMAN = "human"

# 审批项的下一步动作；API 与交互式 shell 共用，避免两处提示漂移。
_APPROVAL_ACTIONS: list[dict[str, Any]] = [
    {"decision": "continue", "requires_payload": True, "description": "给出指示后继续"},
    {"decision": "deliver", "requires_payload": True, "description": "直接交付人工结果"},
    {"decision": "cancel", "requires_payload": False, "description": "取消该任务"},
]


def _task_order(task_id: str) -> tuple[int, str]:
    suffix = task_id[1:] if task_id.startswith("t") else task_id
    return (int(suffix), task_id) if suffix.isdigit() else (1 << 60, task_id)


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
    experience_book: ExperienceBook
    bus: ChannelBus
    kb: KnowledgeBase
    budgets: BudgetBook
    supervisor_impl: Supervisor
    workspaces: WorkspaceManager | None
    agents_by_name: dict[str, AgentRunner]
    rate_limiter: RateLimiter | None
    membership: MemberRegistry
    collabs: CollabTable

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
        self.clock = LogicalClock() if replay else RealClock()
        self.ids = Ids()
        self.recorder = Recorder(spec.to_dict())
        seed = {
            name: {"role": member.role, "display_name": member.display_name}
            for name, member in spec.members.items()
        }
        self.membership = MemberRegistry(seed, store=self.record_dir / "members.json")
        self.membership.record_system("org.launch", spec.name, {"roles": len(spec.roles)})
        self.scheduler = Scheduler(self.clock)
        self.collabs = CollabTable()
        self.experience_book = ExperienceBook()
        self.tasks = TaskTable(self.recorder, self.experience_book)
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
        self.supervisor_impl = Supervisor(
            heartbeat_timeout_s=spec.supervision.heartbeat_timeout_s,
            max_rejections=spec.supervision.max_rejections,
            max_violations=spec.supervision.max_violations,
            max_invalid_outputs=spec.supervision.max_invalid_outputs,
        )
        # 回放必须完整重放录制里的每个历史请求，不能因为限流丢请求。
        self.rate_limiter = None if replay else RateLimiter(spec.rate_limit, self.clock)
        self.workspaces = None
        if spec.workspace is not None and not replay:
            self.workspaces = WorkspaceManager(
                repo=spec.workspace.repo,
                root=self.record_dir / "workspaces" / _safe_name(spec.name),
            )
        self.agents_by_name = {}
        self._started = self._stopped = False
        self._stop_hooks: list[Any] = []
        # 回放时由 Replayer 预置录制中的人类操作；在录制记录的输入边界注入。
        self._replay_actions: list[dict[str, Any]] = []
        self._replay_action_index = 0
        # 回放时按录制里实际发生的超时答复顺序触发，避免录制终点仍 pending 的请求
        # 被回放凭空超时，或同一逻辑时刻批量超时打乱消息顺序。
        self._replay_timeout_ids: list[str] = []
        self._replay_timeout_index = 0
        # 每个任务只在其 revision 变化时重新生成快照；长会话/大量历史任务下，避免
        # 每条事件都深拷贝全部任务造成 O(任务数) 的重复开销。
        self._task_snapshots: dict[str, tuple[int, dict[str, Any]]] = {}
        self._snapshot: dict[str, Any] = {
            "agents": {},
            "tree": {"name": HUMAN, "children": []},
            "tasks": {},
            "knowledge": {},
            "received": {},
            "budget": {"agents": {}, "total": {"used": 0, "limit": 0}},
            "usage": {
                "agents": {name: self.budgets.detail_for_agent(name) for name in self.spec.roles},
                "total": self.budgets.detail_total(),
            },
            "supervisor": {"state": "normal", "reason": None, "task": None, "events": []},
            "violations": {},
            "experiences": [],
        }
        self.scheduler.event_handler = self._handle_event
        self.scheduler.tick_handler = self._on_tick
        self.scheduler.panic_handler = self._on_scheduler_panic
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

    def tasks_snapshot(self) -> dict[str, dict[str, Any]]:
        return copy.deepcopy(self._snapshot["tasks"])

    def add_stop_hook(self, hook: Any) -> None:
        """注册 stop() 完成后执行的一次性清理钩子（用于回放的临时目录）。"""
        if self._stopped:
            hook()
            return
        self._stop_hooks.append(hook)

    def stop(self) -> None:
        if self._stopped:
            return
        try:
            if self.scheduler.is_running():
                self.scheduler.call(self._stop)
            else:
                self._stop()
            self.scheduler.stop()
        finally:
            hooks, self._stop_hooks = self._stop_hooks, []
            for hook in hooks:
                hook()

    # ---- 任务 ----------------------------------------------------------
    def submit(
        self,
        goal: str,
        acceptance: str,
        to: str,
        *,
        actor: str | None = None,
        priority: Any = DEFAULT_PRIORITY,
        deadline: Any = None,
    ) -> str:
        if not isinstance(goal, str) or not goal.strip():
            raise PlatoonError(ERR_INVALID_REQUEST, reason="goal 必须是非空字符串")
        priority_value = normalize_priority(priority)
        deadline_value = normalize_deadline(deadline)
        if to not in self.agents_by_name:
            raise PlatoonError(ERR_UNKNOWN_AGENT, reason=f"未定义角色 {to}")
        actor_name = self.membership.require(actor, ACTION_SUBMIT_TASK, target=to)
        self._require_running()
        self._acquire_request()
        return self.scheduler.call(
            lambda: self._submit(
                goal,
                acceptance,
                to,
                actor=actor_name,
                priority=priority_value,
                deadline=deadline_value,
            )
        )

    def task(self, task_id: str) -> dict[str, Any]:
        try:
            return copy.deepcopy(self._snapshot["tasks"][task_id])
        except KeyError:
            raise PlatoonError(ERR_UNKNOWN_TASK, reason=f"未定义任务 {task_id}") from None

    def cancel(self, task_id: str, *, actor: str | None = None) -> None:
        task = self.task(task_id)
        actor_name = self.membership.require(
            actor,
            ACTION_CANCEL_TASK,
            owner=task.get("issuer"),
            target=task_id,
        )
        self._require_running()
        self._acquire_request()
        self.scheduler.call(lambda: self._cancel(task_id, actor=actor_name))

    # ---- 监督与人工接管 ------------------------------------------------
    def supervisor(self) -> dict[str, Any]:
        return copy.deepcopy(self._snapshot["supervisor"])

    def takeover(
        self,
        task_id: str,
        decision: str,
        payload: Any = None,
        *,
        actor: str | None = None,
    ) -> None:
        if decision not in {"continue", "deliver", "cancel"}:
            raise PlatoonError(ERR_INVALID_STATE, reason=f"未知接管决策 {decision}")
        # 与 HTTP 渠道共用同一套 payload 规则，避免 Python 调用继续执行空指示
        # 或把 deliver(None) 悄悄包装成 {"value": None}（P65-05）。
        if decision in {"continue", "deliver"} and payload is None:
            raise PlatoonError(ERR_INVALID_REQUEST, reason=f"decision {decision} 需要 payload")
        if decision == "continue" and (not isinstance(payload, str) or not payload.strip()):
            raise PlatoonError(ERR_INVALID_REQUEST, reason="continue 的 payload 必须是非空字符串")
        actor_name = self.membership.require(actor, ACTION_TAKEOVER_TASK, target=task_id)
        self._require_running()
        self._acquire_request()
        self.scheduler.call(lambda: self._takeover(task_id, decision, payload, actor=actor_name))

    def violations(self, agent: str) -> int:
        return int(self._snapshot["violations"].get(agent, 0))

    def approvals(self) -> list[dict[str, Any]]:
        """返回所有等待人工接管的任务，按任务创建顺序排列。

        每项在任务快照之外附带 ``reason``（进入审批的原因摘要）与 ``actions``
        （``continue`` / ``deliver`` / ``cancel`` 三种决策及是否需要 payload），
        便于 CLI、HTTP 客户端或其他 UI 直接渲染审批下一步。
        """
        waiting: list[dict[str, Any]] = []
        for task in self._snapshot["tasks"].values():
            if task.get("state") != "awaiting_human":
                continue
            item = copy.deepcopy(task)
            item["reason"] = self._approval_reason_locked(str(item.get("id", "")), item)
            item["actions"] = copy.deepcopy(_APPROVAL_ACTIONS)
            waiting.append(item)
        waiting.sort(key=lambda task: _task_order(str(task.get("id", ""))))
        return waiting

    def _approval_reason_locked(self, task_id: str, task: dict[str, Any]) -> str:
        """构造审批原因摘要；不改变任务快照本身。"""
        try:
            stored = self.tasks.get(task_id)
        except PlatoonError:
            stored = None
        reasons = list(getattr(stored, "rejection_reasons", []) or [])
        rejections = int(task.get("rejections", len(reasons)) or 0)
        if reasons:
            return (
                f"连续打回 {rejections} 次（上限 {self.supervisor_impl.max_rejections}），"
                f"最近一次：{reasons[-1]}"
            )
        failure = task.get("failure_reason")
        if failure:
            return str(failure)
        return "等待人工接管"

    # ---- 频道、知识、预算 ----------------------------------------------
    def publish(self, channel: str, body: Any, *, actor: str | None = None) -> None:
        actor_name = self.membership.require(actor, ACTION_PUBLISH, target=channel)
        self._require_running()
        self._acquire_request()
        self.scheduler.call(lambda: self._publish(channel, body, actor=actor_name))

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

    def usage(self, agent: str | None = None) -> dict[str, int | float]:
        """预算与用量明细（F-BUDGET-004）；``budget()`` 保持旧的 used/limit 形状。"""
        snapshot = self._snapshot["usage"]
        if agent is None:
            return copy.deepcopy(snapshot["total"])
        try:
            return copy.deepcopy(snapshot["agents"][agent])
        except KeyError:
            raise PlatoonError(ERR_UNKNOWN_AGENT, reason=f"未定义角色 {agent}") from None

    def experiences(self, agent: str | None = None) -> list[dict[str, Any]]:
        return select_experiences(self._snapshot.get("experiences", []), agent, self.spec.roles)

    def metrics(self) -> dict[str, Any]:
        """聚合任务、审批、角色、预算与监督状态，供 HTTP UI/API 和外部采集器读取。

        只暴露计数与稳定状态，不返回任务目标、交付物或模型上下文；审批部分只给待审批
        数量、打回总数与任务 ID，详细原因仍通过 ``GET /approvals`` 获取。
        """
        tasks = self._snapshot["tasks"]
        states: dict[str, int] = {}
        for task in tasks.values():
            state = str(task.get("state") or "unknown")
            states[state] = states.get(state, 0) + 1
        terminal = {state: states.get(state, 0) for state in sorted(TERMINAL_TASK_STATES)}
        terminal_total = sum(terminal.values())
        failed = terminal.get("failed", 0)

        approvals = self.approvals()
        agents = self._snapshot["agents"]
        agent_states: dict[str, int] = {}
        for agent in agents.values():
            state = str(agent.get("state") or "unknown")
            agent_states[state] = agent_states.get(state, 0) + 1

        supervisor = self.supervisor()
        metrics: dict[str, Any] = {
            "tasks": {
                "total": len(tasks),
                "non_terminal": len(tasks) - terminal_total,
                "by_state": dict(sorted(states.items())),
                "terminal": terminal,
                "failure_ratio": failed / terminal_total if terminal_total else 0.0,
            },
            "approvals": {
                "pending": len(approvals),
                "rejections": sum(int(item.get("rejections", 0) or 0) for item in approvals),
                "task_ids": [str(item.get("id", "")) for item in approvals],
            },
            "agents": {
                "total": len(agents),
                "by_state": dict(sorted(agent_states.items())),
            },
            "budget": self.usage(),
            "supervisor": {"state": supervisor.get("state"), "task": supervisor.get("task")},
        }
        metrics["alerts"] = evaluate_alerts(metrics)
        return metrics

    # ---- 成员、角色与审计 ----------------------------------------------
    def members(self, *, actor: str | None = None) -> dict[str, dict[str, Any]]:
        return self.membership.members(actor=actor)

    def members_page(
        self,
        *,
        actor: str | None = None,
        role: str | None = None,
        query: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> dict[str, Any]:
        return self.membership.members_page(
            actor=actor,
            role=role,
            query=query,
            limit=limit,
            offset=offset,
        )

    def invitation(self, token: str) -> dict[str, Any]:
        """用邀请 token 查询接受页所需信息。"""
        return self.membership.invitation(token)

    def member(self, name: str, *, actor: str | None = None) -> dict[str, Any]:
        return self.membership.member(name, actor=actor)

    def whoami(self, *, actor: str | None = None) -> dict[str, Any]:
        actor_name = self.membership.require(actor, ACTION_VIEW_ORG)
        return self.membership.member(actor_name, actor=actor_name)

    def invite_member(
        self,
        name: str,
        role: str = "member",
        *,
        actor: str | None = None,
        ttl_seconds: float | None = None,
    ) -> dict[str, Any]:
        return self.membership.invite(name, role, actor=actor, ttl_seconds=ttl_seconds)

    def accept_invitation(self, token: str, *, actor: str | None = None) -> dict[str, Any]:
        return self.membership.accept_invitation(token, actor=actor)

    def revoke_invitation(self, token: str, *, actor: str | None = None) -> dict[str, Any]:
        return self.membership.revoke_invitation(token, actor=actor)

    def remove_member(self, name: str, *, actor: str | None = None) -> dict[str, Any]:
        return self.membership.remove(name, actor=actor)

    def set_member_role(self, name: str, role: str, *, actor: str | None = None) -> dict[str, Any]:
        return self.membership.set_role(name, role, actor=actor)

    def invitations(
        self,
        *,
        actor: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        return self.membership.list_invitations(actor=actor, status=status)

    def audit_log(
        self,
        *,
        actor: str | None = None,
        action: str | None = None,
        actor_filter: str | None = None,
        target: str | None = None,
        outcome: str | None = None,
        since: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        return self.membership.audit_log(
            actor=actor,
            action=action,
            actor_filter=actor_filter,
            target=target,
            outcome=outcome,
            since=since,
            limit=limit,
        )

    def permission_matrix(self, *, actor: str | None = None) -> dict[str, Any]:
        return self.membership.permission_matrix(actor=actor)

    # ---- 录制 ----------------------------------------------------------
    def export_recording(self, path: Path) -> Path:
        def _export() -> Path:
            metadata = {
                "tasks": {task.id: task.snapshot() for task in self.tasks.all_tasks()},
                "budget": {
                    "agents": {name: self.budgets.for_agent(name) for name in self.spec.roles},
                    "total": self.budgets.total(),
                },
                "trace": collect_trace(
                    {"engine": (self.spec.engine.trace_dir if self.spec.engine is not None else None)}
                ),
            }
            return self.recorder.export(path, metadata=metadata)

        if self.scheduler.is_running():
            return self.scheduler.call(_export)
        return _export()

    # ---- 回放 ----------------------------------------------------------
    def set_replay_actions(self, actions: list[dict[str, Any]]) -> None:
        """预置录制中的人类操作；只允许在 start() 前调用。"""
        self._replay_actions = list(actions)
        self._replay_action_index = 0

    def set_replay_timeout_ids(self, request_ids: list[str]) -> None:
        """预置录制中按顺序发生超时拒绝的协作请求 ID；只允许在 start() 前调用。"""
        self._replay_timeout_ids = list(request_ids)
        self._replay_timeout_index = 0

    def has_pending_replay_timeouts(self) -> bool:
        """回放中是否还有按录制应当触发但尚未触发的超时请求。"""
        for request_id in self._replay_timeout_ids[self._replay_timeout_index :]:
            request = self.collabs.find(request_id)
            if request is not None and request.status == "pending":
                return True
        return False

    def replay_actions_done(self) -> bool:
        return self._replay_action_index >= len(self._replay_actions)

    def next_replay_action_seq(self) -> int | None:
        """回放内部：下一个待注入人类操作的 ``after_seq``；没有则返回 None。"""
        if self._replay_action_index >= len(self._replay_actions):
            return None
        return int(self._replay_actions[self._replay_action_index].get("after_seq", 0))

    # ---- 调度线程内部 --------------------------------------------------
    def _handle_event(self, event: dict[str, Any]) -> None:
        # 回放与真实运行使用同一套输入序号，才能按 after_seq 还原人类操作位置。
        self.recorder.next_input_seq()
        target = event["target"]
        runner = self.agents_by_name.get(target)
        if runner is not None:
            task_id = _event_task_id(event["payload"])
            try:
                runner.run_turn(event["payload"])
            except Exception as exc:
                self._recover_agent_crash(runner, task_id, exc)
        self._recompute_agent_states()
        self._publish_snapshot()

    def _recover_agent_crash(self, runner: AgentRunner, task_id: str | None, exc: Exception) -> None:
        """捕获单个 agent 的未处理异常：失败当前任务、记录事件、调用重启钩子。"""
        detail = f"{type(exc).__name__}: {exc}"
        self.supervisor_impl.add_event("agent_crashed", agent=runner.name, task=task_id, reason=detail)
        if task_id is not None:
            try:
                task = self.tasks.get(task_id)
            except PlatoonError:
                task = None
            # 只失败仍在执行中的任务；delivered/awaiting_human 等状态不能直接转 failed。
            if task is not None and task.state in {"accepted", "running"}:
                failed = self.tasks.fail(task.id, REASON_AGENT_CRASHED)
                if failed.issuer not in {None, HUMAN}:
                    self._notify(str(failed.issuer), failed.observation("task_failed"))
        runner.restart()
        self.supervisor_impl.add_event("agent_restarted", agent=runner.name, task=task_id)

    def _on_scheduler_panic(self, phase: str, exc: BaseException) -> None:
        """调度线程兜底捕获：记录事件后继续运行，避免一次异常拖垮整个组织。"""
        self.supervisor_impl.add_event(
            "scheduler_panic",
            reason=f"{phase}: {type(exc).__name__}: {exc}",
        )
        self._publish_snapshot()

    def _on_tick(self) -> None:
        if self._stopped or not self._started:
            return
        self._apply_replay_actions()
        if self._stopped:
            return
        if self.replay and self.collabs.pending() and not self.scheduler.has_pending_inputs():
            self._fire_replay_timeout()
        now = self.clock.now()
        for runner in self.agents_by_name.values():
            runner.refresh_liveness(now)
        changed = False if self.replay else self._expire_collaborations(now)
        lost = self.supervisor_impl.check_heartbeats(self.agents_by_name, now)
        for name in lost:
            for task in list(self.tasks.all_tasks()):
                if task.assignee != name or task.state not in {"accepted", "running"}:
                    continue
                failed = self.tasks.fail(task.id, REASON_ASSIGNEE_LOST)
                if failed.issuer not in {None, HUMAN}:
                    self._notify(str(failed.issuer), failed.observation("task_failed"))
                changed = True
        if changed:
            self._recompute_agent_states()
        # F-LIFE-002：空闲到期回待命，并在监督事件里记录一次 agent_slept。
        slept = False
        for runner in self.agents_by_name.values():
            if runner.check_idle(now):
                self.supervisor_impl.add_event("agent_slept", agent=runner.name)
                slept = True
        if slept:
            self._recompute_agent_states()
        if changed or slept:
            self._publish_snapshot()

    def _expire_collaborations(self, now: float) -> bool:
        """超时未答复的协作请求自动转为拒绝，并通知发起方。"""
        changed = False
        for request in self.collabs.due(now):
            self._expire_collaboration(request)
            changed = True
        return changed

    def _fire_replay_timeout(self) -> None:
        """按录制记录的顺序触发下一条确实发生过的协作超时，并推进逻辑时钟。"""
        while self._replay_timeout_index < len(self._replay_timeout_ids):
            request_id = self._replay_timeout_ids[self._replay_timeout_index]
            self._replay_timeout_index += 1
            request = self.collabs.find(request_id)
            if request is None or request.status != "pending":
                continue
            if isinstance(self.clock, LogicalClock) and request.deadline > self.clock.now():
                self.clock.set(request.deadline)
            self._expire_collaboration(request)
            return

    def _expire_collaboration(self, request: Any) -> None:
        answered = self.collabs.mark(
            request.id,
            status="rejected",
            response=None,
            reason=REASON_TIMEOUT,
        )
        snapshot = answered.snapshot()
        updated = self.tasks.update_collaboration(
            request.task,
            request.id,
            status="rejected",
            response=None,
            reason=REASON_TIMEOUT,
        )
        self._notify(
            request.requester,
            {"event": "collab_answered", "task": updated.snapshot(), "request": snapshot},
        )

    def _apply_replay_actions(self) -> None:
        """在录制的 ``after_seq`` 边界注入人类操作；每个 tick 最多推进到当前序号。"""
        while self._replay_action_index < len(self._replay_actions):
            action = self._replay_actions[self._replay_action_index]
            after_seq = int(action.get("after_seq", 0))
            if after_seq > self.recorder.current_seq():
                return
            self._replay_action_index += 1
            self._apply_replay_action(action)

    def _apply_replay_action(self, action: dict[str, Any]) -> None:
        kind = action.get("action")
        payload = action.get("payload") or {}
        if not isinstance(payload, dict):
            raise PlatoonError(ERR_INVALID_RECORDING, reason=f"回放操作 {kind} 的 payload 不是对象")
        # 旧录制没有 actor 字段，退回默认 owner；新录制保留原成员，避免任务归属分叉。
        recorded_actor = action.get("actor")
        actor = str(recorded_actor) if recorded_actor else self.membership.default_actor
        if kind == "submit":
            self._submit(
                str(payload["goal"]),
                str(payload["acceptance"]),
                str(payload["to"]),
                actor=actor,
                priority=payload.get("priority", DEFAULT_PRIORITY),
                deadline=payload.get("deadline"),
            )
        elif kind == "publish":
            self._publish(str(payload["channel"]), payload.get("body"), actor=actor)
        elif kind == "cancel":
            self._cancel(str(payload["task"]), actor=actor)
        elif kind == "takeover":
            self._takeover(
                str(payload["task"]),
                str(payload["decision"]),
                payload.get("payload"),
                actor=actor,
            )
        elif kind == "stop":
            self._stop()
        else:
            raise PlatoonError(ERR_INVALID_RECORDING, reason=f"回放遇到未知人类操作：{kind!r}")

    def _notify(self, target: str, event: dict[str, Any]) -> None:
        task = event.get("task")
        task_id = task.get("id") if isinstance(task, dict) else None
        priority = DEFAULT_PRIORITY
        deadline: float | None = None
        if isinstance(task, dict):
            priority = normalize_priority(task.get("priority", DEFAULT_PRIORITY))
            deadline = deadline_timestamp(task.get("deadline"))
        self.recorder.record_message(
            source=_event_source(event),
            target=target,
            event=str(event.get("event", "")),
            task=task_id,
            payload=event,
        )
        self.scheduler.post_event(
            {"target": target, "payload": event},
            priority=priority,
            deadline=deadline,
        )

    def _notify_cancelled_issuer(self, task: Any) -> None:
        """子任务被取消时通知发起方 agent；人类/成员发起方不需要投递。"""
        if task.issuer in {None, HUMAN} or task.issuer not in self.agents_by_name:
            return
        self._notify(str(task.issuer), task.observation("task_cancelled"))

    def _publish_snapshot(self) -> None:
        agents = {name: runner.snapshot() for name, runner in self.agents_by_name.items()}
        all_tasks = self.tasks.all_tasks()
        self._snapshot = {
            "agents": agents,
            "tree": {
                "name": HUMAN,
                "children": [self._tree_node(name) for name in self.spec.top_level_roles()],
            },
            "tasks": {task.id: self._task_snapshot(task) for task in all_tasks},
            "knowledge": self.kb.snapshot(),
            "received": self.bus.received_all(),
            "budget": {
                "agents": {name: self.budgets.for_agent(name) for name in self.spec.roles},
                "total": self.budgets.total(),
            },
            "usage": {
                "agents": {name: self.budgets.detail_for_agent(name) for name in self.spec.roles},
                "total": self.budgets.detail_total(),
            },
            "supervisor": self.supervisor_impl.snapshot(all_tasks),
            "violations": {name: self.supervisor_impl.violations(name) for name in self.spec.roles},
            "experiences": self.experience_book.snapshot(),
        }

    def _task_snapshot(self, task: Any) -> dict[str, Any]:
        cached = self._task_snapshots.get(task.id)
        if cached is not None and cached[0] == task.revision:
            return cached[1]
        snapshot = task.snapshot()
        self._task_snapshots[task.id] = (task.revision, snapshot)
        return snapshot

    def _recompute_agent_states(self) -> None:
        tasks = self.tasks.all_tasks()
        now = self.clock.now()
        for name, runner in self.agents_by_name.items():
            if runner.state in {"suspended", "exited"}:
                continue
            active = any(task.assignee == name and task.state in {"accepted", "running"} for task in tasks)
            runner.sync_activity(active, now)

    def _build_runtime(self) -> None:
        for name, role in self.spec.roles.items():
            for pattern in role.subscribe:
                self.bus.subscribe(name, pattern)

        workspaces: dict[str, Any] = {}
        if self.workspaces is not None and self.spec.workspace is not None:
            workspaces = self.workspaces.create_all(self.spec.name, list(self.spec.roles))
            for workspace in workspaces.values():
                workspace.test_command = self.spec.workspace.test
                workspace.test_shell = self.spec.workspace.shell

        for name, role in self.spec.roles.items():
            # F-AGENT-002：角色可以写档位名；运行时用解析后的实际模型，agents() 里
            # 看到的是当前生效的模型，换档位只改声明里的 models 一处。
            effective = replace(role, model=self.spec.model_for(name))
            self.agents_by_name[name] = AgentRunner(
                name=name, role=effective,
                model=self.model,
                llm=self.llm,
                budget=self.budgets,
                workspace=workspaces.get(name),
                clock=self.clock,
                supervisor=self.supervisor_impl,
                recorder=self.recorder,
                tasks=self.tasks,
                ids=self.ids, bus=self.bus,
                kb=self.kb,
                experience=self.experience_book,
                subordinates=frozenset(self.spec.subordinates(name)),
                agents=frozenset(self.spec.roles),
                notify=self._notify,
                max_rejections=self.spec.supervision.max_rejections,
                max_invalid_outputs=self.spec.supervision.max_invalid_outputs,
                idle_timeout_s=self.spec.effective_idle_timeout_s(name),
                collabs=self.collabs,
                collab_timeout_s=self.spec.supervision.collab_timeout_s,
                replay=self.replay,
                role_capabilities={n: r.capabilities for n, r in self.spec.roles.items()},
                agent_runners=self.agents_by_name,
            )

    def _require_running(self) -> None:
        """停止后拒绝改变组织状态的操作，返回稳定错误而不是调度器内部异常。"""
        if self._stopped:
            raise PlatoonError(ERR_INVALID_STATE, reason="组织已停止")

    def _acquire_request(self) -> None:
        if self.rate_limiter is not None:
            self.rate_limiter.acquire()

    def _record_human_action(self, action: str, payload: Any, *, actor: str | None = None) -> None:
        """记录人类操作在输入序列中的位置，并推进输入序号。"""
        self.recorder.record_human_action(
            action=action,
            payload=payload,
            after_seq=self.recorder.current_seq(),
            actor=actor,
        )
        self.recorder.next_input_seq()

    def _submit(
        self,
        goal: str,
        acceptance: str,
        to: str,
        *,
        actor: str = HUMAN,
        priority: Any = DEFAULT_PRIORITY,
        deadline: Any = None,
    ) -> str:
        priority_value = normalize_priority(priority)
        deadline_value = normalize_deadline(deadline)
        started = stage_start("submit", to=to)
        payload: dict[str, Any] = {"goal": goal, "acceptance": acceptance, "to": to}
        # 只记录非默认调度字段，旧录制的 submit payload 保持不变，回放时缺省即默认。
        if priority_value != DEFAULT_PRIORITY:
            payload["priority"] = priority_value
        if deadline_value is not None:
            payload["deadline"] = deadline_value
        self._record_human_action("submit", payload, actor=actor)
        task = self.tasks.create(
            task_id=self.ids.next_task(),
            issuer=actor,
            assignee=to,
            goal=goal,
            acceptance=acceptance,
            priority=priority_value,
            deadline=deadline_value,
        )
        trace_emit(
            "task.dispatch",
            task=task.id,
            source=HUMAN,
            target=to,
            goal_len=len(goal),
        )
        self._notify(to, task.observation("task_assigned"))
        self.membership.record(
            actor,
            ACTION_SUBMIT_TASK,
            task.id,
            detail={"to": to, "goal_len": len(goal)},
        )
        self._publish_snapshot()
        stage_end("submit", started, task=task.id, to=to)
        return task.id

    def _cancel(self, task_id: str, *, actor: str = HUMAN) -> None:
        # 先校验再录制：失败的人类操作不能写进录像，否则回放会重放一个从未生效的输入。
        task = self.tasks.get(task_id)
        if task.state in TERMINAL_TASK_STATES:
            raise PlatoonError(ERR_TASK_ALREADY_ENDED, reason=f"任务 {task_id} 已结束")
        self._record_human_action("cancel", {"task": task_id}, actor=actor)
        cancelled = self.tasks.cancel(task_id)
        for item in cancelled:
            self._notify(item.assignee, item.observation("task_cancelled"))
        self._notify_cancelled_issuer(task)
        self.membership.record(
            actor,
            ACTION_CANCEL_TASK,
            task_id,
            detail={"cancelled": [task.id for task in cancelled]},
        )
        self._publish_snapshot()

    def _takeover(self, task_id: str, decision: str, payload: Any, *, actor: str = HUMAN) -> None:
        # 同 _cancel：只有确实生效的接管才进入录制；非法决策、未知任务或非审批任务
        # 只返回错误，不污染 human_actions。
        task = self.tasks.get(task_id)
        if decision not in {"continue", "deliver", "cancel"}:
            raise PlatoonError(ERR_INVALID_STATE, reason=f"未知接管决策 {decision}")
        if task.state in TERMINAL_TASK_STATES:
            raise PlatoonError(ERR_TASK_ALREADY_ENDED, reason=f"任务 {task_id} 已结束")
        if task.state != "awaiting_human":
            raise PlatoonError(ERR_INVALID_STATE, reason=f"任务 {task_id} 不在 awaiting_human")

        self._record_human_action(
            "takeover",
            {"task": task_id, "decision": decision, "payload": payload},
            actor=actor,
        )
        if decision == "continue":
            text = payload if isinstance(payload, str) else str(payload or "")
            task = self.tasks.transition(task.id, "running")
            self._notify(task.assignee, task.observation("instruction", text=text))
        elif decision == "deliver":
            result = payload if isinstance(payload, dict) else {"value": payload}
            self.tasks.set_result(task.id, result)
            self.tasks.transition(task.id, "succeeded")
            # 人工直接交付的是子任务时通知发起方，否则上级会一直停在 running。
            if task.issuer not in {None, HUMAN} and task.issuer in self.agents_by_name:
                self._notify(str(task.issuer), task.observation("task_delivered"))
        else:
            cancelled = self.tasks.cancel(task.id)
            for item in cancelled:
                self._notify(item.assignee, item.observation("task_cancelled"))
            # 取消的是审批中的子任务时，发起方 agent 也要收到事件，否则父任务会一直 running。
            self._notify_cancelled_issuer(task)
        self.membership.record(
            actor,
            ACTION_TAKEOVER_TASK,
            task_id,
            detail={"decision": decision},
        )
        self._recompute_agent_states()
        self._publish_snapshot()

    def _publish(self, channel: str, body: Any, *, actor: str = HUMAN) -> None:
        self._record_human_action("publish", {"channel": channel, "body": body}, actor=actor)
        self.bus.publish(channel, body)
        self.membership.record(actor, ACTION_PUBLISH, channel)
        self._publish_snapshot()

    def _stop(self) -> None:
        if self._stopped:
            return
        self._record_human_action("stop", {})
        # non_terminal() 是取消前快照；父任务先取消会连带把子任务置为终态，这里跳过它们。
        for task in list(self.tasks.non_terminal()):
            if task.state in TERMINAL_TASK_STATES:
                continue
            for cancelled in self.tasks.cancel(task.id, reason=REASON_ORG_STOPPED):
                self._notify(cancelled.assignee, cancelled.observation("task_cancelled"))
        for runner in self.agents_by_name.values():
            runner.close()
        if self.workspaces is not None:
            self.workspaces.cleanup()
        self._stopped = True
        self._recompute_agent_states()
        self._publish_snapshot()

    def _tree_node(self, name: str) -> dict[str, Any]:
        runner = self.agents_by_name[name]
        return {
            "name": name,
            "state": runner.state,
            "children": [self._tree_node(child) for child in self.spec.subordinates(name)],
        }


def _event_task_id(payload: Any) -> str | None:
    task = payload.get("task") if isinstance(payload, dict) else None
    task_id = task.get("id") if isinstance(task, dict) else None
    return str(task_id) if task_id is not None else None


def _event_source(event: dict[str, Any]) -> str:
    kind = event.get("event")
    task = event.get("task")
    task = task if isinstance(task, dict) else {}
    if kind == "task_assigned":
        return str(task.get("issuer") or HUMAN)
    if kind in {"task_delivered", "task_failed"}:
        return str(task.get("assignee") or "system")
    if kind in {"task_rejected", "instruction"}:
        return str(task.get("issuer") or HUMAN)
    if kind in {"collab_requested", "collab_answered"}:
        request = event.get("request")
        if isinstance(request, dict):
            if kind == "collab_requested":
                return str(request.get("from") or "system")
            if request.get("reason") == REASON_TIMEOUT:
                return "system"
            return str(request.get("to") or "system")
    return "system"


def _safe_name(value: str) -> str:
    return "".join(char if char.isalnum() or char in {"-", "_"} else "-" for char in value) or "org"
