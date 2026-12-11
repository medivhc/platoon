"""动作执行：委派、汇报、交付、打回、验收、读写知识、发布、工具、花费。

本模块是任务动作的唯一实现点，不依赖 org / scheduler / agent / supervisor / recorder。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from .budget import BudgetBook
from .bus import ChannelBus
from .ids import Ids
from .kb import KnowledgeBase
from .task import Task, TaskTable
from .workspace import Workspace

Notify = Callable[[str, dict[str, Any]], None]
ActionResult = dict[str, Any]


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


class ActionExecutor:
    """把一回合转换成 ``action_result``，并把副作用收口在任务/知识/预算中。"""

    def execute(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        action = turn.get("action")
        if action == "delegate":
            return self._delegate(turn, context)
        raise NotImplementedError(f"动作 {action!r} 尚未实现")

    def _delegate(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        parent = context.task
        target = turn.get("to")
        if parent is None:
            raise NotImplementedError("没有当前任务时的委派尚未实现")
        if target not in context.subordinates:
            # 非直接下级的错误返回属于 W-13；在此之前保持显式未实现。
            raise NotImplementedError("非直接下级委派的错误处理尚未实现")

        child = context.tasks.create(
            task_id=context.ids.next_task(),
            issuer=context.actor,
            assignee=str(target),
            goal=str(turn.get("goal", "")),
            acceptance=str(turn.get("acceptance", "")),
            parent=parent.id,
        )
        context.tasks.add_child(parent.id, child.id)
        context.notify(child.assignee, child.observation("task_assigned"))
        return {
            "event": "action_result",
            "action": "delegate",
            "ok": True,
            "result": {"task": child.snapshot()},
            "error": None,
        }

    def _report(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        raise NotImplementedError("ActionExecutor._report 尚未实现")

    def _deliver(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        raise NotImplementedError("ActionExecutor._deliver 尚未实现")

    def _reject(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        raise NotImplementedError("ActionExecutor._reject 尚未实现")

    def _accept(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        raise NotImplementedError("ActionExecutor._accept 尚未实现")

    def _call_tool(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        raise NotImplementedError("ActionExecutor._call_tool 尚未实现")

    def _read_kb(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        raise NotImplementedError("ActionExecutor._read_kb 尚未实现")

    def _write_kb(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        raise NotImplementedError("ActionExecutor._write_kb 尚未实现")

    def _publish(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        raise NotImplementedError("ActionExecutor._publish 尚未实现")

    def _hang(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        raise NotImplementedError("ActionExecutor._hang 尚未实现")

    def _spend(self, turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
        raise NotImplementedError("ActionExecutor._spend 尚未实现")


def execute_action(turn: Mapping[str, Any], context: ActionContext) -> ActionResult:
    return ActionExecutor().execute(turn, context)
