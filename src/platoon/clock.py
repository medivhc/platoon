"""时钟抽象：真实运行时用单调时钟，回放时用逻辑时间。"""

from __future__ import annotations

import time
from typing import Protocol


class Clock(Protocol):
    """只需要“现在”，不要求墙钟语义。"""

    def now(self) -> float: ...


class RealClock:
    """真实单调时钟；心跳与超时使用。"""

    def now(self) -> float:
        return time.monotonic()


class LogicalClock:
    """回放用逻辑时钟，由录制事件推进。"""

    def __init__(self, start: float = 0.0) -> None:
        self._now = start

    def now(self) -> float:
        return self._now

    def advance(self, seconds: float) -> float:
        self._now += seconds
        return self._now

    def set(self, value: float) -> None:
        self._now = value
