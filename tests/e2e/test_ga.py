"""v1.0 GA 加固：外部请求限流与运行期崩溃自动恢复。

对应 FEATURES.md 第 7 节 F-SUP-006 / F-SUP-007。
"""

from __future__ import annotations

import pytest

from tests.e2e.flows import deliver_ok
from tests.e2e.harness import (
    ERR_INVALID_ORG_SPEC,
    ERR_RATE_LIMITED,
    REASON_AGENT_CRASHED,
    expect_error,
    panic,
    turn,
    wait_until,
)

pytestmark = pytest.mark.mvp


# ------------------------------------------------------------ SUP-006 ----
@pytest.mark.feature("F-SUP-006")
def test_F_SUP_006_a_requests_over_the_limit_are_rejected(spec, model, launch):
    spec.with_rate_limit(max_requests=2, window_s=60)
    model.script("pm", turn("wait"), turn("wait"))
    org = launch()

    first = org.submit("第一个目标", "可以验收", to="pm")
    second = org.submit("第二个目标", "可以验收", to="pm")
    org.wait_task(first, "accepted", "running")
    org.wait_task(second, "accepted", "running")

    caught = expect_error(lambda: org.submit("第三个目标", "可以验收", to="pm"), ERR_RATE_LIMITED)
    assert "2" in str(caught)
    # 被限流的请求没有创建任务，组织仍可查询、已有任务不受影响。
    assert set(org.tasks_snapshot()) == {first, second}


@pytest.mark.feature("F-SUP-006")
def test_F_SUP_006_b_invalid_rate_limit_is_rejected_at_launch(spec, launch):
    spec.with_rate_limit(max_requests=-1, window_s=60)
    expect_error(launch, ERR_INVALID_ORG_SPEC)


# ------------------------------------------------------------ SUP-007 ----
@pytest.mark.feature("F-SUP-007")
def test_F_SUP_007_a_agent_panic_is_captured_and_agent_restarts(launch, model):
    model.script(
        "dev",
        panic("模拟模型适配器崩溃"),
        deliver_ok("after-restart"),
    )
    org = launch()

    crashed = org.submit("先触发一次崩溃", "崩溃后组织仍可用", to="dev")
    failed = org.wait_task(crashed, "failed")
    assert failed["failure_reason"] == REASON_AGENT_CRASHED

    # panic 被捕获后执行重启钩子：agent 回到待命，调度线程没有退出。
    org.wait_agent("dev", "standby")
    wait_until(
        lambda: [event["kind"] for event in org.supervisor()["events"]],
        lambda kinds: "agent_crashed" in kinds and "agent_restarted" in kinds,
        what="监督者记录崩溃与重启事件",
    )
    crash_event = next(event for event in org.supervisor()["events"] if event["kind"] == "agent_crashed")
    assert "模拟模型适配器崩溃" in crash_event["reason"]

    recovered = org.submit("恢复后继续工作", "能正常交付", to="dev")
    done = org.wait_task(recovered, "succeeded")
    assert done["result"]["artifact"] == "after-restart"
