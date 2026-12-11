"""录制：消息、任务事件、模型调用、组织声明与人类操作位置。"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeAlias

Recording: TypeAlias = dict[str, Any]


@dataclass
class ModelCall:
    role: str
    observation: Any
    turn: dict[str, Any] | None
    invalid: bool = False
    text: str | None = None
    cost: int | None = None
    messages: list[dict[str, str]] | None = None


@dataclass
class HumanAction:
    action: str
    payload: Any
    after_seq: int


class Recorder:
    """只由调度线程写入，导出时取得一致快照。"""

    def __init__(self, org_spec: dict[str, Any] | None = None) -> None:
        self.org_spec = copy.deepcopy(org_spec)
        self._messages: list[dict[str, Any]] = []
        self._task_events: list[dict[str, Any]] = []
        self._model_calls: list[dict[str, Any]] = []
        self._human_actions: list[dict[str, Any]] = []
        self._seq = 0

    def next_input_seq(self) -> int:
        self._seq += 1
        return self._seq

    def current_seq(self) -> int:
        return self._seq

    def record_message(
        self,
        *,
        source: str,
        target: str,
        event: str,
        task: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        self._messages.append(
            {
                "source": source,
                "target": target,
                "event": event,
                "task": task,
                "payload": copy.deepcopy(payload),
            }
        )

    def record_task_event(self, task: str, state: str) -> None:
        self._task_events.append({"task": task, "state": state})

    def record_model_call(
        self,
        *,
        role: str,
        observation: Any,
        turn: dict[str, Any] | None,
        invalid: bool = False,
        text: str | None = None,
        cost: int | None = None,
        messages: list[dict[str, str]] | None = None,
    ) -> None:
        call = ModelCall(
            role=role,
            observation=copy.deepcopy(observation),
            turn=copy.deepcopy(turn),
            invalid=invalid,
            text=text,
            cost=cost,
            messages=copy.deepcopy(messages),
        )
        entry: dict[str, Any] = {
            "role": call.role,
            "observation": call.observation,
            "turn": call.turn,
            "invalid": call.invalid,
        }
        if call.text is not None:
            entry["text"] = call.text
        if call.cost is not None:
            entry["cost"] = call.cost
        if call.messages is not None:
            entry["messages"] = call.messages
        self._model_calls.append(entry)

    def record_human_action(
        self,
        *,
        action: str,
        payload: Any,
        after_seq: int | None = None,
    ) -> None:
        self._human_actions.append(
            {
                "action": action,
                "payload": copy.deepcopy(payload),
                "after_seq": self._seq if after_seq is None else after_seq,
            }
        )

    def snapshot(self) -> dict[str, Any]:
        return {
            "messages": copy.deepcopy(self._messages),
            "task_events": copy.deepcopy(self._task_events),
            "model_calls": copy.deepcopy(self._model_calls),
            "human_actions": copy.deepcopy(self._human_actions),
        }

    def export(self, path: Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "org": copy.deepcopy(self.org_spec), **self.snapshot()}
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(target)
        return target


def load_recording(path: Path) -> Recording:
    """读取录制并返回契约要求的 messages / task_events / model_calls。"""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"录制文件格式非法：{path}")
    for key in ("messages", "task_events", "model_calls"):
        data.setdefault(key, [])
    data.setdefault("human_actions", [])
    return data
