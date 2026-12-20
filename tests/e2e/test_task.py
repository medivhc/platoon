"""第 3 节 任务委派（TASK）"""

from __future__ import annotations

import json

import pytest

from tests.e2e.flows import ACCEPT, GOAL, delegate_to_dev, deliver_ok
from tests.e2e.harness import (
    ERR_NOT_DIRECT_SUBORDINATE,
    ERR_TASK_ALREADY_ENDED,
    WAIT,
    expect_error,
    stays,
    turn,
    wait_until,
)

pytestmark = pytest.mark.mvp


@pytest.mark.feature("F-TASK-001")
def test_F_TASK_001_submit_rejects_blank_goal_without_recording(launch, tmp_path):
    org = launch()
    for goal in ("", "   "):
        expect_error(lambda goal=goal: org.submit(goal, "验收", to="pm"), "invalid_request")
    expect_error(lambda: org.task("t1"), "unknown_task")
    recording = org.export_recording(tmp_path / "blank-submit.json")
    data = json.loads(recording.read_text(encoding="utf-8"))
    assert data["tasks"] == {}
    assert data["human_actions"] == []


@pytest.mark.feature("F-TASK-001")
def test_F_TASK_001_a_delegating_to_direct_subordinate_creates_accepted_task(launch, model):
    org = launch()
    _, child = delegate_to_dev(org, model)
    assert child["issuer"] == "pm"
    assert child["assignee"] == "dev"
    assert child["goal"] == GOAL
    assert child["acceptance"] == ACCEPT
    assert child["state"] in {"accepted", "running"}


def _dev_delegates_to(org, model, target):
    """让 dev 拿到一个任务，并在执行中尝试委派给 target。"""
    _, child = delegate_to_dev(
        org, model, dev=[turn("delegate", to=target, goal="帮我测一下", acceptance="通过")]
    )
    results = wait_until(
        lambda: model.action_results("dev", "delegate"),
        lambda r: len(r) == 1,
        what="dev 的委派动作得到结果",
    )
    return child, results[0]


@pytest.mark.feature("F-TASK-002")
def test_F_TASK_002_a_delegating_sideways_is_rejected(launch, model):
    org = launch()
    child, result = _dev_delegates_to(org, model, "qa")
    assert result["ok"] is False
    assert result["error"] == ERR_NOT_DIRECT_SUBORDINATE
    assert org.task(child["id"])["children"] == []
    assert model.calls_for("qa") == []  # qa 没有收到任何任务


@pytest.mark.feature("F-TASK-002")
def test_F_TASK_002_b_delegating_upward_is_rejected(launch, model):
    org = launch()
    child, result = _dev_delegates_to(org, model, "pm")
    assert result["ok"] is False
    assert result["error"] == ERR_NOT_DIRECT_SUBORDINATE
    assert org.task(child["id"])["children"] == []


@pytest.mark.feature("F-TASK-003")
def test_F_TASK_003_a_progress_reports_are_visible_in_order(launch, model):
    org = launch()
    _, child = delegate_to_dev(
        org, model, dev=[turn("report", progress="完成 30%"), turn("report", progress="完成 80%")]
    )
    t = wait_until(lambda: org.task(child["id"]), lambda t: len(t["progress"]) == 2, what="两条进度")
    assert t["progress"] == ["完成 30%", "完成 80%"]


@pytest.mark.feature("F-TASK-004")
def test_F_TASK_004_a_successful_delivery_carries_the_artifact(launch, model):
    org = launch()
    _, child = delegate_to_dev(org, model, dev=[deliver_ok("login.py")], pm_after=[turn("accept")])
    t = org.wait_task(child["id"], "succeeded")
    assert t["result"]["artifact"] == "login.py"


@pytest.mark.feature("F-TASK-004")
def test_F_TASK_004_b_failed_delivery_carries_the_reason(launch, model):
    org = launch()
    _, child = delegate_to_dev(org, model, dev=[turn("deliver", status="failure", reason="依赖的库无法安装")])
    t = org.wait_task(child["id"], "failed")
    assert t["failure_reason"] == "依赖的库无法安装"


@pytest.mark.feature("F-TASK-005")
def test_F_TASK_005_a_rejected_result_is_redone_with_the_reason(launch, model):
    org = launch()
    _, child = delegate_to_dev(
        org,
        model,
        dev=[deliver_ok(), deliver_ok("login_v2.py")],
        pm_after=[turn("reject", reason="缺少错误处理")],
    )
    rejected = wait_until(
        lambda: model.observations("dev", "task_rejected"), lambda o: len(o) == 1, what="dev 收到打回"
    )
    assert rejected[0]["reason"] == "缺少错误处理"
    t = org.wait_task(child["id"], "delivered")  # 重做后再次交付，等待验收
    assert t["rejections"] == 1
    assert t["result"]["artifact"] == "login_v2.py"


@pytest.mark.feature("F-TASK-005")
def test_F_TASK_005_b_redone_result_can_then_be_accepted(launch, model):
    org = launch()
    _, child = delegate_to_dev(
        org,
        model,
        dev=[deliver_ok(), deliver_ok("login_v2.py")],
        pm_after=[turn("reject", reason="缺少错误处理"), turn("accept")],
    )
    t = org.wait_task(child["id"], "succeeded")
    assert t["rejections"] == 1


@pytest.mark.feature("F-TASK-006")
def test_F_TASK_006_a_issuer_can_cancel_a_running_task(launch, model):
    org = launch()
    _, child = delegate_to_dev(org, model, dev=[turn("report", progress="进行中")], wait_states=("running",))
    org.cancel(child["id"])
    org.wait_task(child["id"], "cancelled")
    wait_until(
        lambda: model.observations("dev", "task_cancelled"), lambda o: len(o) == 1, what="dev 收到取消"
    )
    wait_until(
        lambda: model.observations("pm", "task_cancelled"),
        lambda o: len(o) == 1,
        what="发起方 pm 收到子任务取消",
    )


@pytest.mark.feature("F-TASK-006")
def test_F_TASK_006_b_cancelling_a_goal_cancels_all_its_subtasks(launch, model):
    org = launch()
    model.script(
        "pm",
        turn("delegate", to="dev", goal="写代码", acceptance="能跑"),
        turn("delegate", to="qa", goal="写测试", acceptance="能跑"),
    )
    model.script("dev", turn("report", progress="写代码中"))
    model.script("qa", turn("report", progress="写测试中"))
    root = org.submit("交付登录功能", "可以登录", to="pm")
    dev_task = org.wait_child(root, "dev", "running")
    qa_task = org.wait_child(root, "qa", "running")

    org.cancel(root)

    for tid in (root, dev_task["id"], qa_task["id"]):
        org.wait_task(tid, "cancelled")


@pytest.mark.feature("F-TASK-006")
def test_F_TASK_006_c_an_ended_task_cannot_be_cancelled(launch, model):
    org = launch()
    _, child = delegate_to_dev(org, model, dev=[deliver_ok()], pm_after=[turn("accept")])
    org.wait_task(child["id"], "succeeded")
    expect_error(lambda: org.cancel(child["id"]), ERR_TASK_ALREADY_ENDED)
    stays(lambda: org.task(child["id"])["state"], lambda s: s == "succeeded")


@pytest.mark.feature("F-TASK-007")
def test_F_TASK_007_a_goal_shows_its_full_delegation_chain(launch, model):
    org = launch()
    model.script(
        "pm",
        turn("delegate", to="dev", goal="写代码", acceptance="能跑"),
        turn("delegate", to="qa", goal="写测试", acceptance="能跑"),
        WAIT,
        turn("accept"),
        WAIT,
        turn("accept"),
    )
    model.script("dev", deliver_ok("login.py"))
    model.script("qa", deliver_ok("test_login.py"))
    root = org.submit("交付登录功能", "可以登录", to="pm")
    org.wait_child(root, "dev", "succeeded")
    org.wait_child(root, "qa", "succeeded")

    t = org.task(root)
    assert t["issuer"] == "human"
    assert t["assignee"] == "pm"
    children = {org.task(c)["assignee"]: org.task(c) for c in t["children"]}
    assert set(children) == {"dev", "qa"}
    assert children["dev"]["result"]["artifact"] == "login.py"
    assert children["qa"]["result"]["artifact"] == "test_login.py"
