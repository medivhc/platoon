"""W18 发布后迭代：预算与用量明细（F-BUDGET-004）。"""

from __future__ import annotations

import pytest

from tests.e2e.flows import delegate_to_dev, deliver_ok
from tests.e2e.harness import expect_error, reply, turn

pytestmark = pytest.mark.v2


@pytest.mark.feature("F-BUDGET-004")
def test_F_BUDGET_004_usage_detail_tracks_spend_and_model_calls(launch, model, spec):
    spec.role("pm", reports_to=None, budget=100)
    model.script("pm", turn("spend", amount=40), deliver_ok("usage-1"))
    org = launch()

    task = org.submit("交付用量示例", "产出交付物", to="pm")
    org.wait_task(task, "succeeded")

    detail = org.usage("pm")
    assert detail["used"] == 40
    assert detail["limit"] == 100
    assert detail["remaining"] == 60
    assert detail["spend"] == 40
    assert detail["model_calls"] == 2
    assert detail["model_cost"] == 0
    assert detail["utilization"] == pytest.approx(0.4)

    total = org.usage()
    assert total["used"] == 40
    assert total["limit"] >= 100
    assert total["model_calls"] >= 2

    # 旧接口保持兼容：只返回 used / limit。
    assert org.budget("pm") == {"used": 40, "limit": 100}


@pytest.mark.feature("F-BUDGET-004")
def test_F_BUDGET_004_unknown_agent_is_stable_error(launch):
    org = launch()
    expect_error(lambda: org.usage("nobody"), "unknown_agent")


@pytest.mark.feature("F-BUDGET-004")
def test_F_BUDGET_004_model_cost_is_charged_and_counted(launch, model, spec, llm):
    spec.role("pm", reports_to=None, budget=1000)
    spec.role("dev", reports_to="pm", model="fake-model", budget=100)
    llm.answer("fake-model", reply("deliver", status="success", artifact="model-cost", cost=3))
    org = launch()

    _, child = delegate_to_dev(org, model, pm_after=[turn("accept")])
    org.wait_task(child["id"], "succeeded")

    detail = org.usage("dev")
    assert detail["used"] == 3
    assert detail["model_cost"] == 3
    assert detail["model_calls"] == 1
    assert detail["spend"] == 0
    assert org.budget("dev") == {"used": 3, "limit": 100}
