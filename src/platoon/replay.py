"""回放：读取录制，构造 replay 模式的 Org，同步重放到终点。"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .org import Org


class ReplayModel:
    """按 (role, 第 n 次决策尝试) 返回录制中的结果，不触碰真实模型。"""

    def __init__(self, calls: list[dict[str, Any]]) -> None:
        raise NotImplementedError("ReplayModel 尚未实现")

    def next_turn(self, role: str, observation: Any) -> dict[str, Any] | None:
        raise NotImplementedError("ReplayModel.next_turn 尚未实现")


class Replayer:
    def __init__(self, recording: dict[str, Any], *, model: Any = None) -> None:
        raise NotImplementedError("Replayer 尚未实现")

    def run(self) -> Org:
        raise NotImplementedError("Replayer.run 尚未实现")


def replay(recording: Path, *, model: Any) -> Org:
    raise NotImplementedError("replay 尚未实现")
