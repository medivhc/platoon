"""时钟抽象：真实运行时用单调时钟，回放时用逻辑时间。"""

from __future__ import annotations

from typing import Protocol


class Clock(Protocol):
    """只需要“现在”，不要求墙钟语义。"""

    def now(self) -> float: ...


class RealClock:
    """真实单调时钟；心跳与超时使用。"""

    def now(self) -> float:
        raise NotImplementedError("RealClock.now 尚未实现")


class LogicalClock:
    """回放用逻辑时钟，由录制事件推进。"""

    def __init__(self, start: float = 0.0) -> None:
        raise NotImplementedError("LogicalClock 尚未实现")

    def now(self) -> float:
        raise NotImplementedError("LogicalClock.now 尚未实现")

    def advance(self, seconds: float) -> float:
        raise NotImplementedError("LogicalClock.advance 尚未实现")

    def set(self, value: float) -> None:
        raise NotImplementedError("LogicalClock.set 尚未实现")
