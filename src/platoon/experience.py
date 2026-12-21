"""经验库（F-EVO-001）：确定性沉淀任务结果，并在同类任务上下文中引用。

经验只由任务状态转换触发，不调用模型、不消耗预算；条目内容只依赖任务快照与
打回/失败原因，因此回放与对比可以确定性地重建同一份经验库。
"""

from __future__ import annotations

import copy
import re
from typing import Any

from .errors import ERR_UNKNOWN_AGENT, PlatoonError

EXPERIENCE_KINDS = ("success", "rejection", "failure")
KIND_LABELS = {"success": "成功", "rejection": "打回", "failure": "失败"}
MAX_CONTEXT_EXPERIENCES = 3

_ASCII_TOKEN = re.compile(r"[a-z0-9]+")
_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")


def select_experiences(
    entries: list[dict[str, Any]], agent: str | None, roles: Any
) -> list[dict[str, Any]]:
    """返回经验副本；不传 agent 返回全部，未知角色抛 unknown_agent。"""
    if agent is None:
        return copy.deepcopy(entries)
    if agent not in roles:
        raise PlatoonError(ERR_UNKNOWN_AGENT, reason=f"未定义角色 {agent}")
    return [copy.deepcopy(entry) for entry in entries if entry["agent"] == agent]


class ExperienceBook:
    """按沉淀顺序保存所有 agent 的经验条目，供查询与决策上下文匹配。"""

    def __init__(self) -> None:
        self._entries: list[dict[str, Any]] = []
        self._next_id = 1

    def record_success(self, task: Any) -> dict[str, Any]:
        return self._append(task, "success", None)

    def record_rejection(self, task: Any, reason: str) -> dict[str, Any]:
        return self._append(task, "rejection", reason)

    def record_failure(self, task: Any, reason: str) -> dict[str, Any]:
        return self._append(task, "failure", reason)

    def _append(self, task: Any, kind: str, reason: str | None) -> dict[str, Any]:
        entry = {
            "id": f"e{self._next_id}",
            "agent": task.assignee,
            "task": task.id,
            "kind": kind,
            "goal": task.goal,
            "acceptance": task.acceptance,
            "reason": reason,
            "summary": _summary(task, kind, reason),
        }
        self._next_id += 1
        self._entries.append(entry)
        return copy.deepcopy(entry)

    def snapshot(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self._entries)

    def for_agent(self, agent: str | None = None) -> list[dict[str, Any]]:
        if agent is None:
            return self.snapshot()
        return [copy.deepcopy(entry) for entry in self._entries if entry["agent"] == agent]

    def matching(
        self,
        agent: str,
        goal: str,
        *,
        limit: int = MAX_CONTEXT_EXPERIENCES,
    ) -> list[dict[str, Any]]:
        """返回该 agent 与目标关键词相交的最近经验，按最近沉淀优先排列。"""
        wanted = keywords(goal)
        if not wanted or limit <= 0:
            return []
        matched = [
            entry
            for entry in self._entries
            if entry["agent"] == agent and wanted & keywords(entry["goal"])
        ]
        return [copy.deepcopy(entry) for entry in reversed(matched[-limit:])]


def keywords(text: str) -> set[str]:
    """目标关键词：小写 ASCII 字母数字词（长度至少 2）与汉字二元组（单字取本身）。"""
    lowered = text.lower()
    tokens = {match for match in _ASCII_TOKEN.findall(lowered) if len(match) >= 2}
    for run in _CJK_RUN.findall(lowered):
        if len(run) == 1:
            tokens.add(run)
        else:
            tokens.update(run[index : index + 2] for index in range(len(run) - 1))
    return tokens


def _summary(task: Any, kind: str, reason: str | None) -> str:
    if kind == "success":
        return f"任务 {task.id} 成功完成：{task.goal}"
    detail = reason or "未说明原因"
    label = "被打回" if kind == "rejection" else "失败"
    return f"任务 {task.id} {label}（{detail}）：{task.goal}"
