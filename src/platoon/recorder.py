"""录制：消息、任务事件、模型调用、组织声明与人类操作位置。"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeAlias

from .errors import ERR_INVALID_RECORDING, PlatoonError

Recording: TypeAlias = dict[str, Any]
RECORDING_VERSION = 1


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
        payload = {"version": RECORDING_VERSION, "org": copy.deepcopy(self.org_spec), **self.snapshot()}
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(target)
        return target


def load_recording(path: Path) -> Recording:
    """读取并校验录制，返回契约要求的 messages / task_events / model_calls。"""
    target = Path(path)
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise _invalid(target, f"不是合法 JSON：{exc}") from exc
    if not isinstance(data, dict):
        raise _invalid(target, "顶层必须是 JSON 对象")

    version = data.get("version", RECORDING_VERSION)
    if not isinstance(version, int) or isinstance(version, bool) or version != RECORDING_VERSION:
        raise _invalid(target, f"不支持的录制版本：{version!r}（期望 {RECORDING_VERSION}）")

    data["version"] = version
    for key in ("messages", "task_events", "model_calls", "human_actions"):
        value = data.get(key, [])
        if not isinstance(value, list):
            raise _invalid(target, f"{key} 必须是列表")
        data[key] = value

    for index, event in enumerate(data["task_events"]):
        if not isinstance(event, dict) or not isinstance(event.get("task"), str):
            raise _invalid(target, f"task_events[{index}] 缺少字符串字段 task")
        if not isinstance(event.get("state"), str):
            raise _invalid(target, f"task_events[{index}] 缺少字符串字段 state")
    for index, call in enumerate(data["model_calls"]):
        if not isinstance(call, dict) or not {"role", "observation", "turn"} <= set(call):
            raise _invalid(target, f"model_calls[{index}] 缺少 role/observation/turn")
        if not isinstance(call.get("role"), str):
            raise _invalid(target, f"model_calls[{index}].role 必须是字符串")
    for index, action in enumerate(data["human_actions"]):
        if not isinstance(action, dict) or not isinstance(action.get("action"), str):
            raise _invalid(target, f"human_actions[{index}] 缺少字符串字段 action")
        after_seq = action.get("after_seq")
        if not isinstance(after_seq, int) or isinstance(after_seq, bool) or after_seq < 0:
            raise _invalid(target, f"human_actions[{index}].after_seq 必须是非负整数")
        action.setdefault("payload", None)
    return data


def _invalid(path: Path, reason: str) -> PlatoonError:
    return PlatoonError(ERR_INVALID_RECORDING, location=str(path), reason=f"录制文件非法：{reason}")
