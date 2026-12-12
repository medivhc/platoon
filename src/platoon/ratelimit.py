"""外部请求限流：固定窗口计数，超过阈值时直接拒绝（F-SUP-006）。

限流只作用于会改变组织状态的人类/API 请求；查询、回放注入和 agent 内部动作不受影响。
回放使用录制中的历史请求，必须按原位置全部执行，因此回放模式不创建限流器。
"""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass

from .clock import Clock
from .errors import ERR_RATE_LIMITED, PlatoonError


@dataclass(frozen=True)
class RateLimitSpec:
    """组织声明中的 ``rate_limit``；``max_requests <= 0`` 表示不限制。"""

    max_requests: int = 0
    window_s: float = 60.0

    @property
    def enabled(self) -> bool:
        return self.max_requests > 0


class RateLimiter:
    """滑动窗口计数器：窗口内第 ``max_requests + 1`` 次请求被拒绝。"""

    def __init__(self, spec: RateLimitSpec, clock: Clock) -> None:
        self._spec = spec
        self._clock = clock
        self._accepted: deque[float] = deque()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        """记录一次请求；超过阈值时抛 ``PlatoonError(rate_limited)``。"""
        if not self._spec.enabled:
            return
        now = self._clock.now()
        cutoff = now - self._spec.window_s
        with self._lock:
            while self._accepted and self._accepted[0] <= cutoff:
                self._accepted.popleft()
            if len(self._accepted) >= self._spec.max_requests:
                raise PlatoonError(
                    ERR_RATE_LIMITED,
                    reason=(
                        f"请求超过限流阈值：{self._spec.window_s:g}s 内最多 {self._spec.max_requests} 次"
                    ),
                )
            self._accepted.append(now)
