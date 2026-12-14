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
    stop_org,
    turn,
)
from tests.support import dump_json, load_json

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
        stop_org(replayed)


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
        stop_org(replayed)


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
        stop_org(replayed)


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
        stop_org(replayed)


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_e_replay_preserves_a_pending_approval(api, launch, model, tmp_path):
    """录制停在待审批时，回放也必须停在同一个审批点，而不是替人做决定。"""
    model.script(
        "pm",
        turn("delegate", to="dev", goal="写代码", acceptance="能跑"),
        WAIT,
        REJECT,
        WAIT,
        REJECT,
        WAIT,
        REJECT,
        WAIT,
    )
    model.script(
        "dev",
        turn("deliver", status="success", artifact="login-v1"),
        turn("deliver", status="success", artifact="login-v2"),
        turn("deliver", status="success", artifact="login-v3"),
    )
    org = launch()
    root = org.submit("交付登录功能", "可以登录", to="pm")
    child = org.wait_child(root, "dev")
    org.wait_task(child["id"], "awaiting_human")
    pending = org.approvals()
    assert [item["id"] for item in pending] == [child["id"]]

    path = org.export_recording(tmp_path / "pending-approval.rec")
    untouched = ScriptedModel()
    replayed = api.replay(path, model=untouched)
    try:
        assert untouched.calls == []
        assert replayed.task(child["id"])["state"] == "awaiting_human"
        replayed_pending = replayed.approvals()
        assert [item["id"] for item in replayed_pending] == [child["id"]]
        assert replayed_pending[0]["reason"] == pending[0]["reason"]
        assert replayed_pending[0]["actions"] == pending[0]["actions"]
    finally:
        stop_org(replayed)


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_f_replay_reproduces_a_cancelled_approval(api, launch, model, tmp_path):
    """人工取消审批中的子任务后，父任务失败与子任务取消都要在回放中复现。"""
    model.script(
        "pm",
        turn("delegate", to="dev", goal="写代码", acceptance="能跑"),
        WAIT,
        REJECT,
        WAIT,
        REJECT,
        WAIT,
        REJECT,
        WAIT,
        turn("accept"),
        turn("deliver", status="failure", reason="子任务被人工取消"),
    )
    model.script(
        "dev",
        turn("deliver", status="success", artifact="login-v1"),
        turn("deliver", status="success", artifact="login-v2"),
        turn("deliver", status="success", artifact="login-v3"),
    )
    org = launch()
    root = org.submit("交付登录功能", "可以登录", to="pm")
    child = org.wait_child(root, "dev")
    org.wait_task(child["id"], "awaiting_human")

    org.takeover(child["id"], "cancel")
    failed = org.wait_task(root, "failed")
    assert failed["failure_reason"] == "子任务被人工取消"
    task_ids = [root, child["id"]]
    original = _snapshot(org, task_ids)
    path = org.export_recording(tmp_path / "cancelled-approval.rec")

    replayed = api.replay(path, model=ScriptedModel())
    try:
        assert _snapshot(replayed, task_ids) == original
        assert replayed.task(child["id"])["state"] == "cancelled"
        assert replayed.task(root)["state"] == "failed"
        assert replayed.task(root)["failure_reason"] == "子任务被人工取消"
    finally:
        stop_org(replayed)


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
        stop_org(replayed)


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

    data = load_json(path)
    data["task_events"].pop()
    tampered = tmp_path / "tampered.rec"
    dump_json(tampered, data)

    err = expect_error(lambda: api.replay(tampered, model=ScriptedModel()), ERR_REPLAY_DIVERGED)
    assert "task_events" in str(err.reason)


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_t_failed_human_actions_are_not_recorded(api, launch, model, tmp_path):
    """被拒绝的人类操作没有生效，不能进入录制；否则回放会重放一个不存在的输入。"""
    model.script("pm", WAIT)
    org = launch()
    root = org.submit("取消这个任务", "-", to="pm")
    org.wait_task(root, "running")

    expect_error(lambda: org.takeover(root, "continue", "还没到审批"), "invalid_state")
    expect_error(lambda: org.takeover("t404", "deliver", {"artifact": "x"}), "unknown_task")
    org.cancel(root)
    expect_error(lambda: org.cancel(root), "task_already_ended")

    path = org.export_recording(tmp_path / "failed-actions.rec")
    actions = api.load_recording(path)["human_actions"]
    assert [action["action"] for action in actions] == ["submit", "cancel"]

    replayed = api.replay(path, model=ScriptedModel())
    try:
        assert replayed.scheduler.panics == []
        assert replayed.task(root)["state"] == "cancelled"
    finally:
        stop_org(replayed)


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_u_replay_rejects_a_recording_that_panics(api, launch, model, tmp_path):
    """回放中调度器捕获到异常时不能报 verified，必须报 replay_diverged。"""
    org = launch()
    _full_loop(org, model)
    path = org.export_recording(tmp_path / "panic.rec")

    data = load_json(path)
    data["human_actions"].append(
        {
            "action": "takeover",
            "payload": {"task": "t404", "decision": "continue", "payload": "无效目标"},
            "after_seq": 0,
        }
    )
    tampered = tmp_path / "panic-tampered.rec"
    dump_json(tampered, data)

    err = expect_error(lambda: api.replay(tampered, model=ScriptedModel()), ERR_REPLAY_DIVERGED)
    assert "调度器" in str(err.reason)


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_m_replay_records_the_same_messages(api, launch, model, tmp_path):
    """回放期间也记录消息，导出的录制与原录制逐条一致，不漏掉消息层证据。"""
    org = launch()
    _full_loop(org, model)
    path = org.export_recording(tmp_path / "run.rec")
    recorded = api.load_recording(path)

    replayed = api.replay(path, model=ScriptedModel())
    try:
        replayed_path = replayed.export_recording(tmp_path / "replayed.rec")
        replayed_rec = api.load_recording(replayed_path)
        assert replayed_rec["messages"] == recorded["messages"]
        assert replayed_rec["messages"], "回放录制里没有消息"
        assert replayed_rec["task_events"] == recorded["task_events"]
    finally:
        stop_org(replayed)


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_n_replay_reports_a_message_divergence(api, launch, model, tmp_path):
    """录制中的消息被篡改时回放报 messages 分叉，不能只看任务终态就判定一致。"""
    org = launch()
    _full_loop(org, model)
    path = org.export_recording(tmp_path / "run.rec")

    data = load_json(path)
    data["messages"][0]["event"] = "tampered_event"
    tampered = tmp_path / "tampered-message.rec"
    dump_json(tampered, data)

    err = expect_error(lambda: api.replay(tampered, model=ScriptedModel()), ERR_REPLAY_DIVERGED)
    assert "messages" in str(err.reason)


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_h_replay_reproduces_a_publish(api, launch, model, tmp_path):
    """人类发布发生在录制的输入边界，回放后消息投递与操作位置一致。"""
    model.script("pm", turn("delegate", to="dev", goal="写代码", acceptance="能跑"), WAIT)
    model.script("dev", WAIT)
    org = launch()
    root = org.submit("验证发布回放", "-", to="pm")
    child = org.wait_child(root, "dev")
    org.wait_task(child["id"], "running")
    org.publish("org/eng/dev/build", {"ok": True})
    original = org.received("dev")
    path = org.export_recording(tmp_path / "publish.rec")
    recorded = api.load_recording(path)

    replayed = api.replay(path, model=ScriptedModel())
    try:
        assert replayed.received("dev") == original
        replayed_rec = replayed.export_recording(tmp_path / "publish-replayed.rec")
        replayed_actions = api.load_recording(replayed_rec)["human_actions"]
        assert [(a["action"], a["after_seq"]) for a in replayed_actions] == [
            (a["action"], a["after_seq"]) for a in recorded["human_actions"]
        ]
    finally:
        stop_org(replayed)


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_i_replay_reproduces_a_human_stop(api, launch, model, tmp_path):
    """人类停止发生在录制的输入边界，回放后任务取消与 agent 退出状态一致。"""
    model.script("pm", turn("delegate", to="dev", goal="写代码", acceptance="能跑"), WAIT)
    model.script("dev", WAIT)
    org = launch()
    root = org.submit("验证停止回放", "-", to="pm")
    child = org.wait_child(root, "dev")
    org.wait_task(child["id"], "running")
    org.stop()
    task_ids = [root, child["id"]]
    original = _snapshot(org, task_ids)
    original_agents = {name: agent["state"] for name, agent in org.agents().items()}
    path = org.export_recording(tmp_path / "stop.rec")
    recorded = api.load_recording(path)

    replayed = api.replay(path, model=ScriptedModel())
    try:
        assert _snapshot(replayed, task_ids) == original
        assert {name: agent["state"] for name, agent in replayed.agents().items()} == original_agents
        replayed_rec = replayed.export_recording(tmp_path / "stop-replayed.rec")
        replayed_actions = api.load_recording(replayed_rec)["human_actions"]
        assert [(a["action"], a["after_seq"]) for a in replayed_actions] == [
            (a["action"], a["after_seq"]) for a in recorded["human_actions"]
        ]
    finally:
        stop_org(replayed)


@pytest.mark.feature("F-REC-002")
@pytest.mark.parametrize(
    ("bad_action", "fragment"),
    [
        ({"action": "explode", "payload": {}, "after_seq": 0}, "explode"),
        ({"action": "submit", "payload": {"acceptance": "", "to": "pm"}, "after_seq": 0}, "goal"),
        ({"action": "publish", "payload": {}, "after_seq": 0}, "channel"),
        ({"action": "publish", "payload": ["x"], "after_seq": 0}, "payload"),
        (
            {"action": "takeover", "payload": {"task": "t1", "decision": "explode"}, "after_seq": 0},
            "decision",
        ),
    ],
    ids=["unknown-action", "missing-goal", "missing-channel", "non-object-payload", "bad-decision"],
)
def test_F_REC_002_j_replay_rejects_a_malformed_human_action(
    api, launch, model, tmp_path, bad_action, fragment
):
    """人类操作字段缺失、类型错误或动作未知时，在开始回放前以 invalid_recording 拒绝。"""
    model.script("pm", turn("delegate", to="dev", goal="写代码", acceptance="能跑"), WAIT)
    model.script("dev", WAIT)
    org = launch()
    root = org.submit("校验损坏的人类操作", "-", to="pm")
    org.wait_child(root, "dev")
    path = org.export_recording(tmp_path / "base.rec")

    data = load_json(path)
    data["human_actions"].append(bad_action)
    tampered = tmp_path / "tampered.rec"
    dump_json(tampered, data)

    err = expect_error(lambda: api.replay(tampered, model=ScriptedModel()), ERR_INVALID_RECORDING)
    assert fragment in str(err.reason)


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_k_replay_rejects_an_unknown_task_state(api, launch, model, tmp_path):
    """任务状态事件出现录制格式不认识的状态时，以 invalid_recording 拒绝。"""
    model.script("pm", turn("delegate", to="dev", goal="写代码", acceptance="能跑"), WAIT)
    model.script("dev", WAIT)
    org = launch()
    root = org.submit("校验损坏的任务事件", "-", to="pm")
    org.wait_child(root, "dev")
    path = org.export_recording(tmp_path / "base.rec")

    data = load_json(path)
    data["task_events"][0]["state"] = "teleported"
    tampered = tmp_path / "tampered.rec"
    dump_json(tampered, data)

    err = expect_error(lambda: api.replay(tampered, model=ScriptedModel()), ERR_INVALID_RECORDING)
    assert "teleported" in str(err.reason)


@pytest.mark.feature("F-REC-002")
@pytest.mark.parametrize(
    ("field", "value", "fragment"),
    [
        ("state", "teleported", "state"),
        ("state", 1, "state"),
        ("rejections", "1", "rejections"),
        ("rejections", True, "rejections"),
        ("rejections", -1, "rejections"),
        ("failure_reason", 1, "failure_reason"),
    ],
    ids=[
        "unknown-state",
        "state-not-string",
        "rejections-not-int",
        "rejections-bool",
        "rejections-negative",
        "failure-reason-not-string",
    ],
)
def test_F_REC_002_s_replay_rejects_a_malformed_task_snapshot(
    api, launch, model, tmp_path, field, value, fragment
):
    """任务快照的状态、打回次数或失败原因损坏时，在回放前以 invalid_recording 拒绝。"""
    model.script("pm", turn("delegate", to="dev", goal="写代码", acceptance="能跑"), WAIT)
    model.script("dev", WAIT)
    org = launch()
    root = org.submit("校验损坏的任务快照", "-", to="pm")
    org.wait_child(root, "dev")
    path = org.export_recording(tmp_path / "base.rec")

    data = load_json(path)
    data["tasks"][root][field] = value
    tampered = tmp_path / "tampered.rec"
    dump_json(tampered, data)

    err = expect_error(lambda: api.replay(tampered, model=ScriptedModel()), ERR_INVALID_RECORDING)
    assert root in str(err.reason)
    assert fragment in str(err.reason)


def _set_dotted(data, path, value):
    parts = path.split(".")
    target = data
    for part in parts[:-1]:
        target = target[part]
    target[parts[-1]] = value


@pytest.mark.feature("F-REC-002")
@pytest.mark.parametrize(
    ("path", "value", "fragment"),
    [
        ("agents", [], "budget.agents"),
        ("total", [], "budget.total"),
        ("agents.pm", "not-an-object", "budget.agents.pm"),
        ("agents.pm.used", "5", "used"),
        ("agents.pm.limit", -1, "limit"),
        ("total.used", "5", "total.used"),
        ("total.limit", True, "total.limit"),
    ],
    ids=[
        "agents-not-object",
        "total-not-object",
        "ledger-not-object",
        "used-not-int",
        "limit-negative",
        "total-used-not-int",
        "total-limit-bool",
    ],
)
def test_F_REC_002_t_replay_rejects_malformed_budget_metadata(
    api, launch, model, tmp_path, path, value, fragment
):
    """预算元数据的形状或数值损坏时，在回放/对比前以 invalid_recording 拒绝。"""
    model.script("pm", turn("delegate", to="dev", goal="写代码", acceptance="能跑"), WAIT)
    model.script("dev", WAIT)
    org = launch()
    root = org.submit("校验损坏的预算元数据", "-", to="pm")
    org.wait_child(root, "dev")
    exported = org.export_recording(tmp_path / "base.rec")

    data = load_json(exported)
    _set_dotted(data["budget"], path, value)
    tampered = tmp_path / "tampered.rec"
    dump_json(tampered, data)

    err = expect_error(lambda: api.replay(tampered, model=ScriptedModel()), ERR_INVALID_RECORDING)
    assert fragment in str(err.reason)


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_l_replay_reports_a_human_action_beyond_the_recording(api, launch, model, tmp_path):
    """after_seq 超出录制终点时立即报分叉，而不是等到回放超时。"""
    model.script("pm", turn("delegate", to="dev", goal="写代码", acceptance="能跑"), WAIT)
    model.script("dev", WAIT)
    org = launch()
    root = org.submit("校验越界的人类操作", "-", to="pm")
    org.wait_child(root, "dev")
    path = org.export_recording(tmp_path / "base.rec")

    data = load_json(path)
    data["human_actions"].append({"action": "stop", "payload": {}, "after_seq": 999})
    tampered = tmp_path / "tampered.rec"
    dump_json(tampered, data)

    err = expect_error(lambda: api.replay(tampered, model=ScriptedModel()), ERR_REPLAY_DIVERGED)
    assert "after_seq=999" in str(err.reason)


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_m_replay_rejects_a_corrupt_json_file(api, tmp_path):
    """损坏的 JSON 文件以 invalid_recording 拒绝，不泄漏 JSON 解析器异常。"""
    path = tmp_path / "corrupt.rec"
    path.write_text("{not json", encoding="utf-8")

    err = expect_error(lambda: api.replay(path, model=ScriptedModel()), ERR_INVALID_RECORDING)
    assert "JSON" in str(err.reason)


@pytest.mark.feature("F-REC-002")
@pytest.mark.parametrize(
    ("version", "fragment"),
    [
        (None, "version"),
        (0, "版本"),
        (2, "版本"),
        ("1", "版本"),
        (True, "版本"),
    ],
    ids=["missing", "zero", "future", "string", "bool"],
)
def test_F_REC_002_n_replay_rejects_an_unsupported_recording_version(
    api, launch, model, tmp_path, version, fragment
):
    """版本字段缺失、类型错误或不是当前版本时，在回放前明确拒绝。"""
    model.script("pm", turn("delegate", to="dev", goal="写代码", acceptance="能跑"), WAIT)
    model.script("dev", WAIT)
    org = launch()
    root = org.submit("校验录制版本", "-", to="pm")
    org.wait_child(root, "dev")
    path = org.export_recording(tmp_path / "base.rec")

    data = load_json(path)
    if version is None:
        data.pop("version")
    else:
        data["version"] = version
    tampered = tmp_path / "tampered.rec"
    dump_json(tampered, data)

    err = expect_error(lambda: api.replay(tampered, model=ScriptedModel()), ERR_INVALID_RECORDING)
    assert fragment in str(err.reason)


@pytest.mark.feature("F-REC-002")
@pytest.mark.parametrize("key", ["messages", "task_events", "model_calls"])
def test_F_REC_002_o_replay_rejects_a_recording_without_required_lists(api, launch, model, tmp_path, key):
    """契约要求的三个列表缺失时，在回放前指出缺少的键。"""
    model.script("pm", turn("delegate", to="dev", goal="写代码", acceptance="能跑"), WAIT)
    model.script("dev", WAIT)
    org = launch()
    root = org.submit("校验必需列表", "-", to="pm")
    org.wait_child(root, "dev")
    path = org.export_recording(tmp_path / "base.rec")

    data = load_json(path)
    data.pop(key)
    tampered = tmp_path / "tampered.rec"
    dump_json(tampered, data)

    err = expect_error(lambda: api.replay(tampered, model=ScriptedModel()), ERR_INVALID_RECORDING)
    assert key in str(err.reason)


@pytest.mark.feature("F-REC-002")
@pytest.mark.parametrize(
    ("target", "mutation", "fragment"),
    [
        ("messages", [{"source": "pm"}], "messages"),
        ("messages", ["not-an-object"], "messages"),
        ("model_calls", {"turn": "deliver"}, "model_calls"),
        ("model_calls", {"turn": {"action": "explode"}}, "model_calls"),
        ("model_calls", {"turn": {}}, "model_calls"),
        ("model_calls", {"observation": "not-an-object"}, "model_calls"),
        ("model_calls", {"cost": "free"}, "model_calls"),
    ],
    ids=[
        "message-missing-fields",
        "message-not-object",
        "model-turn-type",
        "model-turn-unknown-action",
        "model-turn-missing-action",
        "model-observation-type",
        "model-cost-type",
    ],
)
def test_F_REC_002_p_replay_rejects_malformed_recording_elements(
    api, launch, model, tmp_path, target, mutation, fragment
):
    """messages / model_calls 的元素字段损坏时，在回放前拒绝而不是静默降级。"""
    model.script("pm", turn("delegate", to="dev", goal="写代码", acceptance="能跑"), WAIT)
    model.script("dev", WAIT)
    org = launch()
    root = org.submit("校验元素字段", "-", to="pm")
    org.wait_child(root, "dev")
    path = org.export_recording(tmp_path / "base.rec")

    data = load_json(path)
    if isinstance(mutation, list):
        data[target] = mutation
    else:
        data[target][0].update(mutation)
    tampered = tmp_path / "tampered.rec"
    dump_json(tampered, data)

    err = expect_error(lambda: api.replay(tampered, model=ScriptedModel()), ERR_INVALID_RECORDING)
    assert fragment in str(err.reason)


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_q_replay_recovers_after_a_corrupt_recording_is_repaired(api, launch, model, tmp_path):
    """错误注入后可恢复：修好同一份录制，回放仍得到原始结果。"""
    org = launch()
    task_ids = _full_loop(org, model)
    original = _snapshot(org, task_ids)
    path = org.export_recording(tmp_path / "run.rec")
    valid = path.read_text(encoding="utf-8")

    path.write_text("{broken", encoding="utf-8")
    expect_error(lambda: api.replay(path, model=ScriptedModel()), ERR_INVALID_RECORDING)

    path.write_text(valid, encoding="utf-8")
    replayed = api.replay(path, model=ScriptedModel())
    try:
        assert _snapshot(replayed, task_ids) == original
    finally:
        replayed.stop()


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_r_replay_allows_a_recording_without_human_actions(api, launch, tmp_path):
    """human_actions 是可选的：缺失时视为没有人类操作，而不是损坏录制。"""
    org = launch()
    path = org.export_recording(tmp_path / "empty.rec")
    data = load_json(path)
    data.pop("human_actions")
    without_actions = tmp_path / "without-actions.rec"
    dump_json(without_actions, data)

    replayed = api.replay(without_actions, model=ScriptedModel())
    try:
        assert replayed.tasks_snapshot() == {}
    finally:
        replayed.stop()


@pytest.mark.feature("F-REC-002")
def test_F_REC_002_s_replay_preserves_the_submitting_member(api, launch, model, spec, tmp_path):
    """成员下发任务后回放必须仍以该成员身份注入，不能退化成默认 owner。"""
    spec.member("alice", role="owner", display_name="Alice")
    spec.member("carol", role="member")
    model.script("pm", turn("deliver", status="success", artifact="member-1"))
    org = launch(spec)

    root = org.submit("整理权限矩阵", "归属保留", to="pm", actor="carol")
    org.wait_task(root, "succeeded")
    path = org.export_recording(tmp_path / "member.rec")
    recorded = api.load_recording(path)
    submit_action = next(a for a in recorded["human_actions"] if a["action"] == "submit")
    assert submit_action["actor"] == "carol"

    replayed = api.replay(path, model=ScriptedModel())
    try:
        assert replayed.task(root)["issuer"] == "carol"
        assert replayed.task(root)["state"] == "succeeded"
    finally:
        stop_org(replayed)
