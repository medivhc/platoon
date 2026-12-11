#!/usr/bin/env python3
"""W-72 spike: same-host, cross-process Zenoh publish -> receive latency.

Two OS processes, connected directly peer-to-peer over TCP loopback:

    subscriber process            publisher process
    listen tcp/127.0.0.1:<p>  <--- connect tcp/127.0.0.1:<p>
    key: w72/spike/latency

Payload is ``struct.pack("!QQ", seq, send_ns)`` where ``send_ns`` comes from
``time.perf_counter_ns()``.  On Linux ``CLOCK_MONOTONIC`` is system-wide, so
two processes on the same host can subtract these timestamps; this is NOT
valid across hosts.  Measurements include Zenoh transport + the Python
callback hand-off, and optionally the hand-off into a single scheduler thread
(the same pattern as W-52 will need).

Usage (orchestrator; also runs the worker roles internally):

    .venv/bin/python latency.py
    .venv/bin/python latency.py --messages 5000 --paced-messages 500 --paced-interval-ms 10

This script is a measurement tool, not a test: it prints JSON results and
exits non-zero only on execution errors.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import select
import socket
import statistics
import struct
import subprocess
import sys
import threading
import time
from collections.abc import Sequence

KEY = "w72/spike/latency"
PAYLOAD = struct.Struct("!QQ")


def free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def peer_config(*, listen_port: int | None, connect_port: int | None) -> object:
    import zenoh

    config = zenoh.Config()
    config.insert_json5("mode", '"peer"')
    config.insert_json5("scouting/multicast/enabled", "false")
    config.insert_json5("scouting/gossip/enabled", "false")
    config.insert_json5("listen/endpoints", f'["tcp/127.0.0.1:{listen_port}"]' if listen_port else "[]")
    config.insert_json5("connect/endpoints", f'["tcp/127.0.0.1:{connect_port}"]' if connect_port else "[]")
    return config


def percentile_us(values_ns: Sequence[int], p: float) -> float | None:
    if not values_ns:
        return None
    ordered = sorted(values_ns)
    rank = max(0, min(len(ordered) - 1, math.ceil(p / 100.0 * len(ordered)) - 1))
    return ordered[rank] / 1000.0


def summarize_us(values_ns: Sequence[int]) -> dict[str, float | int | None]:
    if not values_ns:
        return {"n": 0, "p50_us": None, "p90_us": None, "p99_us": None, "max_us": None, "mean_us": None}
    return {
        "n": len(values_ns),
        "p50_us": round(percentile_us(values_ns, 50) or 0.0, 1),
        "p90_us": round(percentile_us(values_ns, 90) or 0.0, 1),
        "p99_us": round(percentile_us(values_ns, 99) or 0.0, 1),
        "max_us": round(max(values_ns) / 1000.0, 1),
        "mean_us": round(statistics.fmean(values_ns) / 1000.0, 1),
    }


def run_subscriber(args: argparse.Namespace) -> int:
    import zenoh
    from thread_model import SingleThreadScheduler

    first_seq = args.warmup
    last_seq = args.warmup + args.messages - 1
    callback_latencies: list[int] = []
    scheduler_latencies: list[int] = []
    received_seqs: set[int] = set()
    callback_threads: set[str] = set()
    main_thread_name = threading.current_thread().name
    arrival_lock = threading.Lock()
    arrival_state = {"max": first_seq - 1, "out_of_order": 0}
    handled_state = {"max": first_seq - 1, "out_of_order": 0}
    handled_total = 0
    active_lock = threading.Lock()
    active_state = {"now": 0, "max": 0}
    done = threading.Event()
    scheduler = SingleThreadScheduler("latency-scheduler").start()
    session = zenoh.open(peer_config(listen_port=args.port, connect_port=None))

    def on_sample(sample: zenoh.Sample) -> None:
        callback_threads.add(threading.current_thread().name)
        with active_lock:
            active_state["now"] += 1
            active_state["max"] = max(active_state["max"], active_state["now"])
        try:
            recv_ns = time.perf_counter_ns()
            try:
                seq, sent_ns = PAYLOAD.unpack(sample.payload.to_bytes())
            except Exception as exc:  # malformed payload is a spike bug
                print(f"bad payload: {exc}", file=sys.stderr, flush=True)
                return
            if seq < first_seq:
                return
            with arrival_lock:
                if seq < arrival_state["max"]:
                    arrival_state["out_of_order"] += 1
                arrival_state["max"] = max(arrival_state["max"], seq)
            callback_latencies.append(recv_ns - sent_ns)

            def handle() -> None:
                nonlocal handled_total
                handled_total += 1
                if seq < handled_state["max"]:
                    handled_state["out_of_order"] += 1
                handled_state["max"] = max(handled_state["max"], seq)
                scheduler_latencies.append(time.perf_counter_ns() - sent_ns)
                received_seqs.add(seq)
                if seq == last_seq:
                    done.set()

            scheduler.submit(handle)
        finally:
            with active_lock:
                active_state["now"] -= 1

    try:
        if args.direct:
            from zenoh.handlers import Callback

            session.declare_subscriber(KEY, Callback(on_sample, indirect=False))
        else:
            session.declare_subscriber(KEY, on_sample)
        print(f"READY {os.getpid()}", flush=True)
        deadline = time.monotonic() + args.timeout_s
        while not done.is_set() and time.monotonic() < deadline:
            done.wait(0.1)
        # A couple of scheduler turns let the queue drain before the report.
        time.sleep(0.2)
        scheduler.drain()
        result = {
            "role": "subscriber",
            "pid": os.getpid(),
            "messages": args.messages,
            "warmup": args.warmup,
            "interval_ms": args.interval_ms,
            "received": len(received_seqs),
            "lost": args.messages - len(received_seqs),
            "duplicates": handled_total - len(received_seqs),
            "callback_out_of_order": arrival_state["out_of_order"],
            "scheduler_out_of_order": handled_state["out_of_order"],
            "max_concurrent_callbacks": active_state["max"],
            "callback_entry": summarize_us(callback_latencies),
            "after_scheduler": summarize_us(scheduler_latencies),
            "timed_out": not done.is_set(),
            "direct": args.direct,
            "main_thread": main_thread_name,
            "callback_threads": sorted(callback_threads),
            "scheduler_thread": scheduler.name,
        }
        print("RESULT " + json.dumps(result), flush=True)
    finally:
        session.close()
        scheduler.stop()
    return 0


def run_publisher(args: argparse.Namespace) -> int:
    import zenoh

    session = zenoh.open(peer_config(listen_port=None, connect_port=args.port))
    publisher = session.declare_publisher(KEY)
    try:
        time.sleep(0.3)  # let the publication path establish after connect
        total = args.warmup + args.messages
        started = time.perf_counter()
        for seq in range(total):
            sent_ns = time.perf_counter_ns()
            publisher.put(PAYLOAD.pack(seq, sent_ns))
            if args.interval_ms and seq >= args.warmup:
                time.sleep(args.interval_ms / 1000.0)
        elapsed = time.perf_counter() - started
        print(
            f"PUB_DONE total={total} timed={args.messages} elapsed_s={elapsed:.3f} "
            f"rate_per_s={total / elapsed:.1f}",
            flush=True,
        )
        time.sleep(0.3)  # give the transport a moment to flush before close
    finally:
        publisher.undeclare()
        session.close()
    return 0


def read_until(stream, prefix: str, timeout_s: float) -> str | None:
    deadline = time.monotonic() + timeout_s
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        readable, _, _ = select.select([stream], [], [], remaining)
        if not readable:
            return None
        line = stream.readline()
        if not line:
            return None
        line = line.rstrip("\n")
        print(f"  worker: {line}")
        if line.startswith(prefix):
            return line


def run_one_scenario(
    args: argparse.Namespace, label: str, messages: int, interval_ms: float, *, direct: bool = False
) -> dict:
    port = free_loopback_port()
    worker = [sys.executable, os.path.abspath(__file__), "worker"]
    common = [
        "--port",
        str(port),
        "--messages",
        str(messages),
        "--warmup",
        str(args.warmup),
        "--timeout-s",
        str(args.timeout_s),
    ]
    print(
        f"\n== scenario {label}: messages={messages} interval={interval_ms}ms "
        f"warmup={args.warmup} direct={direct} =="
    )

    sub_cmd = [*worker, "--role", "sub", *common, "--interval-ms", "0"]
    if direct:
        sub_cmd.append("--direct")
    sub = subprocess.Popen(
        sub_cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        ready = read_until(sub.stdout, "READY", timeout_s=args.timeout_s)
        if ready is None:
            err = sub.stderr.read() if sub.poll() is not None else "(still running)"
            raise RuntimeError(f"subscriber never became ready; stderr={err!r}")
        pub = subprocess.Popen(
            [
                *worker,
                "--role",
                "pub",
                *common,
                "--interval-ms",
                str(interval_ms),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        pub_out, pub_err = pub.communicate(timeout=args.timeout_s)
        for line in pub_out.splitlines():
            print(f"  worker: {line}")
        if pub.returncode != 0:
            raise RuntimeError(f"publisher failed rc={pub.returncode}: {pub_err}")

        line = read_until(sub.stdout, "RESULT", timeout_s=args.timeout_s)
        if line is None:
            raise RuntimeError(f"subscriber produced no RESULT line; stderr={sub.stderr.read()!r}")
        result = json.loads(line.removeprefix("RESULT "))
        result["scenario"] = label
        stderr = sub.stderr.read() if sub.poll() is not None else ""
        if stderr.strip():
            print(f"  subscriber stderr: {stderr.strip()}")
        return result
    finally:
        if sub.poll() is None:
            sub.kill()
        sub.wait(timeout=10)


def print_scenario(result: dict) -> None:
    entry = result["callback_entry"]
    after = result["after_scheduler"]
    print(
        f"sent={result['messages']} received={result['received']} lost={result['lost']} "
        f"timed_out={result['timed_out']} callback_ooo={result['callback_out_of_order']} "
        f"scheduler_ooo={result['scheduler_out_of_order']} "
        f"max_concurrent_callbacks={result['max_concurrent_callbacks']}"
    )
    print(
        f"  callback threads={result['callback_threads']} main={result['main_thread']} "
        f"scheduler={result['scheduler_thread']} direct={result['direct']}"
    )
    print(
        "  callback entry     : "
        f"p50={entry['p50_us']}us p90={entry['p90_us']}us p99={entry['p99_us']}us "
        f"max={entry['max_us']}us"
    )
    print(
        "  after scheduler hop: "
        f"p50={after['p50_us']}us p90={after['p90_us']}us p99={after['p99_us']}us "
        f"max={after['max_us']}us"
    )


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(line_buffering=True)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", nargs="?", default="orchestrator", choices=["orchestrator", "worker"])
    parser.add_argument("--role", dest="worker_role", choices=["sub", "pub"])
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--messages", type=int, default=2000)
    parser.add_argument("--paced-messages", type=int, default=300)
    parser.add_argument("--paced-interval-ms", type=float, default=5.0)
    parser.add_argument("--direct-messages", type=int, default=2000)
    parser.add_argument("--direct-interval-ms", type=float, default=0.0)
    parser.add_argument("--warmup", type=int, default=100)
    parser.add_argument("--timeout-s", type=float, default=30.0)
    parser.add_argument("--interval-ms", type=float, default=0.0)
    parser.add_argument("--direct", action="store_true", help="subscriber callback on the Zenoh thread")
    args = parser.parse_args(argv)

    if args.role == "worker" and args.worker_role == "sub":
        return run_subscriber(args)
    if args.role == "worker" and args.worker_role == "pub":
        return run_publisher(args)

    from importlib.metadata import version

    print("== environment ==")
    print(
        f"python={sys.version.splitlines()[0]} eclipse-zenoh={version('eclipse-zenoh')} "
        f"platform={sys.platform}"
    )

    results = [
        run_one_scenario(args, "burst", args.messages, 0.0),
        run_one_scenario(args, "paced", args.paced_messages, args.paced_interval_ms),
        run_one_scenario(
            args,
            "direct",
            args.direct_messages,
            args.direct_interval_ms,
            direct=True,
        ),
    ]
    print("\n== summary ==")
    for result in results:
        print(f"[{result['scenario']}]")
        print_scenario(result)
    print("\nJSON:")
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
