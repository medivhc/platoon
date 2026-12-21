"""录制：消息、任务事件、模型调用、组织声明与人类操作位置。"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeAlias

from ._jsonio import write_json_atomic
from .errors import ACTION_NAMES, COLLAB_STATUSES, ERR_INVALID_RECORDING, TASK_STATES, PlatoonError
from .task import normalize_deadline

Recording: TypeAlias = dict[str, Any]
RECORDING_VERSION = 1

# 录制中的人类操作是回放时唯一会改变组织状态的输入，必须在开始回放前完成结构校验。
# payload 里允许额外字段，但下面这些字段缺失或类型不对时，回放无法忠实还原。
_HUMAN_ACTION_FIELDS: dict[str, tuple[str, ...]] = {
    "submit": ("goal", "acceptance", "to"),
    "publish": ("channel",),
    "cancel": ("task",),
    "takeover": ("task", "decision"),
    "stop": (),
}
_HUMAN_ACTION_NON_EMPTY = frozenset({"goal", "to", "channel", "task", "decision"})
_TAKEOVER_DECISIONS = frozenset({"continue", "deliver", "cancel"})


@dataclass
class ModelCall:
    role: str
    observation: Any
    turn: dict[str, Any] | None
    invalid: bool = False
    text: str | None = None
    cost: int | None = None
    messages: list[dict[str, str]] | None = None
    engine: dict[str, Any] | None = None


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
        engine: dict[str, Any] | None = None,
    ) -> None:
        call = ModelCall(
            role=role,
            observation=copy.deepcopy(observation),
            turn=copy.deepcopy(turn),
            invalid=invalid,
            text=text,
            cost=cost,
            messages=copy.deepcopy(messages),
            engine=copy.deepcopy(engine),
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
        if call.engine is not None:
            entry["engine"] = call.engine
        self._model_calls.append(entry)

    def record_human_action(
        self,
        *,
        action: str,
        payload: Any,
        after_seq: int | None = None,
        actor: str | None = None,
    ) -> None:
        entry = {
            "action": action,
            "payload": copy.deepcopy(payload),
            "after_seq": self._seq if after_seq is None else after_seq,
        }
        # 成员身份必须一起录下来，否则回放会退化成默认 owner，任务归属随之分叉。
        if actor is not None:
            entry["actor"] = actor
        self._human_actions.append(entry)

    def snapshot(self) -> dict[str, Any]:
        return {
            "messages": copy.deepcopy(self._messages),
            "task_events": copy.deepcopy(self._task_events),
            "model_calls": copy.deepcopy(self._model_calls),
            "human_actions": copy.deepcopy(self._human_actions),
        }

    def export(self, path: Path, *, metadata: dict[str, Any] | None = None) -> Path:
        target = Path(path)
        payload = {"version": RECORDING_VERSION, "org": copy.deepcopy(self.org_spec), **self.snapshot()}
        if metadata is not None:
            for key in ("tasks", "budget", "trace"):
                if key in metadata:
                    payload[key] = copy.deepcopy(metadata[key])
        write_json_atomic(target, payload)
        return target


def load_recording(path: Path) -> Recording:
    """读取并校验录制，返回契约要求的 messages / task_events / model_calls。

    版本字段是回放兼容性的关键，缺失时不能假定为当前版本；契约要求的三个列表也必须显式存在。
    ``human_actions`` 允许缺失（视为没有人类操作），以兼容只读审计或早期手工录制。
    """
    target = Path(path)
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise _invalid(target, f"不是合法 JSON：{exc}") from exc
    if not isinstance(data, dict):
        raise _invalid(target, "顶层必须是 JSON 对象")

    if "version" not in data:
        raise _invalid(target, "缺少 version 字段")
    version = data["version"]
    if not isinstance(version, int) or isinstance(version, bool) or version != RECORDING_VERSION:
        raise _invalid(target, f"不支持的录制版本：{version!r}（期望 {RECORDING_VERSION}）")

    data["version"] = version
    for key in ("messages", "task_events", "model_calls"):
        if key not in data:
            raise _invalid(target, f"缺少必需列表 {key}")
        value = data[key]
        if not isinstance(value, list):
            raise _invalid(target, f"{key} 必须是列表")
        data[key] = value
    human_actions = data.get("human_actions", [])
    if not isinstance(human_actions, list):
        raise _invalid(target, "human_actions 必须是列表")
    data["human_actions"] = human_actions

    for key in ("tasks", "budget"):
        if key in data and not isinstance(data[key], dict):
            raise _invalid(target, f"{key} 必须是对象")
    if isinstance(data.get("tasks"), dict):
        for task_id, snapshot in data["tasks"].items():
            if not isinstance(task_id, str) or not task_id or not isinstance(snapshot, dict):
                raise _invalid(target, "tasks 必须映射到任务快照对象")
            state = snapshot.get("state")
            if not isinstance(state, str) or state not in TASK_STATES:
                raise _invalid(target, f"tasks.{task_id}.state 未知：{state!r}")
            rejections = snapshot.get("rejections", 0)
            if not isinstance(rejections, int) or isinstance(rejections, bool) or rejections < 0:
                raise _invalid(target, f"tasks.{task_id}.rejections 必须是非负整数")
            failure_reason = snapshot.get("failure_reason")
            if failure_reason is not None and not isinstance(failure_reason, str):
                raise _invalid(target, f"tasks.{task_id}.failure_reason 必须是字符串或 null")
            if "priority" in snapshot:
                priority = snapshot["priority"]
                if isinstance(priority, bool) or not isinstance(priority, int):
                    raise _invalid(target, f"tasks.{task_id}.priority 必须是整数")
            if "deadline" in snapshot:
                _validate_deadline(snapshot["deadline"], target, f"tasks.{task_id}.deadline")
            if "collaborations" in snapshot:
                _validate_collaborations(
                    snapshot["collaborations"],
                    target,
                    f"tasks.{task_id}.collaborations",
                )
    if isinstance(data.get("budget"), dict):
        _validate_budget(data["budget"], target)

    for index, message in enumerate(data["messages"]):
        if not isinstance(message, dict):
            raise _invalid(target, f"messages[{index}] 必须是对象")
        for field in ("source", "target", "event"):
            if not isinstance(message.get(field), str):
                raise _invalid(target, f"messages[{index}] 缺少字符串字段 {field}")
        if message.get("task") is not None and not isinstance(message["task"], str):
            raise _invalid(target, f"messages[{index}].task 必须是字符串或 null")
    for index, event in enumerate(data["task_events"]):
        if not isinstance(event, dict) or not isinstance(event.get("task"), str):
            raise _invalid(target, f"task_events[{index}] 缺少字符串字段 task")
        if not isinstance(event.get("state"), str):
            raise _invalid(target, f"task_events[{index}] 缺少字符串字段 state")
        if event["state"] not in TASK_STATES:
            raise _invalid(target, f"task_events[{index}].state 未知：{event['state']!r}")
    for index, call in enumerate(data["model_calls"]):
        if not isinstance(call, dict) or not {"role", "observation", "turn"} <= set(call):
            raise _invalid(target, f"model_calls[{index}] 缺少 role/observation/turn")
        if not isinstance(call.get("role"), str):
            raise _invalid(target, f"model_calls[{index}].role 必须是字符串")
        if not isinstance(call.get("observation"), dict):
            raise _invalid(target, f"model_calls[{index}].observation 必须是对象")
        turn = call.get("turn")
        if turn is not None and not isinstance(turn, dict):
            raise _invalid(target, f"model_calls[{index}].turn 必须是对象或 null")
        if isinstance(turn, dict):
            action = turn.get("action")
            if not isinstance(action, str) or action not in ACTION_NAMES:
                raise _invalid(target, f"model_calls[{index}].turn.action 未知：{action!r}")
        if "invalid" in call and not isinstance(call["invalid"], bool):
            raise _invalid(target, f"model_calls[{index}].invalid 必须是布尔值")
        if call.get("text") is not None and not isinstance(call["text"], str):
            raise _invalid(target, f"model_calls[{index}].text 必须是字符串或 null")
        if call.get("cost") is not None and (
            not isinstance(call["cost"], int) or isinstance(call["cost"], bool)
        ):
            raise _invalid(target, f"model_calls[{index}].cost 必须是整数或 null")
        if call.get("messages") is not None and not isinstance(call["messages"], list):
            raise _invalid(target, f"model_calls[{index}].messages 必须是列表或 null")
        if call.get("engine") is not None and not isinstance(call["engine"], dict):
            raise _invalid(target, f"model_calls[{index}].engine 必须是对象或 null")
    previous_after_seq = -1
    for index, action in enumerate(data["human_actions"]):
        if not isinstance(action, dict) or not isinstance(action.get("action"), str):
            raise _invalid(target, f"human_actions[{index}] 缺少字符串字段 action")
        after_seq = action.get("after_seq")
        if not isinstance(after_seq, int) or isinstance(after_seq, bool) or after_seq < 0:
            raise _invalid(target, f"human_actions[{index}].after_seq 必须是非负整数")
        if after_seq < previous_after_seq:
            raise _invalid(target, f"human_actions[{index}].after_seq 必须按非递减顺序排列")
        previous_after_seq = after_seq
        kind = action["action"]
        fields = _HUMAN_ACTION_FIELDS.get(kind)
        if fields is None:
            raise _invalid(target, f"human_actions[{index}].action 未知：{kind!r}")
        payload = action.get("payload")
        if payload is None:
            payload = {}
        if not isinstance(payload, dict):
            raise _invalid(target, f"human_actions[{index}].payload 必须是对象")
        action["payload"] = payload
        for field in fields:
            value = payload.get(field)
            if not isinstance(value, str):
                raise _invalid(target, f"human_actions[{index}].payload.{field} 必须是字符串")
            if field in _HUMAN_ACTION_NON_EMPTY and not value:
                raise _invalid(target, f"human_actions[{index}].payload.{field} 不能为空")
        if kind == "takeover" and payload["decision"] not in _TAKEOVER_DECISIONS:
            raise _invalid(
                target,
                f"human_actions[{index}].payload.decision 必须是 {'/'.join(sorted(_TAKEOVER_DECISIONS))}",
            )
        if kind == "submit":
            if "priority" in payload:
                priority = payload["priority"]
                if isinstance(priority, bool) or not isinstance(priority, int):
                    raise _invalid(target, f"human_actions[{index}].payload.priority 必须是整数")
            if "deadline" in payload:
                _validate_deadline(payload["deadline"], target, f"human_actions[{index}].payload.deadline")
    return data


def _validate_deadline(value: Any, target: Path, location: str) -> None:
    try:
        normalize_deadline(value)
    except PlatoonError:
        raise _invalid(target, f"{location} 必须是合法的 ISO 8601 时间字符串或 null") from None


def _validate_collaborations(value: Any, target: Path, location: str) -> None:
    """校验任务快照里的协作请求追溯列表；字段缺失视为旧录制，由比较逻辑归一化。"""
    if not isinstance(value, list):
        raise _invalid(target, f"{location} 必须是列表")
    for index, item in enumerate(value):
        item_location = f"{location}[{index}]"
        if not isinstance(item, dict):
            raise _invalid(target, f"{item_location} 必须是对象")
        for field in ("id", "task", "from", "to", "ask"):
            if not isinstance(item.get(field), str) or not item.get(field):
                raise _invalid(target, f"{item_location}.{field} 必须是非空字符串")
        status = item.get("status")
        if not isinstance(status, str) or status not in COLLAB_STATUSES:
            raise _invalid(target, f"{item_location}.status 未知：{status!r}")
        for field in ("response", "reason"):
            if field in item and item[field] is not None and not isinstance(item[field], str):
                raise _invalid(target, f"{item_location}.{field} 必须是字符串或 null")
        if "timeout_s" in item:
            timeout_s = item["timeout_s"]
            if (
                isinstance(timeout_s, bool)
                or not isinstance(timeout_s, (int, float))
                or timeout_s <= 0
            ):
                raise _invalid(target, f"{item_location}.timeout_s 必须是正数")



def _validate_budget(raw: dict[str, Any], target: Path) -> None:
    """校验录制里的预算元数据；缺省字段沿用旧录制的 0 值兼容。"""
    agents = raw.get("agents", {})
    if not isinstance(agents, dict):
        raise _invalid(target, "budget.agents 必须是对象")
    for name, ledger in agents.items():
        if not isinstance(name, str) or not name:
            raise _invalid(target, "budget.agents 的键必须是非空字符串")
        if not isinstance(ledger, dict):
            raise _invalid(target, f"budget.agents.{name} 必须是预算账本对象")
        for field in ("used", "limit"):
            _validate_budget_number(ledger, field, target, f"budget.agents.{name}.{field}")
    total = raw.get("total")
    if total is not None:
        if not isinstance(total, dict):
            raise _invalid(target, "budget.total 必须是对象或 null")
        for field in ("used", "limit"):
            _validate_budget_number(total, field, target, f"budget.total.{field}")


def _validate_budget_number(ledger: dict[str, Any], field: str, target: Path, location: str) -> None:
    if field not in ledger:
        return
    value = ledger[field]
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise _invalid(target, f"{location} 必须是非负整数")


def _invalid(path: Path, reason: str) -> PlatoonError:
    return PlatoonError(ERR_INVALID_RECORDING, location=str(path), reason=f"录制文件非法：{reason}")
