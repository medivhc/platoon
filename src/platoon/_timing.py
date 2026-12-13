"""回放与对比循环的时钟与超时守卫。

回放/对比都要等调度器到达静止点，但不能无限等待。直接用一个绝对的
``monotonic`` 截止时间有两个稳定性问题：

- 系统时钟被人为调整或虚拟化环境暂停后，单次循环可能观察到很大的时间跨度，
  活跃的回放会被误判为超时；
- 长时间的合法回放没有“进度预算”概念，慢机器上固定超时更容易误伤。

``ProgressTimeout`` 用每次循环的时间跨度识别时钟跳变，并提供 ``progress()``
让调用方在有实际进展时重置预算。真实卡顿（循环间隔很小但不前进）仍会超时。
"""

from __future__ import annotations

import time


def now() -> float:
    """当前单调时钟；单独包一层便于测试注入跳变。"""
    return time.monotonic()


def sleep(seconds: float) -> None:
    """可替换的睡眠函数，测试中不真正等待。"""
    time.sleep(seconds)


class ProgressTimeout:
    """带时钟跳变检测的超时守卫。"""

    def __init__(self, timeout: float, *, jump_threshold: float | None = None) -> None:
        if timeout <= 0:
            raise ValueError("timeout 必须为正数")
        self.timeout = timeout
        # 单次循环的时间跨度超过该阈值时视为时钟跳变，而不是真实停顿。
        self.jump_threshold = timeout if jump_threshold is None else jump_threshold
        self._last = now()
        self._deadline = self._last + timeout

    def expired(self) -> bool:
        current = now()
        delta = current - self._last
        if delta < 0 or delta > self.jump_threshold:
            # 时钟倒退或向前跳变：不消耗回放预算，从当前时刻重新计时。
            self._deadline = current + self.timeout
        self._last = current
        return current >= self._deadline

    def progress(self) -> None:
        """记录一次实际进展，重置超时预算。"""
        self._deadline = now() + self.timeout
