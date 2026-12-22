"""第 9 节 柔性协作（COLLAB）：F-COLLAB-001 平级协作请求。

agent 可向组织内任一其他 agent 发起不转移责任的协作请求；对方可以接受或拒绝，
超时未答复视为拒绝；请求与最新结果记录在发起任务的 `collaborations` 追溯列表里。
"""

from __future__ import annotations

import pytest

from tests.e2e.harness import (
    ERR_INVALID_ORG_SPEC,
    ERR_INVALID_RECORDING,
    ERR_INVALID_REQUEST,
    ERR_INVALID_STATE,
    ERR_UNKNOWN_AGENT,
    WAIT,
    ScriptedModel,
    expect_error,
    stop_org,
    turn,
    wait_until,
)
from tests.e2e.harness.timing import scaled
from tests.support import dump_json, load_json

pytestmark = pytest.mark.v2


@pytest.mark.feature("F-COLLAB-001")
def test_F_COLLAB_001_a_peer_accepts_and_result_appears_in_task_trace(launch, model):
    model.script(
        "pm",
        turn("collab_request", to="dev", ask="请评审登录接口设计"),
        WAIT,
        turn("deliver", status="success", artifact="login.py"),
    )
    model.script("dev", turn("collab_respond", decision="accept", response="评审通过"), WAIT)
    org = launch()
    root = org.submit("交付登录功能", "可以登录", to="pm")

    task = org.wait_task(root, "succeeded")
    assert task["assignee"] == "pm"
    assert task["children"] == []
    assert task["collaborations"] == [
        {
            "id": "c1",
            "task": root,
            "from": "pm",
            "to": "dev",
            "ask": "请评审登录接口设计",
            "status": "accepted",
            "response": "评审通过",
            "reason": None,
            "timeout_s": 30.0,
        }
    ]

    [requested] = model.observations("dev", "collab_requested")
    assert requested["task"]["id"] == root
    assert requested["request"]["id"] == "c1"
    assert requested["request"]["status"] == "pending"

    [answered] = model.observations("pm", "collab_answered")
    assert answered["task"]["id"] == root
    assert answered["request"]["status"] == "accepted"
    assert answered["request"]["response"] == "评审通过"
    assert answered["request"]["reason"] is None
    assert answered["task"]["collaborations"][-1]["status"] == "accepted"

    [request_result] = model.action_results("pm", "collab_request")
    assert request_result["ok"] is True
    assert request_result["result"]["request"]["status"] == "pending"
    [respond_result] = model.action_results("dev", "collab_respond")
    assert respond_result["ok"] is True
    assert respond_result["result"]["request"]["status"] == "accepted"


@pytest.mark.feature("F-COLLAB-001")
def test_F_COLLAB_001_b_peer_rejection_is_recorded_and_initiator_keeps_responsibility(launch, model):
    model.script(
        "pm",
        turn("collab_request", to="dev", ask="请评审登录接口设计"),
        WAIT,
        turn("deliver", status="success", artifact="login.py"),
    )
    model.script("dev", turn("collab_respond", decision="reject", response="本周排满了"), WAIT)
    org = launch()
    root = org.submit("交付登录功能", "可以登录", to="pm")

    task = org.wait_task(root, "succeeded")
    assert task["assignee"] == "pm"
    assert len(task["collaborations"]) == 1
    collab = task["collaborations"][0]
    assert collab["status"] == "rejected"
    assert collab["reason"] == "declined"
    assert collab["response"] == "本周排满了"

    [answered] = model.observations("pm", "collab_answered")
    assert answered["request"]["status"] == "rejected"
    assert answered["request"]["reason"] == "declined"


@pytest.mark.feature("F-COLLAB-001")
def test_F_COLLAB_001_c_unanswered_request_times_out_as_rejected(launch, model, spec):
    model.script(
        "pm",
        turn("collab_request", to="dev", ask="请评审登录接口设计"),
        WAIT,
        turn("deliver", status="success", artifact="login.py"),
    )
    org = launch(spec.with_supervision(collab_timeout_s=scaled(0.15)))
    root = org.submit("交付登录功能", "可以登录", to="pm")

    task = org.wait_task(root, "succeeded", timeout=5.0)
    assert task["assignee"] == "pm"
    assert len(task["collaborations"]) == 1
    collab = task["collaborations"][0]
    assert collab["status"] == "rejected"
    assert collab["reason"] == "timeout"
    assert collab["response"] is None
    assert collab["timeout_s"] == scaled(0.15)

    wait_until(
        lambda: model.observations("pm", "collab_answered"),
        lambda obs: len(obs) == 1 and obs[0]["request"]["reason"] == "timeout",
        what="pm 收到超时拒绝的协作答复",
    )
    [requested] = model.observations("dev", "collab_requested")
    assert requested["request"]["id"] == "c1"


@pytest.mark.feature("F-COLLAB-001")
def test_F_COLLAB_001_d_requests_can_target_any_other_agent(launch, model):
    model.script(
        "dev",
        turn("collab_request", to="qa", ask="帮我看一下测试覆盖"),
        WAIT,
        turn("deliver", status="success", artifact="dev.py"),
    )
    model.script("qa", turn("collab_respond", decision="accept"), WAIT)
    org = launch()
    root = org.submit("实现功能", "可用", to="dev")

    task = org.wait_task(root, "succeeded")
    assert task["collaborations"][0]["from"] == "dev"
    assert task["collaborations"][0]["to"] == "qa"
    assert task["collaborations"][0]["status"] == "accepted"
    assert task["collaborations"][0]["response"] is None
    assert task["children"] == []


@pytest.mark.feature("F-COLLAB-001")
def test_F_COLLAB_001_e_collab_does_not_touch_responders_own_task(launch, model):
    model.script(
        "pm",
        turn("delegate", to="dev", goal="写代码", acceptance="能跑"),
        turn("collab_request", to="dev", ask="顺便评审方案"),
        WAIT,
        turn("deliver", status="success", artifact="root.txt"),
    )
    model.script(
        "dev",
        WAIT,
        turn("collab_respond", decision="accept", response="可以"),
        WAIT,
    )
    org = launch()
    root = org.submit("交付登录功能", "可以登录", to="pm")
    child = org.wait_child(root, "dev", "running")

    root_task = org.wait_task(root, "succeeded")
    assert root_task["collaborations"][0]["status"] == "accepted"
    dev_task = org.task(child["id"])
    assert dev_task["state"] == "running"
    assert dev_task["assignee"] == "dev"
    assert dev_task["children"] == []
    assert dev_task["collaborations"] == []


@pytest.mark.feature("F-COLLAB-001")
def test_F_COLLAB_001_f_invalid_request_params_are_rejected_without_side_effects(launch, model):
    model.script(
        "pm",
        turn("collab_request", to="pm", ask="问自己"),
        turn("collab_request", to="ghost", ask="问未知角色"),
        turn("collab_request", to="dev", ask="   "),
        turn("collab_request", to="dev", ask=123),
        turn("collab_request", to="dev", ask="请评审"),
        turn("collab_respond", decision="accept"),
        turn("deliver", status="success", artifact="login.py"),
    )
    org = launch()
    root = org.submit("交付登录功能", "可以登录", to="pm")

    task = org.wait_task(root, "succeeded")
    results = wait_until(
        lambda: model.action_results("pm", "collab_request"),
        lambda items: len(items) == 5,
        what="pm 收到 5 次协作请求的动作结果",
    )
    assert [(item["ok"], item["error"]) for item in results] == [
        (False, ERR_INVALID_REQUEST),
        (False, ERR_UNKNOWN_AGENT),
        (False, ERR_INVALID_REQUEST),
        (False, ERR_INVALID_REQUEST),
        (True, None),
    ]
    [respond] = model.action_results("pm", "collab_respond")
    assert respond["ok"] is False
    assert respond["error"] == ERR_INVALID_STATE

    assert len(task["collaborations"]) == 1
    assert task["collaborations"][0]["id"] == "c1"
    assert task["collaborations"][0]["status"] == "pending"
    wait_until(
        lambda: model.observations("dev", "collab_requested"),
        lambda obs: len(obs) == 1,
        what="dev 收到唯一一条合法协作请求",
    )


@pytest.mark.feature("F-COLLAB-001")
def test_F_COLLAB_001_g_invalid_or_duplicate_response_keeps_request_pending(launch, model):
    model.script(
        "pm",
        turn("collab_request", to="dev", ask="请评审"),
        WAIT,
        turn("deliver", status="success", artifact="login.py"),
    )
    model.script(
        "dev",
        turn("collab_respond", decision="maybe"),
        turn("collab_respond", decision="accept", response=123),
        turn("collab_respond", decision="accept", response="通过"),
        turn("collab_respond", decision="reject", response="反悔"),
        WAIT,
    )
    org = launch()
    root = org.submit("交付登录功能", "可以登录", to="pm")
    task = org.wait_task(root, "succeeded")

    results = wait_until(
        lambda: model.action_results("dev", "collab_respond"),
        lambda items: len(items) == 4,
        what="dev 收到 4 次协作答复的动作结果",
    )
    assert [(item["ok"], item["error"]) for item in results] == [
        (False, ERR_INVALID_REQUEST),
        (False, ERR_INVALID_REQUEST),
        (True, None),
        (False, ERR_INVALID_STATE),
    ]
    assert task["collaborations"][0]["status"] == "accepted"
    assert task["collaborations"][0]["response"] == "通过"


def _run_replay_scenario(org, model):
    """接受、拒绝与超时各发生一次，返回根任务 ID。"""
    model.script(
        "pm",
        turn("collab_request", to="dev", ask="评审方案"),
        WAIT,
        turn("collab_request", to="qa", ask="补测试"),
        WAIT,
        turn("collab_request", to="qa", ask="再确认一次"),
        WAIT,
        turn("deliver", status="success", artifact="login.py"),
    )
    model.script("dev", turn("collab_respond", decision="accept", response="通过"), WAIT)
    model.script("qa", turn("collab_respond", decision="reject", response="没空"), WAIT)
    root = org.submit("交付登录功能", "可以登录", to="pm")
    org.wait_task(root, "succeeded", timeout=5.0)
    return root


@pytest.mark.feature("F-COLLAB-001")
def test_F_COLLAB_001_h_recording_replays_collaboration_and_timeout(api, launch, model, spec, tmp_path):
    org = launch(spec.with_supervision(collab_timeout_s=scaled(0.2)))
    root = _run_replay_scenario(org, model)
    path = org.export_recording(tmp_path / "collab.rec")

    recorded = load_json(path)
    events = [message["event"] for message in recorded["messages"]]
    assert events.count("collab_requested") == 3
    assert events.count("collab_answered") == 3
    recorded_task = recorded["tasks"][root]
    assert [item["status"] for item in recorded_task["collaborations"]] == [
        "accepted",
        "rejected",
        "rejected",
    ]
    assert [item["reason"] for item in recorded_task["collaborations"]] == [None, "declined", "timeout"]

    replayed = api.replay(path, model=ScriptedModel())
    try:
        task = replayed.task(root)
        assert task["state"] == "succeeded"
        assert task["collaborations"] == recorded_task["collaborations"]
    finally:
        stop_org(replayed)

    result = api.compare(path)
    assert result["changed"] is False


@pytest.mark.feature("F-COLLAB-001")
def test_F_COLLAB_001_i_old_recording_without_collaborations_still_replays(api, launch, model, tmp_path):
    model.script("pm", WAIT)
    org = launch()
    root = org.submit("旧任务", "旧验收", to="pm")
    org.wait_task(root, "running")
    path = org.export_recording(tmp_path / "old.rec")

    def strip(value):
        if isinstance(value, dict):
            return {key: strip(item) for key, item in value.items() if key != "collaborations"}
        if isinstance(value, list):
            return [strip(item) for item in value]
        return value

    old_path = tmp_path / "old-stripped.rec"
    dump_json(old_path, strip(load_json(path)))
    recorded = api.load_recording(old_path)
    assert "collaborations" not in recorded["tasks"][root]

    replayed = api.replay(old_path, model=ScriptedModel())
    try:
        assert replayed.task(root)["collaborations"] == []
    finally:
        stop_org(replayed)

    result = api.compare(old_path)
    assert result["changed"] is False


@pytest.mark.feature("F-COLLAB-001")
def test_F_COLLAB_001_j_malformed_collaborations_in_recording_are_rejected(api, launch, model, tmp_path):
    model.script("pm", WAIT)
    org = launch()
    root = org.submit("待校验任务", "验收", to="pm")
    org.wait_task(root, "running")
    base = org.export_recording(tmp_path / "base.rec")

    cases = []
    data = load_json(base)
    data["tasks"][root]["collaborations"] = "bad"
    cases.append(("bad-collaborations-type", data))

    data = load_json(base)
    data["tasks"][root]["collaborations"] = [{"id": "c1", "status": "unknown"}]
    cases.append(("bad-collaboration-item", data))

    for name, tampered in cases:
        path = tmp_path / f"{name}.rec"
        dump_json(path, tampered)
        expect_error(lambda path=path: api.load_recording(path), ERR_INVALID_RECORDING)


@pytest.mark.feature("F-COLLAB-001")
def test_F_COLLAB_001_k_replay_preserves_order_of_staggered_timeouts(api, launch, model, spec, tmp_path):
    """第一个超时答复后发出的新请求，必须排在第二个超时答复之前重放。"""
    model.script(
        "pm",
        turn("collab_request", to="dev", ask="第一问"),
        WAIT,
        turn("collab_request", to="qa", ask="第二问"),
        WAIT,
        turn("deliver", status="success", artifact="login.py"),
    )
    org = launch(spec.with_supervision(collab_timeout_s=scaled(0.15)))
    root = org.submit("交付登录功能", "可以登录", to="pm")
    org.wait_task(root, "succeeded", timeout=5.0)
    path = org.export_recording(tmp_path / "staggered.rec")

    recorded = load_json(path)
    collab_events = [
        (message["event"], message["payload"]["request"]["id"], message["payload"]["request"]["to"])
        for message in recorded["messages"]
        if message["event"] in {"collab_requested", "collab_answered"}
    ]
    assert collab_events == [
        ("collab_requested", "c1", "dev"),
        ("collab_answered", "c1", "dev"),
        ("collab_requested", "c2", "qa"),
        ("collab_answered", "c2", "qa"),
    ]
    replayed = api.replay(path, model=ScriptedModel())
    try:
        assert replayed.task(root)["collaborations"] == recorded["tasks"][root]["collaborations"]
    finally:
        stop_org(replayed)
    assert api.compare(path)["changed"] is False


@pytest.mark.feature("F-COLLAB-001")
def test_F_COLLAB_001_m_pending_request_at_export_does_not_time_out_on_replay(
    api, launch, model, spec, tmp_path
):
    """录制终点仍未超时的请求，回放也不能凭空多出超时消息。"""
    model.script("pm", turn("collab_request", to="dev", ask="还在等回复"), WAIT)
    org = launch(spec.with_supervision(collab_timeout_s=scaled(10.0)))
    root = org.submit("交付登录功能", "可以登录", to="pm")
    wait_until(
        lambda: org.task(root),
        lambda task: len(task["collaborations"]) == 1
        and task["collaborations"][0]["status"] == "pending",
        what="协作请求处于 pending",
    )
    path = org.export_recording(tmp_path / "pending.rec")

    replayed = api.replay(path, model=ScriptedModel())
    try:
        task = replayed.task(root)
        assert task["collaborations"][0]["status"] == "pending"
        assert task["collaborations"][0]["reason"] is None
    finally:
        stop_org(replayed)
    assert api.compare(path)["changed"] is False


@pytest.mark.feature("F-COLLAB-001")
def test_F_COLLAB_001_l_non_positive_collab_timeout_in_spec_is_rejected(launch, spec):
    for value in (0, -1.0, "soon", True):
        expect_error(
            lambda value=value: launch(spec.with_supervision(collab_timeout_s=value)),
            ERR_INVALID_ORG_SPEC,
        )


@pytest.mark.feature("F-COLLAB-001")
def test_F_COLLAB_001_l_non_finite_collab_timeout_in_spec_is_rejected(launch, spec):
    for value in (float("nan"), float("inf"), float("-inf")):
        expect_error(
            lambda value=value: launch(spec.with_supervision(collab_timeout_s=value)),
            ERR_INVALID_ORG_SPEC,
        )
