"""第 7 节 监督与升级（SUP）

标准组织的监督参数：心跳超时 0.5 秒，打回上限 2 次，违规上限 2 次。
"超过上限"指第 3 次才触发。
"""

from __future__ import annotations

import pytest

from tests.e2e.flows import delegate_to_dev, deliver_ok
from tests.e2e.harness import (
    ERR_TOOL_NOT_ALLOWED,
    REASON_AGENT_SUSPENDED,
    REASON_ASSIGNEE_LOST,
    expect_error,
    stays,
    turn,
    wait_until,
)

pytestmark = pytest.mark.mvp

REJECT = turn("reject", reason="还是不行")


def _rejected_three_times(org, model, *, dev_extra=(), pm_extra=()):
    """dev 交付 3 次、pm 打回 3 次，使任务超过打回上限。返回 dev 的子任务。"""
    _, child = delegate_to_dev(
        org,
        model,
        dev=[deliver_ok(), deliver_ok(), deliver_ok(), *dev_extra],
        pm_after=[REJECT, REJECT, REJECT, *pm_extra],
    )
    return org.wait_task(child["id"], "awaiting_human")


# ------------------------------------------------------------ SUP-001 ----
@pytest.mark.feature("F-SUP-001")
def test_F_SUP_001_a_silent_assignee_is_declared_lost(launch, model):
    org = launch()
    _, child = delegate_to_dev(org, model, dev=[turn("report", progress="开始"), turn("hang")])
    t = org.wait_task(child["id"], "failed", timeout=3.0)
    assert t["failure_reason"] == REASON_ASSIGNEE_LOST
    wait_until(
        lambda: [
            o
            for o in model.observations("pm", "task_failed")
            if o["task"]["failure_reason"] == REASON_ASSIGNEE_LOST
        ],
        lambda o: len(o) == 1,
        what="pm 收到失联通知",
    )


@pytest.mark.feature("F-SUP-001")
def test_F_SUP_001_b_idle_agents_are_not_mistaken_for_lost(launch, spec):
    timeout = spec.supervision["heartbeat_timeout_s"] / 10
    org = launch(spec.with_supervision(heartbeat_timeout_s=timeout))
    stays(lambda: org.agents()["dev"]["state"], lambda s: s == "standby", duration=timeout * 3)
    assert not [e for e in org.supervisor()["events"] if e.get("agent") == "dev"]


# ------------------------------------------------------------ SUP-002 ----
@pytest.mark.feature("F-SUP-002")
def test_F_SUP_002_a_third_rejection_degrades_and_stops_retrying(launch, model):
    org = launch()
    t = _rejected_three_times(org, model)
    assert t["rejections"] == 3
    sup = org.wait_supervisor("awaiting_human")
    assert sup["task"] == t["id"]
    # 不再自动交回 dev：dev 只在 3 次交付时被调用过
    stays(lambda: len(model.observations("dev", "task_rejected")), lambda n: n == 2)


@pytest.mark.feature("F-SUP-002")
def test_F_SUP_002_b_rejections_within_limit_are_redone_normally(launch, model):
    org = launch()
    _, child = delegate_to_dev(
        org,
        model,
        dev=[deliver_ok(), deliver_ok(), deliver_ok()],
        pm_after=[REJECT, REJECT],
    )
    t = wait_until(
        lambda: org.task(child["id"]),
        lambda t: t["rejections"] == 2 and t["state"] == "delivered",
        what="第 2 次打回后重做并再次交付",
    )
    assert t["state"] == "delivered"
    assert org.supervisor()["state"] == "normal"


# ------------------------------------------------------------ SUP-003 ----
@pytest.mark.feature("F-SUP-003")
def test_F_SUP_003_a_degraded_task_waits_for_a_human(launch, model):
    org = launch()
    t = _rejected_three_times(org, model)
    stays(lambda: org.task(t["id"])["state"], lambda s: s == "awaiting_human", duration=0.5)


@pytest.mark.feature("F-SUP-003")
def test_F_SUP_003_e_org_lists_the_tasks_waiting_for_approval_with_reason(launch, model):
    """``org.approvals()`` 只返回等待人工接管的任务，且结果是独立快照。"""
    org = launch()
    t = _rejected_three_times(org, model)
    waiting = org.approvals()
    assert [task["id"] for task in waiting] == [t["id"]]
    assert waiting[0]["state"] == "awaiting_human"
    assert waiting[0]["rejections"] == 3
    assert waiting[0]["reason"].startswith("连续打回 3 次（上限 2）")
    assert "还是不行" in waiting[0]["reason"]
    assert [action["decision"] for action in waiting[0]["actions"]] == ["continue", "deliver", "cancel"]
    assert waiting[0]["actions"][0]["requires_payload"] is True
    assert waiting[0]["actions"][2]["requires_payload"] is False

    waiting[0]["state"] = "tampered"
    assert org.approvals()[0]["state"] == "awaiting_human"


@pytest.mark.feature("F-SUP-003")
def test_F_SUP_003_b_human_can_continue_with_an_instruction(launch, model):
    org = launch()
    t = _rejected_three_times(org, model, dev_extra=[deliver_ok("login_v4.py")], pm_extra=[turn("accept")])
    org.takeover(t["id"], "continue", "先补错误处理再提交")
    [ins] = wait_until(
        lambda: model.observations("dev", "instruction"), lambda o: len(o) == 1, what="dev 收到人工指示"
    )
    assert ins["text"] == "先补错误处理再提交"
    done = org.wait_task(t["id"], "succeeded")
    assert done["result"]["artifact"] == "login_v4.py"


@pytest.mark.feature("F-SUP-003")
def test_F_SUP_003_c_human_can_deliver_the_result_directly(launch, model):
    org = launch()
    t = _rejected_three_times(org, model)
    org.takeover(t["id"], "deliver", {"artifact": "human_login.py"})
    done = org.wait_task(t["id"], "succeeded")
    assert done["result"]["artifact"] == "human_login.py"


@pytest.mark.feature("F-SUP-003")
def test_F_SUP_003_f_human_delivery_unblocks_the_parent_task(launch, model):
    """人工交付审批中的子任务后，发起方 agent 应被唤醒并继续完成父任务。"""
    model.script(
        "pm",
        turn("delegate", to="dev", goal="写代码", acceptance="能跑"),
        turn("wait"),
        REJECT,
        turn("wait"),
        REJECT,
        turn("wait"),
        REJECT,
        turn("wait"),
        turn("accept"),
        turn("deliver", status="success", artifact="root-1"),
    )
    model.script("dev", deliver_ok(), deliver_ok(), deliver_ok())
    org = launch()
    root = org.submit("交付登录功能", "可以登录", to="pm")
    child = org.wait_child(root, "dev")
    org.wait_task(child["id"], "awaiting_human")

    org.takeover(child["id"], "deliver", {"artifact": "human"})

    done = org.wait_task(root, "succeeded")
    assert done["result"] == {"artifact": "root-1"}
    assert org.task(child["id"])["result"] == {"artifact": "human"}
    assert not [event for event in org.supervisor()["events"] if event["kind"] == "scheduler_panic"]


@pytest.mark.feature("F-SUP-003")
def test_F_SUP_003_d_human_can_cancel(launch, model):
    org = launch()
    t = _rejected_three_times(org, model)
    org.takeover(t["id"], "cancel")
    org.wait_task(t["id"], "cancelled")


@pytest.mark.feature("F-SUP-003")
def test_F_SUP_003_h_python_takeover_validates_payloads_like_http(launch, model):
    """P65-05：Python 与 HTTP 的 takeover payload 规则一致，非法输入不改变任务状态。"""
    org = launch()
    t = _rejected_three_times(org, model)

    expect_error(lambda: org.takeover(t["id"], "continue", None), "invalid_request")
    expect_error(lambda: org.takeover(t["id"], "continue", ""), "invalid_request")
    expect_error(lambda: org.takeover(t["id"], "continue", 123), "invalid_request")
    expect_error(lambda: org.takeover(t["id"], "deliver", None), "invalid_request")

    # 被拒绝的接管不能改变状态，也不能污染录制。
    assert org.task(t["id"])["state"] == "awaiting_human"
    assert [item["id"] for item in org.approvals()] == [t["id"]]

    # cancel 的 payload 可选，仍然可以关闭审批。
    org.takeover(t["id"], "cancel", {"ignored": True})
    org.wait_task(t["id"], "cancelled")


@pytest.mark.feature("F-SUP-003")
def test_F_SUP_003_g_cancelling_approval_unblocks_the_parent_task(launch, model):
    """人工取消审批中的子任务后，发起方 agent 应收到事件并结束父任务，而不是永久 running。"""
    model.script(
        "pm",
        turn("delegate", to="dev", goal="写代码", acceptance="能跑"),
        turn("wait"),
        REJECT,
        turn("wait"),
        REJECT,
        turn("wait"),
        REJECT,
        turn("wait"),
        turn("accept"),
        turn("deliver", status="failure", reason="子任务被人工取消"),
    )
    model.script("dev", deliver_ok(), deliver_ok(), deliver_ok())
    org = launch()
    root = org.submit("交付登录功能", "可以登录", to="pm")
    child = org.wait_child(root, "dev")
    org.wait_task(child["id"], "awaiting_human")

    org.takeover(child["id"], "cancel")

    assert org.task(child["id"])["state"] == "cancelled"
    wait_until(
        lambda: model.observations("pm", "task_cancelled"),
        lambda items: len(items) == 1,
        what="pm 收到子任务取消通知",
    )
    failed = org.wait_task(root, "failed")
    assert failed["failure_reason"] == "子任务被人工取消"
    assert not [event for event in org.supervisor()["events"] if event["kind"] == "scheduler_panic"]


# ------------------------------------------------------------ SUP-004 ----
@pytest.mark.feature("F-SUP-004")
def test_F_SUP_004_a_unauthorised_tool_call_is_blocked_and_counted(launch, model):
    org = launch()
    delegate_to_dev(org, model, dev=[turn("call_tool", tool="run_tests")])
    [r] = wait_until(
        lambda: model.action_results("dev", "call_tool"), lambda r: len(r) == 1, what="dev 的工具调用得到结果"
    )
    assert r["ok"] is False
    assert r["error"] == ERR_TOOL_NOT_ALLOWED
    assert org.violations("dev") == 1


@pytest.mark.feature("F-SUP-004")
def test_F_SUP_004_b_exceeding_the_violation_limit_suspends_the_agent(launch, model):
    org = launch()
    bad = turn("call_tool", tool="run_tests")
    _, child = delegate_to_dev(org, model, dev=[bad, bad, bad])
    org.wait_agent("dev", "suspended")
    assert org.violations("dev") == 3
    t = org.wait_task(child["id"], "failed")
    assert t["failure_reason"] == REASON_AGENT_SUSPENDED
    events = org.supervisor()["events"]
    assert any(e["kind"] == "agent_suspended" and e["agent"] == "dev" for e in events)


# ------------------------------------------------------------ SUP-005 ----
@pytest.mark.feature("F-SUP-005")
def test_F_SUP_005_a_supervisor_is_normal_after_launch(launch):
    org = launch()
    sup = org.supervisor()
    assert sup["state"] == "normal"
    assert sup["reason"] is None


@pytest.mark.feature("F-SUP-005")
def test_F_SUP_005_b_degraded_supervisor_explains_why(launch, model):
    org = launch()
    t = _rejected_three_times(org, model)
    sup = org.wait_supervisor("awaiting_human")
    assert sup["task"] == t["id"]
    assert sup["reason"]  # 有可读的原因
