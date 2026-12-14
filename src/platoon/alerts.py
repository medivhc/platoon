"""指标告警的固定阈值与瞬时判定（F-COMM-006）。

告警只读取 :meth:`platoon.org.Org.metrics` 已经聚合好的计数与摘要，不接触任务目标、
交付物、审批原因或模型上下文。这里给出的是**瞬时值**：持续时长、抑制与通知由外部
监控系统（例如 Prometheus Alertmanager）负责。阈值对所有组织一致，不通过查询参数调整。
"""

from __future__ import annotations

from typing import Any

# 名称会出现在 JSON、Prometheus 标签与面板里，发布后不要改名。
ALERT_THRESHOLDS: dict[str, dict[str, float]] = {
    "approval_backlog": {"warning": 1, "critical": 5},
    "budget_utilization": {"warning": 0.9, "critical": 1.0},
    "task_failure_ratio": {"warning": 0.2, "critical": 0.5},
}

# 失败率需要的最小终态样本数；样本不足时只展示当前比例，不升级为告警。
FAILURE_RATIO_MIN_SAMPLES = 5

_RUNBOOKS = {
    "approval_backlog": "docs/OPS.md#approval-backlog",
    "budget_utilization": "docs/OPS.md#budget-utilization",
    "task_failure_ratio": "docs/OPS.md#task-failure-ratio",
}

_SEVERITY_RANK = {"ok": 0, "warning": 1, "critical": 2}


def _item(
    name: str,
    *,
    value: float,
    severity: str,
    threshold: float,
    summary: str,
) -> dict[str, Any]:
    thresholds = ALERT_THRESHOLDS[name]
    return {
        "name": name,
        "status": "firing" if severity != "ok" else "ok",
        "severity": severity,
        "value": value,
        "threshold": threshold,
        "warning_threshold": thresholds["warning"],
        "critical_threshold": thresholds["critical"],
        "summary": summary,
        "runbook": _RUNBOOKS[name],
    }


def _escalate(name: str, value: float) -> tuple[str, float]:
    """按固定阈值返回 (severity, 命中的阈值)；未触发时返回警告阈值。"""
    thresholds = ALERT_THRESHOLDS[name]
    if value >= thresholds["critical"]:
        return "critical", thresholds["critical"]
    if value >= thresholds["warning"]:
        return "warning", thresholds["warning"]
    return "ok", thresholds["warning"]


def _approval_backlog(metrics: dict[str, Any]) -> dict[str, Any]:
    value = int(metrics["approvals"]["pending"])
    severity, threshold = _escalate("approval_backlog", value)
    if severity == "ok":
        summary = f"待审批 {value} 个，低于警告阈值 {threshold:g}。"
    else:
        summary = f"待审批 {value} 个，已达到{_label(severity)}阈值 {threshold:g}。"
    return _item(
        "approval_backlog",
        value=value,
        severity=severity,
        threshold=threshold,
        summary=summary,
    )


def _budget_utilization(metrics: dict[str, Any]) -> dict[str, Any]:
    value = float(metrics["budget"]["utilization"])
    severity, threshold = _escalate("budget_utilization", value)
    if severity == "ok":
        summary = f"预算利用率 {value:.1%}，低于警告阈值 {threshold:.0%}。"
    else:
        summary = f"预算利用率 {value:.1%}，已达到{_label(severity)}阈值 {threshold:.0%}。"
    return _item(
        "budget_utilization",
        value=value,
        severity=severity,
        threshold=threshold,
        summary=summary,
    )


def _task_failure_ratio(metrics: dict[str, Any]) -> dict[str, Any]:
    terminal = metrics["tasks"]["terminal"]
    samples = sum(int(terminal.get(state, 0) or 0) for state in terminal)
    value = float(metrics["tasks"]["failure_ratio"])
    warning = ALERT_THRESHOLDS["task_failure_ratio"]["warning"]
    if samples < FAILURE_RATIO_MIN_SAMPLES:
        summary = (
            f"终态样本 {samples} 个，少于 {FAILURE_RATIO_MIN_SAMPLES} 个，暂不判定失败率"
            f"（当前 {value:.1%}）。"
        )
        return _item(
            "task_failure_ratio",
            value=value,
            severity="ok",
            threshold=warning,
            summary=summary,
        )
    severity, threshold = _escalate("task_failure_ratio", value)
    if severity == "ok":
        summary = f"终态任务失败率 {value:.1%}，低于警告阈值 {threshold:.0%}。"
    else:
        summary = f"终态任务失败率 {value:.1%}，已达到{_label(severity)}阈值 {threshold:.0%}。"
    return _item(
        "task_failure_ratio",
        value=value,
        severity=severity,
        threshold=threshold,
        summary=summary,
    )


def _label(severity: str) -> str:
    return {"warning": "警告", "critical": "严重"}.get(severity, severity)


def evaluate_alerts(metrics: dict[str, Any]) -> dict[str, Any]:
    """根据指标快照返回告警总状态、触发数与逐条明细。

    ``metrics`` 必须是 :meth:`platoon.org.Org.metrics` 的形状；返回结构是稳定契约：

    ``{"status": "ok"|"warning"|"critical", "firing": N, "items": [...]}``
    """
    items = [
        _approval_backlog(metrics),
        _budget_utilization(metrics),
        _task_failure_ratio(metrics),
    ]
    status = "ok"
    for item in items:
        if _SEVERITY_RANK[item["severity"]] > _SEVERITY_RANK[status]:
            status = item["severity"]
    return {
        "status": status,
        "firing": sum(1 for item in items if item["status"] == "firing"),
        "items": items,
    }
