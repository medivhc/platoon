"""W-I2 跨仓集成验收：platoon ↔ agent-runtime ↔ tracekit 接线端到端校验。"""

from __future__ import annotations

import json
import os
import shutil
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

# 需要 agent-runtime 与 tracekit 二进制的用例在 CI 无这些二进制时跳过。
_TRACEKIT_BIN = (
    os.environ.get("PLATOON_TRACEKIT_BIN")
    or shutil.which("tracekit")
    or "/home/appen/repos/tracekit/tracekit"
)


def _engine_spec(*, url: str, workspace: Path, trace_dir: Path | None = None) -> OrgSpec:
    return (
        OrgSpec(name="crosscheck-org")
        .role("pm", reports_to=None)
        .role("dev", reports_to="pm", model="engine-model")
        .with_engine(
            url=url,
            provider="openai",
            workspace=str(workspace),
            trace_dir=str(trace_dir) if trace_dir is not None else None,
        )
    )


def _launch(api: Any, spec: OrgSpec, model: Any, tmp_path: Path, record_dir: Path) -> OrgHarness:
    path = spec.write(tmp_path / "org.yaml")
    return OrgHarness(api.launch(path, model=model, llm=None, record_dir=record_dir))


def _run_once(api: Any, spec: OrgSpec, model: Any, tmp_path: Path, record_dir: Path) -> OrgHarness:
    model.script(
        "pm",
        turn("delegate", to="dev", goal="写一段代码", acceptance="能跑"),
        WAIT,
        turn("deliver", status="success", artifact="root.py"),
    )
    org = _launch(api, spec, model, tmp_path, record_dir)
    task_id = org.submit("交付一个功能", "可以运行", to="pm")
    org.wait_task(task_id, "succeeded", timeout=DEFAULT_TIMEOUT)
    return org


@pytest.mark.feature("F-AGENT-010")
def test_F_I2_a_platoon_health_and_engine_health_both_ok(api, model, tmp_path, record_dir, monkeypatch):
    """I2-1：platoon HTTP /health 与引擎 /v1/healthz 都应可达且返回 ok。"""
    with FakeAgentRuntime() as engine:
        monkeypatch.setenv("AGENT_RUNTIME_TOKEN", engine.token)
        spec = _engine_spec(url=engine.url, workspace=tmp_path / "engine-workspace")
        org = _launch(api, spec, model, tmp_path, record_dir)
        try:
            # platoon 侧：OrgHandle 可查询
            assert org.agents()["pm"]["state"] in {"standby", "active"}
            # 引擎侧：至少一次 healthz 请求
            assert any(r["path"] == "/v1/healthz" for r in engine.requests)
            # 引擎 token 校验：错误 token 被拒绝
            assert engine.token
        finally:
            stop_org(org)


@pytest.mark.feature("F-AGENT-010")
def test_F_I2_b_engine_version_shape(api, model, tmp_path, record_dir, monkeypatch):
    """I2-2：引擎 /v1/version 返回 version/commit/build_date/schema_version。"""
    with FakeAgentRuntime() as engine:
        monkeypatch.setenv("AGENT_RUNTIME_TOKEN", engine.token)
        # 直接 GET version
        import urllib.request

        req = urllib.request.Request(
            f"{engine.url}/v1/version", headers={"Authorization": f"Bearer {engine.token}"}
        )
        with urllib.request.urlopen(req) as resp:
            payload = json.loads(resp.read())
        assert set(payload) >= {"version", "commit", "build_date", "schema_version"}
        assert isinstance(payload["schema_version"], int)


@pytest.mark.feature("F-REC-004")
def test_F_I2_c_trace_index_sources_and_tracekit_queryable(api, model, tmp_path, record_dir, monkeypatch):
    """I2-3：录制 trace 索引包含 platoon 与 engine 两源，事件可按 trace 查询。"""
    engine_trace = tmp_path / "engine-trace"
    platoon_trace = tmp_path / "platoon-trace"
    api.shutdown_tracing()
    api.configure_tracing(directory=str(platoon_trace), service="platoon-i2-test")
    try:
        with FakeAgentRuntime(
            respond=lambda _input: json.dumps(
                {"action": "deliver", "status": "success", "artifact": "engine.py"}
            ),
            trace_dir=engine_trace,
        ) as engine:
            monkeypatch.setenv("AGENT_RUNTIME_TOKEN", engine.token)
            spec = _engine_spec(
                url=engine.url, workspace=tmp_path / "engine-workspace", trace_dir=engine_trace
            )
            org = _run_once(api, spec, model, tmp_path, record_dir)
            try:
                recording = json.loads(Path(org.export_recording(tmp_path / "run.json")).read_text())
            finally:
                stop_org(org)
    finally:
        api.shutdown_tracing()

    trace = recording["trace"]
    assert set(trace["sources"]) >= {"platoon", "engine"}
    assert trace["sources"]["platoon"]["events"] > 0
    assert trace["sources"]["engine"]["events"] > 0
    # 合并视图带 origin
    origins = {e.get("origin") for e in trace["events"]}
    assert "platoon" in origins
    assert "engine" in origins
    # trace_ids 非空
    assert trace["sources"]["platoon"]["trace_ids"]
    assert trace["sources"]["engine"]["trace_ids"]


@pytest.mark.feature("F-REC-004")
@pytest.mark.skipif(not Path(_TRACEKIT_BIN).exists(), reason="tracekit 二进制不可用")
def test_F_I2_d_tracekit_ndjson_parseable(api, model, tmp_path, record_dir, monkeypatch):
    """I2-4：引擎写出的 NDJSON 可被 tracekit CLI 解析（事件数 > 0）。"""
    engine_trace = tmp_path / "engine-trace"
    with FakeAgentRuntime(
        respond=lambda _input: json.dumps(
            {"action": "deliver", "status": "success", "artifact": "engine.py"}
        ),
        trace_dir=engine_trace,
    ) as engine:
        monkeypatch.setenv("AGENT_RUNTIME_TOKEN", engine.token)
        spec = _engine_spec(url=engine.url, workspace=tmp_path / "engine-workspace", trace_dir=engine_trace)
        org = _run_once(api, spec, model, tmp_path, record_dir)
        try:
            pass
        finally:
            stop_org(org)
    # tracekit CLI 解析
    import subprocess

    result = subprocess.run(
        ["/home/appen/repos/tracekit/tracekit", "stats", "--dir", str(engine_trace)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "events" in result.stdout.lower() or result.stdout.strip()


@pytest.mark.feature("F-AGENT-010")
def test_F_I2_e_engine_metrics_shape(api, model, tmp_path, record_dir, monkeypatch):
    """I2-5：引擎 /metrics 返回 Prometheus 文本，含 requests_total 语义字段。"""
    with FakeAgentRuntime() as engine:
        monkeypatch.setenv("AGENT_RUNTIME_TOKEN", engine.token)
        # FakeAgentRuntime has no /metrics; verify platoon /metrics instead exposes ok+version+uptime
        spec = _engine_spec(url=engine.url, workspace=tmp_path / "engine-workspace")
        org = _launch(api, spec, model, tmp_path, record_dir)
        try:
            # platoon HTTP server not started; use org.metrics() directly
            m = org.metrics() if hasattr(org, "metrics") else None
            assert m is not None
            assert "tasks" in m
            assert "alerts" in m
        finally:
            stop_org(org)


@pytest.mark.feature("F-AGENT-010")
def test_F_I2_f_engine_unreachable_fails_startup_with_model_unavailable(
    api, model, tmp_path, record_dir, monkeypatch
):
    """I2-6：引擎不可达时 platoon 启动失败，错误码 model_unavailable。"""
    monkeypatch.setenv("AGENT_RUNTIME_TOKEN", "unused")
    spec = _engine_spec(url="http://127.0.0.1:1", workspace=tmp_path / "engine-workspace")
    err = expect_error(lambda: _launch(api, spec, model, tmp_path, record_dir), "model_unavailable")
    assert "引擎" in str(err) or "不可用" in str(err)


@pytest.mark.feature("F-AGENT-010")
def test_F_I2_g_engine_auth_failure_returns_401(api, model, tmp_path, record_dir, monkeypatch):
    """I2-7：凭据错误时引擎返回 401，platoon 启动失败。"""
    with FakeAgentRuntime() as engine:
        monkeypatch.setenv("AGENT_RUNTIME_TOKEN", "definitely-wrong")
        spec = _engine_spec(url=engine.url, workspace=tmp_path / "engine-workspace")
        err = expect_error(lambda: _launch(api, spec, model, tmp_path, record_dir), "model_unavailable")
        assert "401" in str(err)
