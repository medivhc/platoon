"""单线程调度基础设施：入站命令队列、事件 FIFO、定时器与快照发布。

本模块只依赖时钟、错误和传入的回调/队列，不 import 业务模块。
"""

from __future__ import annotations

import heapq
import queue
import threading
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
        self._clock = clock
        self._idle_wait_s = idle_wait_s
        self._commands: queue.Queue[PendingCommand[Any]] = queue.Queue()
        # 事件按优先级降序处理；同级先按截止时间升序（无截止时间排最后），
        # 再按递增序号保持 FIFO。命令队列仍保持 FIFO，因为命令本身是外部
        # 同步 API 的调用顺序。
        self._events: queue.PriorityQueue[tuple[int, bool, float, int, Any]] = queue.PriorityQueue()
        self._event_lock = threading.Lock()
        self._event_seq = 0
        self._timers: list[tuple[float, int, Callable[[], None]]] = []
        self._timers_lock = threading.Lock()
        self._timer_seq = 0
        self._stop_event = threading.Event()
        # 新命令/事件/定时器到达时唤醒空闲中的调度线程，避免固定 5ms 轮询把单轮延迟
        # 抬高一个数量级；事件顺序仍由队列 FIFO 决定。
        self._wake_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._error: BaseException | None = None
        self._panics: list[tuple[str, BaseException]] = []
        self._busy = False
        self.event_handler: Callable[[Any], None] | None = None
        self.tick_handler: Callable[[], None] | None = None
        # GA 加固：事件/定时器里的未捕获异常不再直接杀死调度线程。
        self.panic_handler: Callable[[str, BaseException], None] | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop_event.clear()
        self._wake_event.clear()
        self._thread = threading.Thread(target=self._run, name="platoon-scheduler", daemon=True)
        self._thread.start()

    def stop(self, *, timeout: float = 1.0) -> None:
        self._stop_event.set()
        self._wake_event.set()
        thread = self._thread
        if thread is None:
            return
        if thread is not threading.current_thread():
            thread.join(timeout)
        self._thread = None
        self._fail_pending(InternalError("调度器已停止"))

    def call(self, command: Callable[[], T]) -> T:
        """投递命令、等待其完成并返回结果；异常原样抛回调用线程。"""
        if self._thread is None or not self._thread.is_alive():
            raise InternalError("调度器未运行")
        if threading.current_thread() is self._thread:
            return command()
        future: Future[T] = Future()
        self._commands.put(PendingCommand(command, future))
        self._wake_event.set()
        return future.result()

    def post_event(
        self,
        event: Any,
        *,
        priority: int = 0,
        deadline: float | None = None,
    ) -> None:
        with self._event_lock:
            self._event_seq += 1
            sequence = self._event_seq
        self._events.put(
            (
                -priority,
                deadline is None,
                0.0 if deadline is None else deadline,
                sequence,
                event,
            )
        )
        self._wake_event.set()

    def post_timer(self, deadline: float, callback: Callable[[], None]) -> None:
        with self._timers_lock:
            self._timer_seq += 1
            heapq.heappush(self._timers, (deadline, self._timer_seq, callback))
        self._wake_event.set()

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def is_idle(self) -> bool:
        """当前没有正在处理的命令/事件，且入站队列为空（用于同步回放）。"""
        return not self._busy and self._commands.empty() and self._events.empty()

    def has_pending_inputs(self) -> bool:
        """是否仍有排队中的外部命令、事件或定时器（不包含正在处理的回调）。"""
        if not self._commands.empty() or not self._events.empty():
            return True
        with self._timers_lock:
            return bool(self._timers)

    def join(self, *, timeout: float = 1.0) -> None:
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)

    @property
    def error(self) -> BaseException | None:
        return self._error

    @property
    def panics(self) -> list[tuple[str, BaseException]]:
        """已捕获的调度线程异常（阶段, 异常），用于诊断。"""
        return list(self._panics)

    def _run(self) -> None:
        try:
            while not self._stop_event.is_set():
                self._busy = True
                did_work = False
                try:
                    did_work = self._drain_commands()
                    did_work = self._drain_one_event() or did_work
                    did_work = self._run_due_timers() or did_work
                    if self.tick_handler is not None:
                        self.tick_handler()
                except (KeyboardInterrupt, SystemExit):
                    raise
                except BaseException as exc:  # pragma: no cover - 防御性兜底
                    self._capture_panic("loop", exc)
                finally:
                    self._busy = False
                if not did_work:
                    self._wake_event.wait(self._idle_wait_s)
                    self._wake_event.clear()
        except BaseException as exc:  # pragma: no cover - 防御性兜底
            self._error = exc
            self._fail_pending(exc)
            self._stop_event.set()
        finally:
            self._fail_pending(InternalError("调度器已停止"))

    def _capture_panic(self, phase: str, exc: BaseException) -> None:
        self._panics.append((phase, exc))
        handler = self.panic_handler
        if handler is None:
            return
        try:
            handler(phase, exc)
        except BaseException as nested:  # 处理器自己再崩就把调度器停下，避免静默空转
            self._error = nested
            self._fail_pending(nested)
            self._stop_event.set()

    def _drain_commands(self) -> bool:
        did_work = False
        while True:
            try:
                pending = self._commands.get_nowait()
            except queue.Empty:
                return did_work
            did_work = True
            if pending.future.cancelled():
                continue
            try:
                result = pending.fn()
                # 命令产生的内部事件在命令返回前处理完，让失败能回到调用线程。
                self._drain_all_events()
                pending.future.set_result(result)
            except BaseException as exc:
                pending.future.set_exception(exc)

    def _drain_all_events(self) -> None:
        while self._drain_one_event():
            pass

    def _drain_one_event(self) -> bool:
        try:
            _, _, _, _, event = self._events.get_nowait()
        except queue.Empty:
            return False
        if self.event_handler is not None:
            self.event_handler(event)
        return True

    def _run_due_timers(self) -> bool:
        now = self._clock.now()
        did_work = False
        while True:
            with self._timers_lock:
                if not self._timers or self._timers[0][0] > now:
                    return did_work
                _, _, callback = heapq.heappop(self._timers)
            did_work = True
            callback()
            now = self._clock.now()

    def _fail_pending(self, exc: BaseException) -> None:
        while True:
            try:
                pending = self._commands.get_nowait()
            except queue.Empty:
                return
            if not pending.future.done():
                pending.future.set_exception(exc)
