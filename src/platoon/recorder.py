"""录制：消息、任务事件、模型调用、组织声明与人类操作位置。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeAlias

Recording: TypeAlias = dict[str, list[dict[str, Any]]]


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

    def __init__(self) -> None:
        raise NotImplementedError("Recorder 尚未实现")

    def next_input_seq(self) -> int:
        raise NotImplementedError("Recorder.next_input_seq 尚未实现")

    def record_message(
        self,
        *,
        source: str,
        target: str,
        event: str,
        task: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        raise NotImplementedError("Recorder.record_message 尚未实现")

    def record_task_event(self, task: str, state: str) -> None:
        raise NotImplementedError("Recorder.record_task_event 尚未实现")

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
        raise NotImplementedError("Recorder.record_model_call 尚未实现")

    def record_human_action(
        self,
        *,
        action: str,
        payload: Any,
        after_seq: int | None = None,
    ) -> None:
        raise NotImplementedError("Recorder.record_human_action 尚未实现")

    def snapshot(self) -> dict[str, Any]:
        raise NotImplementedError("Recorder.snapshot 尚未实现")

    def export(self, path: Path) -> Path:
        raise NotImplementedError("Recorder.export 尚未实现")


def load_recording(path: Path) -> dict[str, list[dict[str, Any]]]:
    """读取录制并返回契约要求的 messages / task_events / model_calls。"""
    raise NotImplementedError("load_recording 尚未实现")
