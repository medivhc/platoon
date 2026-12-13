"""F-COMM-006 指标告警阈值的边界与摘要。"""

from __future__ import annotations

from typing import Any

import pytest

from platoon.alerts import ALERT_THRESHOLDS, evaluate_alerts

pytestmark = pytest.mark.v2


def _metrics(
    *,
    pending: int = 0,
    utilization: float = 0.0,
    failed: int = 0,
    succeeded: int = 0,
    cancelled: int = 0,
) -> dict[str, Any]:
    terminal_total = failed + succeeded + cancelled
    return {
        "tasks": {
            "total": terminal_total,
            "non_terminal": 0,
            "by_state": {},
            "terminal": {"cancelled": cancelled, "failed": failed, "succeeded": succeeded},
            "failure_ratio": failed / terminal_total if terminal_total else 0.0,
        },
        "approvals": {"pending": pending, "rejections": 0, "task_ids": []},
        "agents": {"total": 0, "by_state": {}},
        "budget": {
            "used": int(utilization * 100),
            "limit": 100,
            "remaining": 100 - int(utilization * 100),
            "model_calls": 0,
            "model_cost": 0,
            "spend": 0,
            "utilization": utilization,
        },
        "supervisor": {"state": "normal", "task": None},
    }


def _by_name(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["name"]: item for item in result["items"]}


@pytest.mark.feature("F-COMM-006")
def test_F_COMM_006_thresholds_are_stable_and_ordered() -> None:
    result = evaluate_alerts(_metrics())

    assert [item["name"] for item in result["items"]] == [
        "approval_backlog",
        "budget_utilization",
        "task_failure_ratio",
    ]
    assert ALERT_THRESHOLDS["approval_backlog"] == {"warning": 1, "critical": 5}
    assert ALERT_THRESHOLDS["budget_utilization"] == {"warning": 0.9, "critical": 1.0}
    assert ALERT_THRESHOLDS["task_failure_ratio"] == {"warning": 0.2, "critical": 0.5}
    assert result["status"] == "ok"
    assert result["firing"] == 0
    for item in result["items"]:
        assert set(item) == {
            "name",
            "status",
            "severity",
            "value",
            "threshold",
            "warning_threshold",
            "critical_threshold",
            "summary",
            "runbook",
        }
        assert item["status"] == "ok"
        assert item["threshold"] == item["warning_threshold"]
        assert item["warning_threshold"] < item["critical_threshold"]
        assert item["runbook"].startswith("docs/OPS.md#")
        assert item["summary"]


@pytest.mark.feature("F-COMM-006")
def test_F_COMM_006_approval_backlog_escalates_from_warning_to_critical() -> None:
    warning = evaluate_alerts(_metrics(pending=1))
    item = _by_name(warning)["approval_backlog"]
    assert warning["status"] == "warning"
    assert warning["firing"] == 1
    assert item["status"] == "firing"
    assert item["severity"] == "warning"
    assert item["value"] == 1
    assert item["threshold"] == 1
    assert item["warning_threshold"] == 1
    assert item["critical_threshold"] == 5

    critical = evaluate_alerts(_metrics(pending=5))
    item = _by_name(critical)["approval_backlog"]
    assert critical["status"] == "critical"
    assert critical["firing"] == 1
    assert item["severity"] == "critical"
    assert item["value"] == 5
    assert item["threshold"] == 5
    assert item["warning_threshold"] == 1
    assert item["critical_threshold"] == 5


@pytest.mark.feature("F-COMM-006")
def test_F_COMM_006_budget_usage_escalates_at_ninety_and_one_hundred_percent() -> None:
    warning = evaluate_alerts(_metrics(utilization=0.9))
    item = _by_name(warning)["budget_utilization"]
    assert warning["status"] == "warning"
    assert item["severity"] == "warning"
    assert item["value"] == 0.9
    assert item["threshold"] == 0.9

    critical = evaluate_alerts(_metrics(utilization=1.0))
    item = _by_name(critical)["budget_utilization"]
    assert critical["status"] == "critical"
    assert item["severity"] == "critical"
    assert item["value"] == 1.0
    assert item["threshold"] == 1.0


@pytest.mark.feature("F-COMM-006")
def test_F_COMM_006_failure_ratio_requires_enough_terminal_samples() -> None:
    too_small = evaluate_alerts(_metrics(failed=1, succeeded=0))
    item = _by_name(too_small)["task_failure_ratio"]
    assert too_small["status"] == "ok"
    assert item["value"] == 1.0
    assert item["threshold"] == 0.2
    assert item["warning_threshold"] == 0.2
    assert item["critical_threshold"] == 0.5
    assert "样本" in item["summary"]

    warning = evaluate_alerts(_metrics(failed=2, succeeded=8))
    item = _by_name(warning)["task_failure_ratio"]
    assert warning["status"] == "warning"
    assert item["value"] == pytest.approx(0.2)
    assert item["threshold"] == 0.2

    critical = evaluate_alerts(_metrics(failed=6, succeeded=4))
    item = _by_name(critical)["task_failure_ratio"]
    assert critical["status"] == "critical"
    assert item["severity"] == "critical"
    assert item["value"] == pytest.approx(0.6)
    assert item["threshold"] == 0.5


@pytest.mark.feature("F-COMM-006")
def test_F_COMM_006_highest_firing_severity_wins_without_leaking_details() -> None:
    result = evaluate_alerts(_metrics(pending=1, utilization=1.0, failed=0, succeeded=10))

    assert result["status"] == "critical"
    assert result["firing"] == 2
    text = " ".join(item["summary"] for item in result["items"])
    for forbidden in ("goal", "artifact", "prompt", "模型上下文"):
        assert forbidden not in text
    assert "docs/OPS.md#" in _by_name(result)["budget_utilization"]["runbook"]
