"""动作执行：委派、汇报、交付、打回、验收、读写知识、发布、工具、花费。

本模块是任务动作的唯一实现点，不依赖 org / scheduler / agent / supervisor / recorder。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from .budget import BudgetBook
from .bus import ChannelBus
from .errors import ERR_NOT_DIRECT_SUBORDINATE, InternalError, PlatoonError
from .ids import Ids
from .kb import KnowledgeBase
from .task import Task, TaskTable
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
    max_rejections: int = 2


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
        if action == "spend":
            return self._spend(turn, context)
        raise NotImplementedError(f"动作 {action!r} 尚未实现")

    def _delegate(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        parent = context.task
        target = str(turn.get("to"))
        if parent is None:
            raise InternalError("没有当前任务，无法委派")
        if target not in context.subordinates:
            return _result("delegate", ok=False, error=ERR_NOT_DIRECT_SUBORDINATE)

        child = context.tasks.create(
            task_id=context.ids.next_task(),
            issuer=context.actor,
            assignee=target,
            goal=str(turn.get("goal", "")),
            acceptance=str(turn.get("acceptance", "")),
            parent=parent.id,
        )
        context.tasks.add_child(parent.id, child.id)
        context.notify(child.assignee, child.observation("task_assigned"))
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

        if turn.get("status") == "success":
            payload = {key: value for key, value in turn.items() if key not in {"action", "status"}}
            context.tasks.set_result(task.id, payload)
            if task.issuer == HUMAN:
                context.tasks.transition(task.id, "succeeded")
            else:
                context.tasks.transition(task.id, "delivered")
                context.notify(str(task.issuer), task.observation("task_delivered"))
            return _result("deliver", result={"task": task.snapshot()})

        reason = str(turn.get("reason", ""))
        context.tasks.fail(task.id, reason)
        if task.issuer != HUMAN:
            context.notify(str(task.issuer), task.observation("task_failed"))
        return _result("deliver", result={"task": task.snapshot()})

    def _reject(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        task = _require_task(context)
        if task.state != "delivered" or task.issuer != context.actor:
            raise InternalError(f"{context.actor} 不能打回任务 {task.id}")
        reason = str(turn.get("reason", ""))
        context.tasks.reject(task.id, reason, max_rejections=context.max_rejections)
        context.notify(task.assignee, task.observation("task_rejected", reason=reason))
        return _result("reject", result={"task": task.snapshot()})

    def _accept(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        task = _require_task(context)
        if task.state != "delivered" or task.issuer != context.actor:
            raise InternalError(f"{context.actor} 不能验收任务 {task.id}")
        context.tasks.transition(task.id, "succeeded")
        return _result("accept", result={"task": task.snapshot()})

    def _call_tool(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        raise NotImplementedError("ActionExecutor._call_tool 尚未实现")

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
            context.kb.write(key, turn.get("value"), context.actor)
        except PlatoonError as exc:
            return _result("write_kb", ok=False, error=exc.code)
        return _result("write_kb", result=context.kb.read(key))

    def _publish(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        raise NotImplementedError("ActionExecutor._publish 尚未实现")

    def _hang(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        raise NotImplementedError("ActionExecutor._hang 尚未实现")

    def _spend(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        amount = int(turn.get("amount", 0))
        context.budget.charge(context.actor, amount)
        return _result("spend", result={"amount": amount})


def execute_action(turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
    return ActionExecutor().execute(turn, context)


def _require_task(context: ActionContext) -> Task:
    if context.task is None:
        raise InternalError(f"{context.actor} 的动作没有当前任务")
    return context.task


def _result(action: str, *, ok: bool = True, result: Any = None, error: str | None = None) -> ActionResult:
    return {
        "event": "action_result",
        "action": action,
        "ok": ok,
        "result": result if ok else None,
        "error": None if ok else error,
    }
