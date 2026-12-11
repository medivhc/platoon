"""第 8 节 录制与回放（REC）"""

from __future__ import annotations

import json

import pytest

from tests.e2e.harness import (
    ERR_INVALID_RECORDING,
    ERR_REPLAY_DIVERGED,
    WAIT,
    ScriptedModel,
    expect_error,
    turn,
)

pytestmark = pytest.mark.mvp

REJECT = turn("reject", reason="缺少错误处理")


def _full_loop(org, model):
    """MVP 闭环：下发 → 委派 → 交付 → 打回 → 重做 → 通过 → 交付给人类。返回所有任务 id。"""
    model.script(
        "pm",
        turn("delegate", to="dev", goal="写代码", acceptance="能跑"),
        WAIT,
        REJECT,
        WAIT,
        turn("accept"),
        turn("deliver", status="success", artifact="release-1"),
    )
    model.script(
        "dev",
        turn("spend", amount=5),
        turn("deliver", status="success", artifact="login.py"),
        turn("deliver", status="success", artifact="login_v2.py"),
    )
    root = org.submit("交付登录功能", "可以登录", to="pm")
    org.wait_task(root, "succeeded")
    return [root, *org.task(root)["children"]]


def _snapshot(org, task_ids):
    keep = ("state", "issuer", "assignee", "result", "failure_reason", "rejections")
    return {tid: {k: org.task(tid)[k] for k in keep} for tid in task_ids}


@pytest.mark.feature("F-REC-001")
def test_F_REC_001_a_a_full_run_is_recorded(api, launch, model, tmp_path):
    org = launch()
    task_ids = _full_loop(org, model)
    path = org.export_recording(tmp_path / "run.rec")
    rec = api.load_recording(path)

    assert rec["messages"], "没有录到 agent 之间的消息"
    recorded_states = {(e["task"], e["state"]) for e in rec["task_events"]}
    for tid in task_ids:
        assert (tid, "succeeded") in recorded_states
    assert len(rec["model_calls"]) == len(model.calls)
    assert all({"role", "observation", "turn"} <= set(c) for c in rec["model_calls"])


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_a_replay_reproduces_the_same_outcome(api, launch, model, tmp_path):
    org = launch()
    task_ids = _full_loop(org, model)
    original = _snapshot(org, task_ids)
    path = org.export_recording(tmp_path / "run.rec")

    replayed = api.replay(path, model=ScriptedModel())
    try:
        assert _snapshot(replayed, task_ids) == original
    finally:
        replayed.stop()


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_b_replay_never_calls_the_model(api, launch, model, tmp_path):
    org = launch()
    _full_loop(org, model)
    path = org.export_recording(tmp_path / "run.rec")

    untouched = ScriptedModel()
    replayed = api.replay(path, model=untouched)
    try:
        assert untouched.calls == []
    finally:
        replayed.stop()


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_c_replay_reproduces_a_cancelled_run(api, launch, model, tmp_path):
    """回放在录制中人类取消的位置注入取消，而不是一开始就取消。"""
    model.script("pm", turn("delegate", to="dev", goal="写代码", acceptance="能跑"), WAIT)
    model.script("dev", WAIT)
    org = launch()
    root = org.submit("取消这个任务", "-", to="pm")
    child = org.wait_child(root, "dev")
    org.wait_task(child["id"], "running")
    org.cancel(root)
    org.wait_task(root, "cancelled")
    original = _snapshot(org, [root, child["id"]])
    path = org.export_recording(tmp_path / "cancel.rec")

    replayed = api.replay(path, model=ScriptedModel())
    try:
        assert _snapshot(replayed, [root, child["id"]]) == original
        assert replayed.task(child["id"])["state"] == "cancelled"
        replayed_rec = replayed.export_recording(tmp_path / "cancel-replayed.rec")
        recorded = api.load_recording(path)
        replayed_actions = api.load_recording(replayed_rec)["human_actions"]
        assert [(a["action"], a["after_seq"]) for a in replayed_actions] == [
            (a["action"], a["after_seq"]) for a in recorded["human_actions"]
        ]
    finally:
        replayed.stop()


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_d_replay_reproduces_a_human_takeover(api, launch, model, tmp_path):
    """人工接管发生在回放中段的正确输入边界，重放后结果与录制一致。"""
    model.script(
        "pm",
        turn("delegate", to="dev", goal="写代码", acceptance="能跑"),
        WAIT,
        turn("reject", reason="第一次打回"),
        WAIT,
        turn("reject", reason="第二次打回"),
        WAIT,
        turn("reject", reason="第三次打回"),
        WAIT,
        turn("accept"),
        turn("deliver", status="success", artifact="release-2"),
    )
    model.script(
        "dev",
        turn("deliver", status="success", artifact="login-v1"),
        turn("deliver", status="success", artifact="login-v2"),
        turn("deliver", status="success", artifact="login-v3"),
        turn("deliver", status="success", artifact="login-v4"),
    )
    org = launch()
    root = org.submit("交付登录功能", "可以登录", to="pm")
    child = org.wait_child(root, "dev")
    org.wait_task(child["id"], "awaiting_human")
    org.takeover(child["id"], "continue", "按打回意见修复")
    org.wait_task(root, "succeeded")
    task_ids = [root, child["id"]]
    original = _snapshot(org, task_ids)
    path = org.export_recording(tmp_path / "takeover.rec")

    replayed = api.replay(path, model=ScriptedModel())
    try:
        assert _snapshot(replayed, task_ids) == original
        assert replayed.task(child["id"])["rejections"] == 3
        replayed_rec = replayed.export_recording(tmp_path / "takeover-replayed.rec")
        recorded = api.load_recording(path)
        replayed_actions = api.load_recording(replayed_rec)["human_actions"]
        assert [(a["action"], a["after_seq"]) for a in replayed_actions] == [
            (a["action"], a["after_seq"]) for a in recorded["human_actions"]
        ]
    finally:
        replayed.stop()


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_g_replay_handles_a_recording_exported_mid_run(api, launch, model, tmp_path):
    """运行中导出的录制也能回放到同一静止点，不要求所有任务都已终态。"""
    model.script("pm", turn("delegate", to="dev", goal="写代码", acceptance="能跑"), WAIT)
    model.script("dev", WAIT)
    org = launch()
    root = org.submit("半途导出", "-", to="pm")
    child = org.wait_child(root, "dev")
    org.wait_task(child["id"], "running")
    original = _snapshot(org, [root, child["id"]])
    path = org.export_recording(tmp_path / "mid-run.rec")

    replayed = api.replay(path, model=ScriptedModel())
    try:
        assert _snapshot(replayed, [root, child["id"]]) == original
    finally:
        replayed.stop()


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_e_replay_rejects_a_recording_without_an_org(api, tmp_path):
    path = tmp_path / "broken.rec"
    path.write_text(
        json.dumps({"version": 1, "messages": [], "task_events": [], "model_calls": []}),
        encoding="utf-8",
    )
    expect_error(lambda: api.replay(path, model=ScriptedModel()), ERR_INVALID_RECORDING)


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_f_replay_reports_the_first_divergence(api, launch, model, tmp_path):
    org = launch()
    _full_loop(org, model)
    path = org.export_recording(tmp_path / "run.rec")

    data = json.loads(path.read_text(encoding="utf-8"))
    data["task_events"].pop()
    tampered = tmp_path / "tampered.rec"
    tampered.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    err = expect_error(lambda: api.replay(tampered, model=ScriptedModel()), ERR_REPLAY_DIVERGED)
    assert "task_events" in str(err.reason)
