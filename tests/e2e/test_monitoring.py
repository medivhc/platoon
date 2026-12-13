"""F-COMM-006 指标告警：瞬时阈值由组织快照统一给出。"""

from __future__ import annotations

import pytest

from tests.e2e.flows import deliver_ok
from tests.e2e.harness import turn

pytestmark = pytest.mark.v2

ALERT_NAMES = {"approval_backlog", "budget_utilization", "task_failure_ratio"}


def _alerts(org) -> dict:
    return org.metrics()["alerts"]


def _by_name(result: dict) -> dict[str, dict]:
    return {item["name"]: item for item in result["items"]}


@pytest.mark.feature("F-COMM-006")
def test_F_COMM_006_a_healthy_org_reports_no_firing_alerts(launch):
    org = launch()

    result = _alerts(org)

    assert result["status"] == "ok"
    assert result["firing"] == 0
    assert {item["name"] for item in result["items"]} == ALERT_NAMES
    for item in result["items"]:
        assert item["status"] == "ok"
        assert item["value"] == 0
        assert item["threshold"] > 0
        assert item["warning_threshold"] > 0
        assert item["critical_threshold"] >= item["warning_threshold"]
        assert item["runbook"].startswith("docs/OPS.md#")


@pytest.mark.feature("F-COMM-006")
def test_F_COMM_006_b_budget_utilization_escalates_to_critical(launch, model, spec):
    spec.roles.clear()
    spec.role("pm", reports_to=None, budget=100)
    model.script(
        "pm",
        turn("spend", amount=95),
        deliver_ok("warning"),
        turn("spend", amount=5),
        deliver_ok("critical"),
    )
    org = launch()

    first = org.submit("消耗到警告线", "交付", to="pm")
    org.wait_task(first, "succeeded")
    warning = _alerts(org)
    item = _by_name(warning)["budget_utilization"]
    assert warning["status"] == "warning"
    assert warning["firing"] == 1
    assert item["status"] == "firing"
    assert item["severity"] == "warning"
    assert item["value"] == pytest.approx(0.95)
    assert item["threshold"] == pytest.approx(0.9)
    assert item["warning_threshold"] == pytest.approx(0.9)
    assert item["critical_threshold"] == pytest.approx(1.0)

    second = org.submit("消耗到上限", "交付", to="pm")
    org.wait_task(second, "failed")
    critical = _alerts(org)
    item = _by_name(critical)["budget_utilization"]
    assert critical["status"] == "critical"
    assert critical["firing"] == 1
    assert item["severity"] == "critical"
    assert item["value"] == pytest.approx(1.0)
    assert item["threshold"] == pytest.approx(1.0)
    # 少量终态任务不足以判定失败率，避免把 1/2 放大成告警。
    assert _by_name(critical)["task_failure_ratio"]["status"] == "ok"
    assert "样本" in _by_name(critical)["task_failure_ratio"]["summary"]
