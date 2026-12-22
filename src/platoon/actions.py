"""动作执行：委派、汇报、交付、打回、验收、读写知识、发布、工具、花费。

本模块是任务动作的唯一实现点，不依赖 org / scheduler / agent / supervisor / recorder。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from .budget import BudgetBook
from .bus import ChannelBus
from .collab import REASON_DECLINED, CollabTable
from .errors import (
    ERR_INVALID_REQUEST,
    ERR_INVALID_STATE,
    ERR_KB_VERSION_CONFLICT,
    ERR_NO_CAPABLE_AGENT,
    ERR_NOT_DIRECT_SUBORDINATE,
    ERR_OUTSIDE_WORKSPACE,
    ERR_TASK_ALREADY_ENDED,
    ERR_TOOL_NOT_ALLOWED,
    ERR_UNKNOWN_AGENT,
    ERR_WORKSPACE_NOT_CONFIGURED,
    TERMINAL_TASK_STATES,
    InternalError,
    PlatoonError,
)
from .evolution import EvolutionBook
from .experience import ExperienceBook
from .ids import Ids
from .kb import KnowledgeBase
from .task import Task, TaskTable, normalize_deadline, normalize_priority
from .tools import call_tool
from .tracing import emit as trace_emit
from .tracing import stage_end, stage_start
from .workspace import Workspace

Notify = Callable[[str, dict[str, Any]], None]
ActionResult = dict[str, Any]
HUMAN = "human"


@dataclass
class ActionContext:
    actor: str
    task: Task | None
    event: dict[str, Any]
    tasks: TaskTable
    bus: ChannelBus
    kb: KnowledgeBase
    budget: BudgetBook
    workspaces: Mapping[str, Workspace]
    ids: Ids
    tool_names: frozenset[str]
    notify: Notify
    subordinates: frozenset[str] = frozenset()
    # 组织里所有 agent 角色的名字；issuer 不在其中说明任务由人类/成员发起。
    agents: frozenset[str] = frozenset()
    max_rejections: int = 2
    workspace: Workspace | None = None
    violate: Callable[[], bool] | None = None
    on_task_state: Callable[[Task], None] | None = None
    # F-COLLAB-001：协作请求表、当前轮次触发它的请求 ID 与超时配置。
    collabs: CollabTable | None = None
    collab_request_id: str | None = None
    collab_timeout_s: float = 30.0
    clock: Any = None
    # F-COLLAB-002：角色能力声明与按能力找人时的运行期视图。
    role_capabilities: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    agent_states: Mapping[str, str] = field(default_factory=dict)
    unavailable_agents: frozenset[str] = frozenset()
    # F-EVO-002：自己的经验库与组织级进化提案库。
    experience: ExperienceBook | None = None
    evolutions: EvolutionBook | None = None


class ActionExecutor:
    """把一回合转换成 ``action_result``，并把副作用收口在任务/知识/预算中。"""

    def execute(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        action = turn.get("action")
        if action == "delegate":
            return self._delegate(turn, context)
        if action == "report":
            return self._report(turn, context)
        if action == "deliver":
            return self._deliver(turn, context)
        if action == "reject":
            return self._reject(turn, context)
        if action == "accept":
            return self._accept(turn, context)
        if action == "read_kb":
            return self._read_kb(turn, context)
        if action == "write_kb":
            return self._write_kb(turn, context)
        if action == "call_tool":
            return self._call_tool(turn, context)
        if action == "publish":
            return self._publish(turn, context)
        if action == "collab_request":
            return self._collab_request(turn, context)
        if action == "collab_respond":
            return self._collab_respond(turn, context)
        if action == "propose_evolution":
            return self._propose_evolution(turn, context)
        if action == "hang":
            return self._hang(turn, context)
        if action == "spend":
            return self._spend(turn, context)
        raise InternalError(f"未知动作 {action!r}")

    def _delegate(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        parent = context.task
        target = str(turn.get("to"))
        if parent is None:
            raise InternalError("没有当前任务，无法委派")
        if target not in context.subordinates:
            return _result("delegate", ok=False, error=ERR_NOT_DIRECT_SUBORDINATE)

        goal = str(turn.get("goal", ""))
        try:
            priority = normalize_priority(turn.get("priority", 0))
            deadline = normalize_deadline(turn.get("deadline"))
        except PlatoonError:
            return _result("delegate", ok=False, error=ERR_INVALID_REQUEST)
        started = stage_start("dispatch", parent=parent.id, to=target)
        child = context.tasks.create(
            task_id=context.ids.next_task(),
            issuer=context.actor,
            assignee=target,
            goal=goal,
            acceptance=str(turn.get("acceptance", "")),
            parent=parent.id,
            priority=priority,
            deadline=deadline,
        )
        context.tasks.add_child(parent.id, child.id)
        trace_emit(
            "task.dispatch",
            task=child.id,
            parent=parent.id,
            source=context.actor,
            target=target,
            goal_len=len(goal),
        )
        context.notify(child.assignee, child.observation("task_assigned"))
        stage_end("dispatch", started, task=child.id, to=target)
        return _result("delegate", result={"task": child.snapshot()})

    def _report(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        task = _require_task(context)
        progress = str(turn.get("progress", ""))
        context.tasks.add_progress(task.id, progress)
        return _result("report", result={"progress": progress})

    def _deliver(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        task = _require_task(context)
        if task.assignee != context.actor:
            raise InternalError(f"{context.actor} 不是任务 {task.id} 的执行方")
        if task.state not in {"accepted", "running"}:
            raise InternalError(f"任务 {task.id} 不在执行中，无法交付")

        issuer_is_human = _issuer_is_human(task, context)
        if turn.get("status") == "success":
            payload = {key: value for key, value in turn.items() if key not in {"action", "status"}}
            if context.workspace is not None:
                payload["change"] = context.workspace.diff()
            context.tasks.set_result(task.id, payload)
            if issuer_is_human:
                context.tasks.transition(task.id, "succeeded")
            else:
                context.tasks.transition(task.id, "delivered")
                context.notify(str(task.issuer), task.observation("task_delivered"))
            trace_emit(
                "task.deliver",
                task=task.id,
                parent=task.parent,
                by=context.actor,
                result="success",
                next_state=task.state,
            )
            return _result("deliver", result={"task": task.snapshot()})

        reason = str(turn.get("reason", ""))
        context.tasks.fail(task.id, reason)
        if not issuer_is_human:
            context.notify(str(task.issuer), task.observation("task_failed"))
        trace_emit(
            "task.deliver",
            task=task.id,
            parent=task.parent,
            by=context.actor,
            result="failed",
            next_state=task.state,
        )
        return _result("deliver", result={"task": task.snapshot()})

    def _reject(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        task = _require_task(context)
        if task.state != "delivered" or task.issuer != context.actor:
            raise InternalError(f"{context.actor} 不能打回任务 {task.id}")
        reason = str(turn.get("reason", ""))
        started = stage_start("acceptance", task=task.id, by=context.actor)
        rejected = context.tasks.reject(task.id, reason, max_rejections=context.max_rejections)
        if rejected.state == "awaiting_human":
            if context.on_task_state is not None:
                context.on_task_state(rejected)
        else:
            context.notify(rejected.assignee, rejected.observation("task_rejected", reason=reason))
        trace_emit(
            "acceptance.result",
            level="warn",
            task=rejected.id,
            result="rejected",
            by=context.actor,
            rejections=rejected.rejections,
            next_state=rejected.state,
            reason=reason[:160],
        )
        stage_end("acceptance", started, task=rejected.id, result="rejected", next_state=rejected.state)
        return _result("reject", result={"task": rejected.snapshot()})

    def _accept(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        task = _require_task(context)
        # 人类可能在审批中直接交付子任务；该子任务已是 succeeded，发起方收到通知后
        # 再 accept 应当是无害的幂等确认，而不是把 agent 打崩、让父任务永远 running。
        if task.state == "succeeded" and task.issuer == context.actor:
            return _result("accept", result={"task": task.snapshot()})
        # 人工取消审批中的子任务后，发起方会收到 task_cancelled；此时再 accept 应当
        # 返回可处理的错误结果，而不是抛异常打断发起方的后续回合。
        if task.state == "cancelled" and task.issuer == context.actor:
            return _result("accept", ok=False, error=ERR_TASK_ALREADY_ENDED)
        if task.state != "delivered" or task.issuer != context.actor:
            raise InternalError(f"{context.actor} 不能验收任务 {task.id}")
        started = stage_start("acceptance", task=task.id, by=context.actor)
        context.tasks.transition(task.id, "succeeded")
        trace_emit(
            "acceptance.result",
            task=task.id,
            result="accepted",
            by=context.actor,
            rejections=task.rejections,
        )
        stage_end("acceptance", started, task=task.id, result="accepted")
        return _result("accept", result={"task": task.snapshot()})

    def _call_tool(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        name = str(turn.get("tool", ""))
        if name not in context.tool_names:
            _violate(context)
            return _result("call_tool", ok=False, error=ERR_TOOL_NOT_ALLOWED)
        if context.workspace is None:
            return _result("call_tool", ok=False, error=ERR_WORKSPACE_NOT_CONFIGURED)
        args = turn.get("args")
        if not isinstance(args, Mapping):
            args = {}
        try:
            result = call_tool(name, context.workspace, args)
        except PlatoonError as exc:
            if exc.code == ERR_OUTSIDE_WORKSPACE:
                _violate(context)
            return _result("call_tool", ok=False, error=exc.code)
        return _result("call_tool", result=result)

    def _read_kb(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        key = str(turn.get("key"))
        try:
            entry = context.kb.read(key)
        except PlatoonError as exc:
            return _result("read_kb", ok=False, error=exc.code)
        context.kb.record_read(context.actor, key, entry["value"], entry["version"])
        return _result("read_kb", result=entry)

    def _write_kb(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        key = str(turn.get("key"))
        try:
            base_version = _base_version(turn.get("base_version"))
        except ValueError:
            return _result("write_kb", ok=False, error=ERR_INVALID_REQUEST)
        try:
            context.kb.write(key, turn.get("value"), context.actor, base_version=base_version)
        except PlatoonError as exc:
            detail = None
            if exc.code == ERR_KB_VERSION_CONFLICT:
                # 冲突时把当前版本结构化返回，调用方无需再猜一个可用的基准版本。
                detail = {"key": key, "current_version": context.kb.get(key).version}
            return _result("write_kb", ok=False, error=exc.code, detail=detail)
        return _result("write_kb", result=context.kb.read(key))

    def _publish(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        channel = str(turn.get("channel", ""))
        context.bus.publish(channel, turn.get("body"))
        return _result("publish", result={"channel": channel})

    def _collab_request(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        """发起不转移责任的协作请求（F-COLLAB-001 / 按能力找人 F-COLLAB-002）。"""
        if context.collabs is None:
            return _result("collab_request", ok=False, error=ERR_INVALID_STATE)
        task = context.task
        if task is None or task.state in TERMINAL_TASK_STATES:
            return _result("collab_request", ok=False, error=ERR_INVALID_STATE)
        has_to = "to" in turn and turn.get("to") is not None
        has_capability = "capability" in turn and turn.get("capability") is not None
        if has_to and has_capability:
            return _result("collab_request", ok=False, error=ERR_INVALID_REQUEST)
        if not has_to and not has_capability:
            return _result("collab_request", ok=False, error=ERR_INVALID_REQUEST)

        capability: str | None = None
        candidates: list[str] | None = None
        if has_to:
            target = turn.get("to")
            if not isinstance(target, str) or not target.strip():
                return _result("collab_request", ok=False, error=ERR_INVALID_REQUEST)
            if target == context.actor:
                return _result("collab_request", ok=False, error=ERR_INVALID_REQUEST)
            if target not in context.agents:
                return _result("collab_request", ok=False, error=ERR_UNKNOWN_AGENT)
        else:
            capability = turn.get("capability")
            if not isinstance(capability, str) or not capability.strip():
                return _result("collab_request", ok=False, error=ERR_INVALID_REQUEST)
            if not isinstance(turn.get("ask"), str) or not turn.get("ask", "").strip():
                return _result("collab_request", ok=False, error=ERR_INVALID_REQUEST)
            candidates = _rank_capable_agents(context, capability)
            if not candidates:
                return _result("collab_request", ok=False, error=ERR_NO_CAPABLE_AGENT)
            target = candidates[0]

        ask = turn.get("ask")
        if not isinstance(ask, str) or not ask.strip():
            return _result("collab_request", ok=False, error=ERR_INVALID_REQUEST)
        now = context.clock.now() if context.clock is not None else 0.0
        request = context.collabs.create(
            request_id=context.ids.next_collab(),
            task=task.id,
            requester=context.actor,
            target=target,
            ask=ask,
            timeout_s=context.collab_timeout_s,
            now=now,
        )
        snapshot = request.snapshot()
        updated = context.tasks.add_collaboration(task.id, snapshot)
        context.notify(
            target,
            {"event": "collab_requested", "task": updated.snapshot(), "request": snapshot},
        )
        if candidates is not None:
            return _result(
                "collab_request",
                result={
                    "request": snapshot,
                    "capability": capability,
                    "candidates": candidates,
                },
            )
        return _result("collab_request", result={"request": snapshot})

    def _collab_respond(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        """答复触发当前轮次的那条待处理协作请求。"""
        if context.collabs is None:
            return _result("collab_respond", ok=False, error=ERR_INVALID_STATE)
        decision = turn.get("decision")
        if decision not in {"accept", "reject"}:
            return _result("collab_respond", ok=False, error=ERR_INVALID_REQUEST)
        response = turn.get("response")
        if response is not None and not isinstance(response, str):
            return _result("collab_respond", ok=False, error=ERR_INVALID_REQUEST)
        request_id = context.collab_request_id
        request = context.collabs.find(request_id) if request_id is not None else None
        if request is None or request.target != context.actor or request.status != "pending":
            return _result("collab_respond", ok=False, error=ERR_INVALID_STATE)
        if decision == "accept":
            status, reason = "accepted", None
        else:
            status, reason = "rejected", REASON_DECLINED
        answered = context.collabs.mark(
            request.id,
            status=status,
            response=response,
            reason=reason,
        )
        snapshot = answered.snapshot()
        updated = context.tasks.update_collaboration(
            request.task,
            request.id,
            status=status,
            response=response,
            reason=reason,
        )
        context.notify(
            request.requester,
            {"event": "collab_answered", "task": updated.snapshot(), "request": snapshot},
        )
        return _result("collab_respond", result={"request": snapshot})

    def _propose_evolution(
        self, turn: Mapping[str, Any], context: ActionContext
    ) -> ActionResult:
        """记录基于自己经验的带版本号提案；只记录，不改变职责或权限。"""
        task = context.task
        if task is None or task.state in TERMINAL_TASK_STATES:
            return _result("propose_evolution", ok=False, error=ERR_INVALID_STATE)
        if context.evolutions is None or context.experience is None:
            return _result("propose_evolution", ok=False, error=ERR_INVALID_STATE)
        try:
            proposal = context.evolutions.propose(
                context.actor,
                field=turn.get("field"),
                content=turn.get("content"),
                evidence=turn.get("evidence"),
                rationale=turn.get("rationale"),
                experiences=context.experience,
            )
        except PlatoonError as exc:
            return _result("propose_evolution", ok=False, error=exc.code)
        return _result("propose_evolution", result={"proposal": proposal})

    def _hang(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        return _result("hang", result={})

    def _spend(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        amount = int(turn.get("amount", 0))
        context.budget.charge_spend(context.actor, amount)
        return _result("spend", result={"amount": amount})


def execute_action(turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
    return ActionExecutor().execute(turn, context)


def _violate(context: ActionContext) -> bool:
    if context.violate is None:
        return False
    return context.violate()


def _rank_capable_agents(context: ActionContext, capability: str) -> list[str]:
    """按空闲程度、历史表现与角色名升序返回可用候选（F-COLLAB-002）。"""
    stats: dict[str, list[int]] = {}
    for task in context.tasks.all_tasks():
        # [active_tasks, completed, rejections, failed]
        record = stats.setdefault(task.assignee, [0, 0, 0, 0])
        if task.state in {"accepted", "running"}:
            record[0] += 1
        if task.state == "succeeded":
            record[1] += 1
        elif task.state == "failed":
            record[3] += 1
        record[2] += task.rejections

    eligible: list[str] = []
    for name, capabilities in context.role_capabilities.items():
        if name == context.actor or name in context.unavailable_agents:
            continue
        state = context.agent_states.get(name, "standby")
        if state in {"suspended", "exited"}:
            continue
        if capability not in capabilities:
            continue
        eligible.append(name)

    def sort_key(name: str) -> tuple[int, int, int, int, int, str]:
        active, completed, rejections, failed = stats.get(name, (0, 0, 0, 0))
        state = context.agent_states.get(name, "standby")
        standby = 0 if state == "standby" else 1
        return (active, standby, -completed, rejections, failed, name)

    return sorted(eligible, key=sort_key)


def _require_task(context: ActionContext) -> Task:
    if context.task is None:
        raise InternalError(f"{context.actor} 的动作没有当前任务")
    return context.task


def _issuer_is_human(task: Task, context: ActionContext) -> bool:
    """任务发起方是否为人类。

    旧组织的人类发起方是字面量 ``"human"``；多成员组织里发起方是成员名（如
    ``alice``），不会出现在 agent 角色集合中。两类都按“人类发起”处理：成功交付
    直接完成，不进入 ``delivered`` 等待一个不存在的人类 agent 验收。
    """
    return task.issuer == HUMAN or (bool(context.agents) and task.issuer not in context.agents)


def _base_version(raw: Any) -> int | None:
    """解析 ``write_kb`` 的可选 ``base_version``；缺省表示不做冲突检测。"""
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ValueError(f"base_version 必须是整数，收到 {raw!r}")
    if raw < 1:
        raise ValueError(f"base_version 必须 >= 1，收到 {raw!r}")
    return raw


def _result(
    action: str,
    *,
    ok: bool = True,
    result: Any = None,
    error: str | None = None,
    detail: dict[str, Any] | None = None,
) -> ActionResult:
    payload = {
        "event": "action_result",
        "action": action,
        "ok": ok,
        "result": result if ok else None,
        "error": None if ok else error,
    }
    if detail is not None:
        payload["detail"] = detail
    return payload
