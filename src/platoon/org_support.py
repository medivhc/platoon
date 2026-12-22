"""Org 的事件与命名小工具：从 ``org.py`` 拆出，控制主模块规模。"""

from __future__ import annotations

from typing import Any

from .collab import REASON_TIMEOUT

HUMAN = "human"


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
