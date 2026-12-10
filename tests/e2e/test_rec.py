"""第 8 节 录制与回放（REC）"""

from __future__ import annotations

import pytest

from tests.e2e.harness import WAIT, ScriptedModel, turn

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
