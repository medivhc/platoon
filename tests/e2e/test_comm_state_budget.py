"""第 4–6 节 频道（COMM）、共享知识（STATE）、预算（BUDGET）"""

from __future__ import annotations

import pytest

from tests.e2e.flows import delegate_to_dev, deliver_ok
from tests.e2e.harness import (
    ERR_KB_NOT_FOUND,
    ERR_KB_NOT_OWNER,
    REASON_BUDGET_EXHAUSTED,
    stays,
    turn,
    wait_until,
)

pytestmark = pytest.mark.mvp


# ---------------------------------------------------------------- COMM ----
def _publish_two(org):
    org.publish("org/eng/dev/build", {"ok": True})
    org.publish("org/eng/qa/report", {"passed": 12})


@pytest.mark.feature("F-COMM-001")
def test_F_COMM_001_a_agent_only_receives_subscribed_channels(launch):
    org = launch()
    _publish_two(org)
    # pm 订阅了全部，等它收齐两条，说明两条消息都已发出
    wait_until(lambda: org.received("pm"), lambda r: len(r) == 2, what="pm 收到两条消息")
    got = stays(lambda: org.received("dev"), lambda r: len(r) <= 1)
    assert [m["channel"] for m in got] == ["org/eng/dev/build"]


@pytest.mark.feature("F-COMM-001")
def test_F_COMM_001_b_wildcard_subscription_covers_sub_paths(launch):
    org = launch()
    _publish_two(org)
    got = wait_until(lambda: org.received("pm"), lambda r: len(r) == 2, what="pm 收到两条消息")
    assert {m["channel"] for m in got} == {"org/eng/dev/build", "org/eng/qa/report"}


# --------------------------------------------------------------- STATE ----
def _dev_does(org, model, *turns):
    """让 dev 在执行任务时做若干动作，返回 dev 的全部动作结果。"""
    delegate_to_dev(org, model, dev=list(turns))
    return wait_until(
        lambda: model.observations("dev", "action_result"),
        lambda r: len(r) == len(turns),
        what=f"dev 的 {len(turns)} 个动作都得到结果",
    )


@pytest.mark.feature("F-STATE-001")
def test_F_STATE_001_a_reading_returns_value_and_version(launch, model):
    org = launch()
    [r] = _dev_does(org, model, turn("read_kb", key="policy/code-style"))
    assert r["ok"] is True
    assert r["result"]["value"] == "PEP 8"
    assert r["result"]["version"] == 1


@pytest.mark.feature("F-STATE-001")
def test_F_STATE_001_b_reading_always_returns_the_latest_version(launch, model):
    org = launch()
    model.script(
        "pm",
        turn("write_kb", key="policy/code-style", value="Black"),
        turn("delegate", to="dev", goal="按规范写代码", acceptance="通过"),
    )
    model.script("dev", turn("read_kb", key="policy/code-style"))
    org.submit("交付登录功能", "可以登录", to="pm")
    [r] = wait_until(
        lambda: model.action_results("dev", "read_kb"), lambda r: len(r) == 1, what="dev 读到知识"
    )
    assert r["result"]["value"] == "Black"
    assert r["result"]["version"] == 2


@pytest.mark.feature("F-STATE-001")
def test_F_STATE_001_c_reading_a_missing_key_says_not_found(launch, model):
    org = launch()
    [r] = _dev_does(org, model, turn("read_kb", key="policy/unknown"))
    assert r["ok"] is False
    assert r["error"] == ERR_KB_NOT_FOUND


@pytest.mark.feature("F-STATE-002")
def test_F_STATE_002_a_owner_can_write_and_version_increments(launch, model):
    org = launch()
    model.script("pm", turn("write_kb", key="policy/code-style", value="Black"))
    org.submit("更新规范", "已更新", to="pm")
    kb = wait_until(lambda: org.kb_get("policy/code-style"), lambda k: k["version"] == 2, what="知识被更新")
    assert kb["value"] == "Black"
    assert kb["owner"] == "pm"


@pytest.mark.feature("F-STATE-002")
def test_F_STATE_002_b_non_owner_write_is_rejected(launch, model):
    org = launch()
    [r] = _dev_does(org, model, turn("write_kb", key="policy/code-style", value="随意"))
    assert r["ok"] is False
    assert r["error"] == ERR_KB_NOT_OWNER
    kb = org.kb_get("policy/code-style")
    assert (kb["value"], kb["version"]) == ("PEP 8", 1)


# -------------------------------------------------------------- BUDGET ----
@pytest.mark.feature("F-BUDGET-001")
def test_F_BUDGET_001_a_exhausted_budget_fails_the_task_and_notifies_the_issuer(launch, spec, model):
    spec.roles["dev"]["budget"] = 100
    org = launch()
    _, child = delegate_to_dev(
        org, model, dev=[turn("spend", amount=60), turn("spend", amount=40), deliver_ok()]
    )
    t = org.wait_task(child["id"], "failed")
    assert t["failure_reason"] == REASON_BUDGET_EXHAUSTED
    assert model.remaining("dev") == 1  # 耗尽后没有再取回合
    wait_until(
        lambda: [
            o
            for o in model.observations("pm", "task_failed")
            if o["task"]["failure_reason"] == REASON_BUDGET_EXHAUSTED
        ],
        lambda o: len(o) == 1,
        what="pm 收到预算耗尽通知",
    )


@pytest.mark.feature("F-BUDGET-001")
def test_F_BUDGET_001_b_work_within_budget_completes_normally(launch, spec, model):
    spec.roles["dev"]["budget"] = 100
    org = launch()
    _, child = delegate_to_dev(
        org, model, dev=[turn("spend", amount=60), deliver_ok()], pm_after=[turn("accept")]
    )
    org.wait_task(child["id"], "succeeded")
    assert org.budget("dev") == {"used": 60, "limit": 100}


@pytest.mark.feature("F-BUDGET-002")
def test_F_BUDGET_002_a_usage_is_queryable_per_agent_and_for_the_org(launch, model):
    org = launch()
    model.script(
        "pm",
        turn("spend", amount=10),
        turn("delegate", to="dev", goal="写代码", acceptance="能跑"),
        turn("delegate", to="qa", goal="写测试", acceptance="能跑"),
    )
    model.script("dev", turn("spend", amount=60), deliver_ok())
    model.script("qa", turn("spend", amount=30), deliver_ok())
    root = org.submit("交付登录功能", "可以登录", to="pm")
    org.wait_child(root, "dev", "delivered")
    org.wait_child(root, "qa", "delivered")

    assert org.budget("dev") == {"used": 60, "limit": 10000}
    assert org.budget("qa")["used"] == 30
    assert org.budget("pm")["used"] == 10
    assert org.budget()["used"] == 100
