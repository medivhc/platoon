"""并发与异常注入边界：限流、原子落盘、调度线程与邀请接受。

这些用例都只通过公开/共享内部接口工作，重点覆盖高并发窗口下的“恰好一次”
与“失败后仍保持完整状态”，避免把偶发的部分写入当成正常结果。
"""

from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from platoon._jsonio import write_json_atomic
from platoon.clock import LogicalClock
from platoon.errors import (
    ERR_INVITATION_NOT_PENDING,
    ERR_MEMBER_EXISTS,
    ERR_RATE_LIMITED,
    InternalError,
    PlatoonError,
)
from platoon.membership import MemberRegistry
from platoon.ratelimit import RateLimiter, RateLimitSpec
from platoon.scheduler import Scheduler


def _wait_until(probe: Any, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not probe():
        if time.monotonic() >= deadline:
            raise AssertionError("等待条件超时")
        time.sleep(0.005)


# ------------------------------------------------------------ 限流 ----
def test_rate_limiter_concurrent_acquire_accepts_exactly_the_limit() -> None:
    """并发抢限流窗口时，只有 ``max_requests`` 个请求被接受，其余全部被拒绝。"""
    limiter = RateLimiter(RateLimitSpec(max_requests=5, window_s=60), LogicalClock())
    workers = 16
    barrier = threading.Barrier(workers)
    accepted: list[str] = []
    rejected: list[str] = []
    outcome_lock = threading.Lock()

    def worker() -> None:
        barrier.wait(timeout=10)
        try:
            limiter.acquire()
        except PlatoonError as exc:
            with outcome_lock:
                rejected.append(exc.code)
        else:
            with outcome_lock:
                accepted.append("accepted")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(lambda _: worker(), range(workers)))

    assert len(accepted) == 5
    assert rejected == [ERR_RATE_LIMITED] * (workers - 5)


def test_rate_limiter_window_boundary_evicts_requests_at_the_cutoff() -> None:
    """窗口起点恰好等于 cutoff 的请求会被移出，边界时刻可以重新接受请求。"""
    clock = LogicalClock()
    limiter = RateLimiter(RateLimitSpec(max_requests=2, window_s=10), clock)

    limiter.acquire()
    clock.set(5.0)
    limiter.acquire()
    with pytest.raises(PlatoonError) as caught:
        limiter.acquire()
    assert caught.value.code == ERR_RATE_LIMITED

    # 第一条记录在 10.0 时恰好落在 cutoff 上，按 ``<=`` 规则应被淘汰。
    clock.set(10.0)
    limiter.acquire()
    # 第二条记录仍在窗口内，所以此时再次请求应被拒绝。
    with pytest.raises(PlatoonError) as caught:
        limiter.acquire()
    assert caught.value.code == ERR_RATE_LIMITED


# ------------------------------------------------------------ 原子落盘 ----
def test_write_json_atomic_concurrent_writers_never_expose_partial_json(tmp_path: Path) -> None:
    """多个写入者用各自的临时文件替换同一目标时，读者只能看到完整 JSON。"""
    target = tmp_path / "state.json"
    payloads = [{"writer": index, "items": [f"{index}-{item}" for item in range(200)]} for index in range(8)]
    barrier = threading.Barrier(len(payloads))
    stop = threading.Event()
    write_errors: list[BaseException] = []
    read_errors: list[BaseException] = []

    def writer(index: int) -> None:
        barrier.wait(timeout=10)
        try:
            for attempt in range(5):
                write_json_atomic(
                    target,
                    {**payloads[index], "attempt": attempt},
                    tmp_name=f".state.{index}.tmp",
                )
        except BaseException as exc:  # pragma: no cover - 只在并发缺陷时触发
            write_errors.append(exc)

    def reader() -> None:
        while not stop.is_set():
            if not target.exists():
                continue
            try:
                json.loads(target.read_text(encoding="utf-8"))
            except BaseException as exc:  # pragma: no cover - 只在部分写入时触发
                read_errors.append(exc)

    reader_thread = threading.Thread(target=reader)
    reader_thread.start()
    try:
        with ThreadPoolExecutor(max_workers=len(payloads)) as pool:
            list(pool.map(writer, range(len(payloads))))
    finally:
        stop.set()
        reader_thread.join(timeout=5)

    assert write_errors == []
    assert read_errors == []
    final = json.loads(target.read_text(encoding="utf-8"))
    assert final["writer"] in range(len(payloads))
    assert final["items"] == payloads[final["writer"]]["items"]
    assert sorted(path.name for path in tmp_path.iterdir()) == ["state.json"]


def test_write_json_atomic_serialization_failure_keeps_previous_target(tmp_path: Path) -> None:
    """序列化失败发生在落盘前，旧快照保持完整且不会留下半截临时文件。"""
    target = tmp_path / "state.json"
    target.write_text(json.dumps({"version": 1}), encoding="utf-8")

    with pytest.raises(TypeError):
        write_json_atomic(target, {"bad": object()})

    assert json.loads(target.read_text(encoding="utf-8")) == {"version": 1}
    assert sorted(path.name for path in tmp_path.iterdir()) == ["state.json"]


# ------------------------------------------------------------ 调度线程 ----
def test_scheduler_captures_event_panic_and_keeps_processing() -> None:
    """单个事件处理异常被记录后，调度线程仍继续处理后续事件与命令。"""
    scheduler = Scheduler(LogicalClock(), idle_wait_s=0.001)
    seen: list[str] = []
    done = threading.Event()

    def handle_event(event: str) -> None:
        seen.append(event)
        if event == "boom":
            raise RuntimeError("模拟事件处理崩溃")
        done.set()

    scheduler.event_handler = handle_event
    scheduler.start()
    try:
        scheduler.post_event("boom")
        scheduler.post_event("after")

        assert done.wait(timeout=5), "调度线程在事件异常后没有继续处理后续事件"
        assert seen == ["boom", "after"]
        panics = scheduler.panics
        assert [(phase, type(exc)) for phase, exc in panics] == [("loop", RuntimeError)]
        assert scheduler.call(lambda: "still-alive") == "still-alive"
    finally:
        scheduler.stop()


def test_scheduler_panic_handler_failure_stops_loop_and_surfaces_error() -> None:
    """异常处理器自己再崩溃时，调度线程停止并把嵌套异常暴露给调用方。"""
    scheduler = Scheduler(LogicalClock(), idle_wait_s=0.001)

    def handle_event(event: str) -> None:
        raise RuntimeError("事件崩溃")

    def handle_panic(phase: str, exc: BaseException) -> None:
        raise ValueError(f"处理器崩溃：{phase}")

    scheduler.event_handler = handle_event
    scheduler.panic_handler = handle_panic
    scheduler.start()
    try:
        scheduler.post_event("trigger")

        _wait_until(lambda: not scheduler.is_running())
        assert isinstance(scheduler.error, ValueError)
        with pytest.raises(InternalError):
            scheduler.call(lambda: "unreachable")
    finally:
        scheduler.stop()


def test_scheduler_rejects_commands_after_stop_and_stop_is_idempotent() -> None:
    """停止后不再接受新命令，重复停止不应抛异常或重启线程。"""
    scheduler = Scheduler(LogicalClock())
    scheduler.start()
    assert scheduler.call(lambda: 7) == 7

    scheduler.stop()
    scheduler.stop()

    assert not scheduler.is_running()
    with pytest.raises(InternalError):
        scheduler.call(lambda: 7)


# ------------------------------------------------------------ 邀请接受 ----
def test_concurrent_accept_of_one_invitation_joins_member_once(tmp_path: Path) -> None:
    """多个注册表并发接受同一 token 时，只允许一个成功，且成员只加入一次。"""
    store = tmp_path / "members.json"
    seed = {"alice": {"role": "owner"}}
    owner = MemberRegistry(seed, store=store)
    token = owner.invite("dave", actor="alice")["token"]
    registries = [MemberRegistry(seed, store=store) for _ in range(8)]
    barrier = threading.Barrier(len(registries))
    outcomes: list[str] = []
    outcome_lock = threading.Lock()

    def worker(registry: MemberRegistry) -> None:
        barrier.wait(timeout=10)
        try:
            registry.accept_invitation(token)
        except PlatoonError as exc:
            with outcome_lock:
                outcomes.append(exc.code)
        else:
            with outcome_lock:
                outcomes.append("accepted")

    with ThreadPoolExecutor(max_workers=len(registries)) as pool:
        list(pool.map(worker, registries))

    assert outcomes.count("accepted") == 1
    assert set(outcomes) - {"accepted"} <= {ERR_INVITATION_NOT_PENDING, ERR_MEMBER_EXISTS}

    final = MemberRegistry(seed, store=store)
    assert final.members(actor="alice")["dave"]["role"] == "member"
    assert final.invitation(token)["status"] == "accepted"
    accepted_events = final.audit_log(actor="alice", action="member.accept", outcome="ok")
    assert len(accepted_events) == 1
    assert accepted_events[0]["target"] == "dave"
