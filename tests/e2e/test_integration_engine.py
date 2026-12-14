"""W-I1 编排自举：组织声明接入外部执行引擎，并让录制携带 trace 索引。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.e2e.harness import (
    WAIT,
    FakeAgentRuntime,
    OrgHarness,
    OrgSpec,
    expect_error,
    stop_org,
    turn,
)
from tests.e2e.harness.harness import DEFAULT_TIMEOUT

pytestmark = pytest.mark.v2


def _engine_spec(
    *,
    url: str,
    workspace: Path,
    trace_dir: Path | None = None,
) -> OrgSpec:
    return (
        OrgSpec(name="engine-org")
        .role("pm", reports_to=None)
        .role("dev", reports_to="pm", model="engine-model")
        .with_engine(
            url=url,
            provider="openai",
            workspace=str(workspace),
            trace_dir=str(trace_dir) if trace_dir is not None else None,
        )
    )


def _launch_engine(
    api: Any,
    spec: OrgSpec,
    model: Any,
    tmp_path: Path,
    record_dir: Path,
) -> OrgHarness:
    path = spec.write(tmp_path / "org.yaml")
    return OrgHarness(api.launch(path, model=model, llm=None, record_dir=record_dir))


def _run_once(api: Any, spec: OrgSpec, model: Any, tmp_path: Path, record_dir: Path) -> OrgHarness:
    model.script(
        "pm",
        turn("delegate", to="dev", goal="写一段代码", acceptance="能跑"),
        WAIT,
        turn("deliver", status="success", artifact="root.py"),
    )
    org = _launch_engine(api, spec, model, tmp_path, record_dir)
    task_id = org.submit("交付一个功能", "可以运行", to="pm")
    org.wait_task(task_id, "succeeded", timeout=DEFAULT_TIMEOUT)
    return org


@pytest.mark.feature("F-AGENT-010")
def test_F_AGENT_010_a_engine_backed_role_delivers_engine_result(
    api, model, tmp_path, record_dir, monkeypatch
):
    engine_trace = tmp_path / "engine-trace"
    with FakeAgentRuntime(
        respond=lambda _input: json.dumps(
            {"action": "deliver", "status": "success", "artifact": "engine.py"}
        ),
        trace_dir=engine_trace,
    ) as engine:
        monkeypatch.setenv("AGENT_RUNTIME_TOKEN", engine.token)
        spec = _engine_spec(
            url=engine.url,
            workspace=tmp_path / "engine-workspace",
            trace_dir=engine_trace,
        )
        org = _run_once(api, spec, model, tmp_path, record_dir)
        try:
            root = org.task(org.task("t1")["id"])
            child = org.child(root["id"], "dev")
            assert child is not None
            assert child["result"] == {"artifact": "engine.py"}
            assert any(request["path"] == "/v1/healthz" for request in engine.requests)
            assert any(request["path"].endswith("/turns") for request in engine.requests)
        finally:
            stop_org(org)


@pytest.mark.feature("F-AGENT-010")
def test_F_AGENT_010_b_unreachable_engine_fails_startup(api, model, tmp_path, record_dir, monkeypatch):
    monkeypatch.setenv("AGENT_RUNTIME_TOKEN", "unused")
    spec = _engine_spec(
        url="http://127.0.0.1:1",
        workspace=tmp_path / "engine-workspace",
    )

    error = expect_error(
        lambda: _launch_engine(api, spec, model, tmp_path, record_dir),
        "model_unavailable",
    )
    assert "引擎" in str(error)

    with FakeAgentRuntime() as engine:
        monkeypatch.setenv("AGENT_RUNTIME_TOKEN", "definitely-wrong")
        reachable = _engine_spec(url=engine.url, workspace=tmp_path / "engine-workspace")
        error = expect_error(
            lambda: _launch_engine(api, reachable, model, tmp_path, record_dir),
            "model_unavailable",
        )
        assert "401" in str(error)


@pytest.mark.feature("F-REC-004")
def test_F_REC_004_a_recording_carries_platoon_and_engine_trace(
    api, model, tmp_path, record_dir, monkeypatch
):
    engine_trace = tmp_path / "engine-trace"
    platoon_trace = tmp_path / "platoon-trace"
    api.shutdown_tracing()
    api.configure_tracing(directory=str(platoon_trace), service="platoon-i1-test")
    try:
        with FakeAgentRuntime(
            respond=lambda _input: json.dumps(
                {"action": "deliver", "status": "success", "artifact": "engine.py"}
            ),
            trace_dir=engine_trace,
        ) as engine:
            monkeypatch.setenv("AGENT_RUNTIME_TOKEN", engine.token)
            spec = _engine_spec(
                url=engine.url,
                workspace=tmp_path / "engine-workspace",
                trace_dir=engine_trace,
            )
            org = _run_once(api, spec, model, tmp_path, record_dir)
            try:
                recording_path = org.export_recording(tmp_path / "run.json")
                recording = json.loads(Path(recording_path).read_text(encoding="utf-8"))
            finally:
                stop_org(org)
    finally:
        api.shutdown_tracing()

    trace = recording["trace"]
    assert trace["sources"]["platoon"]["events"] > 0
    assert trace["sources"]["engine"]["events"] > 0
    assert any(event["event"] == "pipeline.stage.start" for event in trace["events"])
    assert any(event["origin"] == "engine" for event in trace["events"])
    engine_calls = [call for call in recording["model_calls"] if call.get("engine")]
    assert engine_calls
    assert engine_calls[0]["engine"]["trace_id"].startswith("trace-")


@pytest.mark.feature("F-REC-004")
def test_F_REC_004_b_recording_exports_empty_trace_index_without_tracing(
    api, model, tmp_path, record_dir, monkeypatch
):
    api.shutdown_tracing()
    with FakeAgentRuntime(
        respond=lambda _input: json.dumps({"action": "deliver", "status": "success", "artifact": "engine.py"})
    ) as engine:
        monkeypatch.setenv("AGENT_RUNTIME_TOKEN", engine.token)
        spec = _engine_spec(url=engine.url, workspace=tmp_path / "engine-workspace")
        org = _run_once(api, spec, model, tmp_path, record_dir)
        try:
            recording_path = org.export_recording(tmp_path / "run.json")
            recording = json.loads(Path(recording_path).read_text(encoding="utf-8"))
        finally:
            stop_org(org)

    trace = recording["trace"]
    assert trace["events"] == []
    assert trace["sources"]["platoon"]["events"] == 0
    assert trace["sources"]["engine"]["events"] == 0


@pytest.mark.feature("F-AGENT-010")
def test_F_AGENT_010_c_runtime_engine_failure_is_scoped_to_task(
    api, model, tmp_path, record_dir, monkeypatch
):
    with FakeAgentRuntime(fail_turns=True) as engine:
        monkeypatch.setenv("AGENT_RUNTIME_TOKEN", engine.token)
        spec = _engine_spec(url=engine.url, workspace=tmp_path / "engine-workspace")
        model.script(
            "pm",
            turn("delegate", to="dev", goal="写一段代码", acceptance="能跑"),
            WAIT,
            turn("deliver", status="success", artifact="root.py"),
            turn("deliver", status="success", artifact="second.py"),
        )
        org = _launch_engine(api, spec, model, tmp_path, record_dir)
        try:
            first = org.submit("交付一个功能", "可以运行", to="pm")
            org.wait_task(first, "succeeded", timeout=DEFAULT_TIMEOUT)
            child = org.child(first, "dev")
            assert child is not None
            assert child["state"] == "failed"
            assert child["failure_reason"] == "model_unavailable"

            second = org.submit("再交付一个功能", "也可以运行", to="pm")
            org.wait_task(second, "succeeded", timeout=DEFAULT_TIMEOUT)
            assert org.task(second)["result"] == {"artifact": "second.py"}
        finally:
            stop_org(org)


@pytest.mark.feature("F-AGENT-010")
def test_F_AGENT_010_d_engine_trace_id_is_recorded_and_optional(
    api, model, tmp_path, record_dir, monkeypatch
):
    api.shutdown_tracing()
    payload = json.dumps({"action": "deliver", "status": "success", "artifact": "engine.py"})
    with FakeAgentRuntime(respond=lambda _input: payload) as engine:
        monkeypatch.setenv("AGENT_RUNTIME_TOKEN", engine.token)
        spec = _engine_spec(url=engine.url, workspace=tmp_path / "engine-workspace")
        org = _run_once(api, spec, model, tmp_path, record_dir)
        try:
            recording = json.loads(
                Path(org.export_recording(tmp_path / "run.json")).read_text(encoding="utf-8")
            )
        finally:
            stop_org(org)
    engine_calls = [call for call in recording["model_calls"] if call.get("engine")]
    assert engine_calls
    assert engine_calls[0]["engine"]["trace_id"].startswith("trace-")

    with FakeAgentRuntime(respond=lambda _input: payload, send_trace_id=False) as engine:
        monkeypatch.setenv("AGENT_RUNTIME_TOKEN", engine.token)
        spec = _engine_spec(url=engine.url, workspace=tmp_path / "engine-workspace")
        org = _run_once(api, spec, model, tmp_path, tmp_path / "second-recordings")
        try:
            assert org.task("t1")["state"] == "succeeded"
            recording = json.loads(
                Path(org.export_recording(tmp_path / "run2.json")).read_text(encoding="utf-8")
            )
        finally:
            stop_org(org)
    engine_calls = [call for call in recording["model_calls"] if call.get("engine")]
    assert engine_calls
    assert engine_calls[0]["engine"].get("trace_id") is None
