"""第 2 节 Agent 生命周期（LIFE）"""

from __future__ import annotations

import pytest

from tests.e2e.flows import delegate_to_dev, deliver_ok
from tests.e2e.harness import REASON_ORG_STOPPED, expect_error, turn

pytestmark = pytest.mark.mvp


@pytest.mark.feature("F-LIFE-001")
def test_F_LIFE_001_a_agent_becomes_active_when_given_a_task(launch, model):
    org = launch()
    assert org.agents()["dev"]["state"] == "standby"
    # dev 只汇报进度、不交付，任务保持执行中
    delegate_to_dev(org, model, dev=[turn("report", progress="开始")])
    org.wait_agent("dev", "active")


@pytest.mark.feature("F-LIFE-001")
def test_F_LIFE_001_b_agent_returns_to_standby_after_delivering(launch, model):
    org = launch()
    _, child = delegate_to_dev(org, model, dev=[deliver_ok()], pm_after=[turn("accept")])
    org.wait_task(child["id"], "succeeded")
    org.wait_agent("dev", "standby")


@pytest.mark.feature("F-LIFE-003")
def test_F_LIFE_003_a_stop_cancels_running_tasks_then_all_agents_exit(launch, model):
    org = launch()
    _, child = delegate_to_dev(org, model, dev=[turn("report", progress="进行中")], wait_states=("running",))
    org.stop()
    t = org.task(child["id"])
    assert t["state"] == "cancelled"
    assert t["failure_reason"] == REASON_ORG_STOPPED
    for a in org.agents().values():
        assert a["state"] == "exited"


@pytest.mark.feature("F-LIFE-003")
def test_F_LIFE_003_b_stopping_an_idle_org_exits_cleanly(launch, model):
    org = launch()
    org.stop()
    for a in org.agents().values():
        assert a["state"] == "exited"
    assert model.calls == []  # 没有产生任何任务或模型调用


@pytest.mark.feature("F-LIFE-003")
def test_F_LIFE_003_c_human_actions_after_stop_return_a_stable_error(launch):
    """P65-06：组织停止后，人类写操作返回稳定的 invalid_state，而不是调度器内部错误。"""
    org = launch()
    root = org.submit("停止前的任务", "-", to="pm")
    org.wait_task(root, "running")
    org.stop()

    error = expect_error(lambda: org.submit("停止后的任务", "-", to="pm"), "invalid_state")
    assert "停止" in (error.reason or "")
    expect_error(lambda: org.cancel(root), "invalid_state")
    expect_error(lambda: org.takeover(root, "continue", "继续"), "invalid_state")
    expect_error(lambda: org.publish("org/eng", "hello"), "invalid_state")
