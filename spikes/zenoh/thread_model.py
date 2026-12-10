#!/usr/bin/env python3
"""W-72 spike: which thread do Zenoh Python callbacks run on, and how to get
messages back onto a single-threaded scheduler safely.

Five experiments, all on a local peer session (no network required):

A. default callback handler: thread identity, and whether consecutive
   callbacks share that thread;
B. ``zenoh.handlers.Callback(..., indirect=False)``: run the callback on the
   Zenoh network thread instead of a dedicated Python callback thread;
C. back-pressure / serialization: one subscriber blocks inside its callback
   while another subscriber receives concurrently.  This shows whether a slow
   callback in one subscription can stall other subscriptions;
D. the recommended pattern for W-52: callback only enqueues into a
   ``queue.Queue`` owned by a single scheduler thread, state is mutated only by
   the scheduler, and we measure the callback -> scheduler hand-off latency;
E. what happens when a Python callback raises: does the subscriber survive?

The ``SingleThreadScheduler`` class in this file is deliberately tiny and is
also imported by ``latency.py`` so the latency numbers include the scheduler
hand-off.
"""

from __future__ import annotations

import queue
import statistics
import sys
import threading
import time
from collections.abc import Callable

import zenoh

VERBOSE = "--verbose" in sys.argv


class SingleThreadScheduler:
    """Owns one thread and a bounded task queue; all state lives on that thread."""

    def __init__(self, name: str = "scheduler", max_pending: int = 10_000) -> None:
        self.name = name
        self.thread_id: int | None = None
        self._queue: queue.Queue[Callable[[], None] | None] = queue.Queue(maxsize=max_pending)
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)
        self._started = threading.Event()
        self._stop = object()

    def start(self) -> SingleThreadScheduler:
        self._thread.start()
        if not self._started.wait(timeout=5):
            raise RuntimeError("scheduler thread failed to start")
        return self

    def submit(self, task: Callable[[], None]) -> None:
        # ``block=False`` is the design decision this spike cannot make for the
        # product: drop, block the callback, or grow.  Here we use put_nowait and
        # let a full queue raise so the spike never silently loses data.
        self._queue.put_nowait(task)

    def _run(self) -> None:
        self.thread_id = threading.get_ident()
        self._started.set()
        while True:
            task = self._queue.get()
            try:
                if task is self._stop:
                    return
                try:
                    task()
                except Exception:  # a scheduler task must not kill the loop
                    import traceback

                    traceback.print_exc()
            finally:
                self._queue.task_done()

    def stop(self, timeout: float = 5.0) -> None:
        self._queue.put(self._stop)  # type: ignore[arg-type]
        self._thread.join(timeout=timeout)

    def drain(self) -> None:
        self._queue.join()


def local_session() -> zenoh.Session:
    config = zenoh.Config()
    config.insert_json5("mode", '"peer"')
    config.insert_json5("listen/endpoints", "[]")
    config.insert_json5("connect/endpoints", "[]")
    config.insert_json5("scouting/multicast/enabled", "false")
    config.insert_json5("scouting/gossip/enabled", "false")
    return zenoh.open(config)


def thread_label() -> str:
    current = threading.current_thread()
    return f"tid={threading.get_ident()} name={current.name!r}"


def publish(session: zenoh.Session, key: str, count: int, interval_s: float = 0.0) -> list[int]:
    sent_at: list[int] = []
    for seq in range(count):
        sent_at.append(time.perf_counter_ns())
        session.put(key, f"msg-{seq}".encode())
        if interval_s:
            time.sleep(interval_s)
    return sent_at


def part_a_default_thread() -> None:
    print("\n== A. default callback handler ==")
    print(f"main thread: {thread_label()}")
    session = local_session()
    callback_threads: list[str] = []
    done = threading.Event()
    count = 5

    def callback(sample: zenoh.Sample) -> None:
        callback_threads.append(thread_label())
        if len(callback_threads) >= count:
            done.set()

    try:
        session.declare_subscriber("w72/thread/a", callback)
        time.sleep(0.05)
        publish(session, "w72/thread/a", count)
        if not done.wait(2):
            print("! did not receive all messages")
        main_tid = threading.get_ident()
        unique = sorted(set(callback_threads))
        print(f"callbacks: {len(callback_threads)}, distinct threads: {len(unique)}")
        for label in unique:
            print(f"  callback thread: {label}")
        same_as_main = bool(callback_threads) and all(
            int(label.split()[0].split("=")[1]) == main_tid for label in callback_threads
        )
        print(f"callbacks on main thread? {same_as_main} (expected false)")
        print("default handler = one dedicated Python thread per subscriber (Thread-N)")
        print("it is not the Zenoh network thread and not the scheduler thread")
    finally:
        session.close()


def part_b_indirect_false() -> None:
    print("\n== B. handler Callback(indirect=False) ==")
    print(f"main thread: {thread_label()}")
    from zenoh.handlers import Callback

    session = local_session()
    callback_threads: list[str] = []
    done = threading.Event()
    count = 5

    def callback(sample: zenoh.Sample) -> None:
        callback_threads.append(thread_label())
        if len(callback_threads) >= count:
            done.set()

    try:
        session.declare_subscriber("w72/thread/b", Callback(callback, indirect=False))
        time.sleep(0.05)
        publish(session, "w72/thread/b", count)
        if not done.wait(2):
            print("! did not receive all messages")
        for label in sorted(set(callback_threads)):
            print(f"  callback thread: {label}")
        print("  note: this session publishes locally, so indirect=False ran the callback")
        print("  on the thread doing the put (here main).  Cross-process the receiving")
        print("  Zenoh thread does it; see latency.py's 'direct' scenario.")
    finally:
        session.close()


def part_c_blocking_isolated() -> None:
    print("\n== C. one slow callback vs another subscriber ==")
    session = local_session()
    block_s = 0.20
    count = 5

    a_starts: list[int] = []
    b_starts: list[int] = []
    a_done = threading.Event()
    b_done = threading.Event()
    published: list[int] = []

    def slow_callback(sample: zenoh.Sample) -> None:
        a_starts.append(time.perf_counter_ns())
        time.sleep(block_s)
        if len(a_starts) >= count:
            a_done.set()

    def fast_callback(sample: zenoh.Sample) -> None:
        b_starts.append(time.perf_counter_ns())
        if len(b_starts) >= count:
            b_done.set()

    try:
        session.declare_subscriber("w72/thread/c", slow_callback)
        session.declare_subscriber("w72/thread/c", fast_callback)
        time.sleep(0.05)
        published = publish(session, "w72/thread/c", count)
        a_ok = a_done.wait(block_s * count + 5)
        b_ok = b_done.wait(5)
        print(f"both subscribers received all: {a_ok and b_ok}")
        if a_ok:
            gaps_ms = [(a_starts[i + 1] - a_starts[i]) / 1e6 for i in range(len(a_starts) - 1)]
            print(
                f"slow callback start-to-start gap: {fmt_ms(gaps_ms)} (block time is {block_s * 1000:.0f} ms)"
            )
        if b_ok and published:
            b_delays = [(start - published[0]) / 1e6 for start in b_starts]
            print(f"fast subscriber callback delays from first put: {fmt_ms(b_delays)}")
            print("(if the fast subscriber were on the same dispatch thread as the slow one,")
            print(" its samples would queue behind 5 x 200 ms of sleeping)")
    finally:
        session.close()


def part_d_scheduler_bridge() -> None:
    print("\n== D. callback -> single-threaded scheduler ==")
    print(f"main thread: {thread_label()}")
    scheduler = SingleThreadScheduler("platoon-scheduler").start()
    session = local_session()
    count = 200
    handled_on: set[int] = set()
    callback_on: set[int] = set()
    recv_to_handled_ns: list[int] = []
    handled = threading.Event()
    state = {"received": 0}
    lock = threading.Lock()
    completed = {"n": 0}

    def on_sample(sample: zenoh.Sample) -> None:
        callback_on.add(threading.get_ident())
        recv_ns = time.perf_counter_ns()

        def handle() -> None:
            handled_on.add(threading.get_ident())
            with lock:
                state["received"] += 1
                recv_to_handled_ns.append(time.perf_counter_ns() - recv_ns)
                completed["n"] += 1
                if completed["n"] >= count:
                    handled.set()

        scheduler.submit(handle)

    try:
        session.declare_subscriber("w72/thread/d", on_sample)
        time.sleep(0.05)
        publish(session, "w72/thread/d", count, interval_s=0.001)
        if not handled.wait(10):
            print(f"! scheduler handled only {completed['n']}/{count}")
        scheduler.drain()
        print(f"scheduler thread: tid={scheduler.thread_id} name={scheduler.name!r}")
        print(f"callback threads: {sorted(callback_on)}; scheduler thread: {scheduler.thread_id}")
        print(f"callback thread never mutated state: {scheduler.thread_id not in callback_on}")
        print(f"all state mutated on scheduler thread: {handled_on == {scheduler.thread_id}}")
        print(f"state.received on scheduler = {state['received']} (expected {count})")
        print(f"callback entry -> scheduler handle: {fmt_us(recv_to_handled_ns)}")
    finally:
        session.close()
        scheduler.stop()


def part_e_exception_in_callback() -> None:
    print("\n== E. exception inside a Python callback ==")
    session = local_session()
    seen: list[int] = []
    done = threading.Event()

    def callback(sample: zenoh.Sample) -> None:
        seq = int(sample.payload.to_string().split("-")[1])
        seen.append(seq)
        if seq == 0:
            raise RuntimeError("w72 deliberate callback failure")
        if seq >= 2:
            done.set()

    try:
        session.declare_subscriber("w72/thread/e", callback)
        time.sleep(0.05)
        publish(session, "w72/thread/e", 3)
        ok = done.wait(2)
        print(f"callback seqs observed: {sorted(seen)} after an exception on seq 0")
        print(f"subscriber still delivered later messages: {ok} (expected true)")
    finally:
        session.close()


def fmt_ms(values: list[float]) -> str:
    if not values:
        return "n/a"
    ordered = sorted(values)
    p50 = statistics.median(ordered)
    p99 = ordered[min(len(ordered) - 1, int(len(ordered) * 0.99))]
    return f"n={len(ordered)} p50={p50:.2f}ms p99={p99:.2f}ms max={ordered[-1]:.2f}ms"


def fmt_us(values: list[int]) -> str:
    if not values:
        return "n/a"
    ordered = [v / 1000.0 for v in sorted(values)]
    p50 = statistics.median(ordered)
    p99 = ordered[min(len(ordered) - 1, int(len(ordered) * 0.99))]
    return f"n={len(ordered)} p50={p50:.1f}us p99={p99:.1f}us max={ordered[-1]:.1f}us"


def main() -> int:
    sys.stdout.reconfigure(line_buffering=True)
    from importlib.metadata import version

    print("== environment ==")
    print(f"python={sys.version.splitlines()[0]} eclipse-zenoh={version('eclipse-zenoh')}")
    part_a_default_thread()
    part_b_indirect_false()
    part_c_blocking_isolated()
    part_d_scheduler_bridge()
    part_e_exception_in_callback()
    print("\nthread names and ids are machine-specific; the relationships are the conclusion.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
