"""单线程调度基础设施：入站命令队列、事件 FIFO、定时器与快照发布。

本模块只依赖时钟、错误和传入的回调/队列，不 import 业务模块。
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from .clock import Clock
from .errors import InternalError

T = TypeVar("T")


@dataclass
class PendingCommand(Generic[T]):
    """测试线程投递到调度线程上的一个同步命令。"""

    fn: Callable[[], T]
    future: Future[T]


@dataclass(frozen=True)
class Timer:
    """到期后执行的定时器。"""

    deadline: float
    callback: Callable[[], None]


class Scheduler:
    """只在一个后台线程里修改运行时状态。"""

    def __init__(self, clock: Clock, *, idle_wait_s: float = 0.005) -> None:
        raise NotImplementedError("Scheduler 尚未实现")

    def start(self) -> None:
        raise NotImplementedError("Scheduler.start 尚未实现")

    def stop(self, *, timeout: float = 1.0) -> None:
        raise NotImplementedError("Scheduler.stop 尚未实现")

    def call(self, command: Callable[[], T]) -> T:
        """投递命令、等待其完成并返回结果；异常原样抛回调用线程。"""
        raise NotImplementedError("Scheduler.call 尚未实现")

    def post_event(self, event: Any) -> None:
        raise NotImplementedError("Scheduler.post_event 尚未实现")

    def post_timer(self, deadline: float, callback: Callable[[], None]) -> None:
        raise NotImplementedError("Scheduler.post_timer 尚未实现")

    def is_running(self) -> bool:
        raise NotImplementedError("Scheduler.is_running 尚未实现")

    def join(self, *, timeout: float = 1.0) -> None:
        raise NotImplementedError("Scheduler.join 尚未实现")

    def _run(self) -> None:
        raise InternalError("Scheduler._run 尚未实现")
