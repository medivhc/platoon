"""tracekit 接入冒烟：跑一次完整任务闭环，校验 NDJSON 里的关键事件。"""

from __future__ import annotations

import json
from pathlib import Path

from tests.e2e.harness import WAIT, turn


def _read_events(directory: Path) -> list[dict]:
    events: list[dict] = []
    for path in sorted(directory.glob("*.ndjson")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                events.append(json.loads(line))
    return events


def test_tracing_emits_stage_dispatch_and_acceptance_events(api, launch, model, tmp_path):
    trace_dir = tmp_path / "trace"
    # 上一个用例可能已经初始化过进程级 tracer；先关闭再显式配置。
    api.shutdown_tracing()
    api.configure_tracing(directory=str(trace_dir), service="platoon-test")
    try:
        model.script(
            "pm",
            turn("delegate", to="dev", goal="写代码", acceptance="能跑"),
            WAIT,
            turn("reject", reason="缺少错误处理"),
            WAIT,
            turn("accept"),
            turn("deliver", status="success", artifact="release-1"),
        )
        model.script(
            "dev",
            turn("deliver", status="success", artifact="login.py"),
            turn("deliver", status="success", artifact="login_v2.py"),
        )
        org = launch()
        root = org.submit("交付登录功能", "可以登录", to="pm")
        org.wait_task(root, "succeeded")
        org.stop()
    finally:
        api.shutdown_tracing()

    events = _read_events(trace_dir)
    assert events, "没有写出任何 NDJSON 事件"
    assert {event["v"] for event in events} == {1}

    names = {event["event"] for event in events}
    assert {"pipeline.stage.start", "pipeline.stage.end", "task.dispatch", "acceptance.result"} <= names

    stages = {event["kv"]["stage"] for event in events if event["event"] == "pipeline.stage.start"}
    assert {"submit", "dispatch", "acceptance", "agent.turn"} <= stages
    end_stages = {event["kv"]["stage"] for event in events if event["event"] == "pipeline.stage.end"}
    assert stages == end_stages
    for event in events:
        if event["event"] == "pipeline.stage.end":
            assert int(event["kv"]["dur"]) >= 0

    dispatches = {
        (event["kv"]["source"], event["kv"]["target"])
        for event in events
        if event["event"] == "task.dispatch"
    }
    assert {("human", "pm"), ("pm", "dev")} <= dispatches

    deliveries = {
        (event["kv"]["by"], event["kv"]["result"], event["kv"]["next_state"])
        for event in events
        if event["event"] == "task.deliver"
    }
    assert {("dev", "success", "delivered"), ("pm", "success", "succeeded")} <= deliveries

    results = {event["kv"]["result"] for event in events if event["event"] == "acceptance.result"}
    assert results == {"accepted", "rejected"}
    rejected = next(
        event
        for event in events
        if event["event"] == "acceptance.result" and event["kv"]["result"] == "rejected"
    )
    assert rejected["level"] == "warn"

    # 同一次运行的事件共享进程根 trace，便于 tracekit 按 trace 聚合。
    assert len({event["trace"] for event in events}) == 1
    assert all(event["span"] != "0" for event in events)


def test_tracing_honours_env_service_and_level(tmp_path, monkeypatch):
    from platoon import tracing

    tracing.shutdown()
    monkeypatch.setenv("PLATOON_TRACE_SERVICE", "platoon-env")
    monkeypatch.setenv("PLATOON_TRACE_LEVEL", "warn")
    trace_dir = tmp_path / "trace"
    try:
        tracing.configure(directory=str(trace_dir))
        assert tracing.enabled()
        tracer = tracing._tracer
        assert tracer is not None
        assert tracer.service == "platoon-env"
        tracing.emit("tracing.probe")
        tracing.emit("tracing.probe", level="warn")
        tracing.flush()
    finally:
        tracing.shutdown()

    events = [event for event in _read_events(trace_dir) if event["event"] == "tracing.probe"]
    assert [event["level"] for event in events] == ["warn"]


def test_env_enabled_tracing_defaults_to_run_directory(tmp_path, monkeypatch):
    """只开 PLATOON_TRACE=on 时，事件落到运行目录的 trace 子目录。"""
    from platoon import tracing

    tracing.shutdown()
    monkeypatch.setenv("PLATOON_TRACE", "on")
    monkeypatch.delenv("PLATOON_TRACE_DIR", raising=False)
    monkeypatch.delenv("PLATOON_TRACE_PATH", raising=False)
    trace_dir = tmp_path / "run" / "trace"
    try:
        tracing.configure(default_directory=trace_dir)
        assert tracing.enabled()
        tracer = tracing._tracer
        assert tracer is not None
        assert tracer.dir == str(trace_dir)
        tracing.emit("tracing.probe")
        tracing.flush()
    finally:
        tracing.shutdown()

    events = [event for event in _read_events(trace_dir) if event["event"] == "tracing.probe"]
    assert len(events) == 1


def test_bad_trace_env_disables_tracing_without_raising(tmp_path, monkeypatch):
    """坏掉的 trace 环境变量不能反向拖垮业务启动。"""
    from platoon import tracing

    tracing.shutdown()
    monkeypatch.setenv("PLATOON_TRACE_DIR", str(tmp_path / "trace"))
    monkeypatch.setenv("PLATOON_TRACE_LEVEL", "definitely-not-a-level")
    try:
        tracing.ensure_configured()
        assert tracing.enabled() is False
        # 允许修正环境变量后在同一进程内重试，而不是永久记住失败。
        assert tracing._configured is False
    finally:
        tracing.shutdown()


def test_failed_tracer_init_does_not_poison_later_configure(tmp_path, monkeypatch):
    """tracer 初始化失败只禁用埋点，后续配置修正后仍可重新启用。"""
    from platoon import tracing

    tracing.shutdown()
    real_tracer = tracing.Tracer

    class BrokenTracer:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("disk unavailable")

    monkeypatch.setattr(tracing, "Tracer", BrokenTracer)
    try:
        tracing.configure(directory=tmp_path / "bad")
        assert tracing.enabled() is False

        monkeypatch.setattr(tracing, "Tracer", real_tracer)
        tracing.configure(directory=tmp_path / "good")
        assert tracing.enabled() is True
    finally:
        tracing.shutdown()


def test_trace_path_keeps_parent_directory_over_run_default(tmp_path, monkeypatch):
    """PLATOON_TRACE_PATH 应使用父目录，不能被运行目录默认值盖掉。"""
    from platoon import tracing

    tracing.shutdown()
    monkeypatch.setenv("PLATOON_TRACE_PATH", str(tmp_path / "segments" / "trace.ndjson"))
    monkeypatch.delenv("PLATOON_TRACE_DIR", raising=False)
    try:
        tracing.configure(default_directory=tmp_path / "should-not-be-used")
        tracer = tracing._tracer
        assert tracer is not None
        assert tracer.dir == str(tmp_path / "segments")
    finally:
        tracing.shutdown()
