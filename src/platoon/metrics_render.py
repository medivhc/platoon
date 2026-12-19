"""监控指标与面板的渲染：JSON 之外的 Prometheus 文本与 HTML 页面。

``httpapi`` 负责路由、鉴权与错误信封；本模块只把已经聚合好的指标快照转成
外部系统可抓取的文本或浏览器可读页面，便于单独演进与测试。
"""

from __future__ import annotations

import html
from typing import Any


def _metric_label(value: Any) -> str:
    """转义 Prometheus 标签值中的反斜杠、换行与双引号。"""
    return str(value).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def render_prometheus(payload: dict[str, Any]) -> str:
    tasks = payload["tasks"]
    approvals = payload["approvals"]
    agents = payload["agents"]
    budget = payload["budget"]
    supervisor = payload["supervisor"]
    requests_total = payload.get("requests_total", 0)
    errors_total = payload.get("errors_total", 0)
    latency_ms_p99 = payload.get("latency_ms_p99", 0.0)
    lines = [
        "# HELP platoon_up HTTP 服务是否可用（固定为 1，仅表示本次抓取成功）。",
        "# TYPE platoon_up gauge",
        "platoon_up 1",
        "# HELP platoon_info 组织与版本信息。",
        "# TYPE platoon_info gauge",
        (
            f'platoon_info{{org="{_metric_label(payload["org"])}",'
            f'version="{_metric_label(payload["version"])}"}} 1'
        ),
        "# HELP platoon_uptime_seconds HTTP 服务启动后的秒数。",
        "# TYPE platoon_uptime_seconds gauge",
        f"platoon_uptime_seconds {payload['uptime_seconds']}",
        "# HELP platoon_requests_total HTTP 请求总数（含当前抓取）。",
        "# TYPE platoon_requests_total counter",
        f"platoon_requests_total {requests_total}",
        "# HELP platoon_errors_total 返回 4xx/5xx 的 HTTP 请求总数。",
        "# TYPE platoon_errors_total counter",
        f"platoon_errors_total {errors_total}",
        "# HELP platoon_latency_ms_p99 最近请求延迟的 p99（毫秒）。",
        "# TYPE platoon_latency_ms_p99 gauge",
        f"platoon_latency_ms_p99 {latency_ms_p99}",
        "# HELP platoon_tasks_total 按状态统计的任务数。",
        "# TYPE platoon_tasks_total gauge",
    ]
    for state, count in tasks["by_state"].items():
        lines.append(f'platoon_tasks_total{{state="{_metric_label(state)}"}} {count}')
    lines += [
        "# HELP platoon_tasks_non_terminal 尚未进入终态的任务数。",
        "# TYPE platoon_tasks_non_terminal gauge",
        f"platoon_tasks_non_terminal {tasks['non_terminal']}",
        "# HELP platoon_tasks_terminal_total 已进入终态的任务数。",
        "# TYPE platoon_tasks_terminal_total gauge",
    ]
    for state, count in tasks["terminal"].items():
        lines.append(f'platoon_tasks_terminal_total{{state="{_metric_label(state)}"}} {count}')
    lines += [
        "# HELP platoon_task_failure_ratio 终态任务中 failed 的比例。",
        "# TYPE platoon_task_failure_ratio gauge",
        f"platoon_task_failure_ratio {tasks['failure_ratio']}",
        "# HELP platoon_approval_backlog 等待人工接管的任务数。",
        "# TYPE platoon_approval_backlog gauge",
        f"platoon_approval_backlog {approvals['pending']}",
        "# HELP platoon_approval_rejections 待审批任务累计打回次数。",
        "# TYPE platoon_approval_rejections gauge",
        f"platoon_approval_rejections {approvals['rejections']}",
        "# HELP platoon_agents_total 组织内角色总数。",
        "# TYPE platoon_agents_total gauge",
        f"platoon_agents_total {agents['total']}",
        "# HELP platoon_agents_state 按生命周期状态统计的角色数。",
        "# TYPE platoon_agents_state gauge",
    ]
    for state, count in agents["by_state"].items():
        lines.append(f'platoon_agents_state{{state="{_metric_label(state)}"}} {count}')
    lines += [
        "# HELP platoon_budget_used 已用预算。",
        "# TYPE platoon_budget_used gauge",
        f"platoon_budget_used {budget['used']}",
        "# HELP platoon_budget_limit 预算上限。",
        "# TYPE platoon_budget_limit gauge",
        f"platoon_budget_limit {budget['limit']}",
        "# HELP platoon_budget_remaining 剩余预算。",
        "# TYPE platoon_budget_remaining gauge",
        f"platoon_budget_remaining {budget['remaining']}",
        "# HELP platoon_budget_utilization 预算利用率（0-1）。",
        "# TYPE platoon_budget_utilization gauge",
        f"platoon_budget_utilization {budget['utilization']}",
        "# HELP platoon_model_calls_total 模型调用次数。",
        "# TYPE platoon_model_calls_total counter",
        f"platoon_model_calls_total {budget['model_calls']}",
        "# HELP platoon_model_cost 模型成本。",
        "# TYPE platoon_model_cost gauge",
        f"platoon_model_cost {budget['model_cost']}",
        "# HELP platoon_spend 显式 spend 总量。",
        "# TYPE platoon_spend gauge",
        f"platoon_spend {budget['spend']}",
        "# HELP platoon_supervisor_awaiting_human 是否有人工审批积压。",
        "# TYPE platoon_supervisor_awaiting_human gauge",
        f"platoon_supervisor_awaiting_human {1 if supervisor.get('state') == 'awaiting_human' else 0}",
    ]
    alerts = payload["alerts"]
    lines += [
        "# HELP platoon_alerts_firing 当前触发的内置告警数量。",
        "# TYPE platoon_alerts_firing gauge",
        f"platoon_alerts_firing {alerts['firing']}",
        "# HELP platoon_alert_firing 单条内置告警是否触发（1 触发，0 正常）。",
        "# TYPE platoon_alert_firing gauge",
        "# HELP platoon_alert_value 单条内置告警的当前值。",
        "# TYPE platoon_alert_value gauge",
        "# HELP platoon_alert_threshold 单条内置告警命中的阈值；未触发时为警告阈值。",
        "# TYPE platoon_alert_threshold gauge",
        "# HELP platoon_alert_warning_threshold 单条内置告警的警告阈值。",
        "# TYPE platoon_alert_warning_threshold gauge",
        "# HELP platoon_alert_critical_threshold 单条内置告警的严重阈值。",
        "# TYPE platoon_alert_critical_threshold gauge",
    ]
    for item in alerts["items"]:
        name = _metric_label(item["name"])
        lines.append(f'platoon_alert_firing{{alert="{name}"}} {1 if item["status"] == "firing" else 0}')
        lines.append(f'platoon_alert_value{{alert="{name}"}} {item["value"]}')
        lines.append(f'platoon_alert_threshold{{alert="{name}"}} {item["threshold"]}')
        lines.append(f'platoon_alert_warning_threshold{{alert="{name}"}} {item["warning_threshold"]}')
        lines.append(f'platoon_alert_critical_threshold{{alert="{name}"}} {item["critical_threshold"]}')
    return "\n".join(lines) + "\n"


def render_dashboard_page(payload: dict[str, Any], approvals: list[dict[str, Any]]) -> str:
    tasks = payload["tasks"]
    agents = payload["agents"]
    budget = payload["budget"]
    alerts = payload["alerts"]
    utilization = float(budget["utilization"])
    firing_alerts = [item for item in alerts["items"] if item["status"] == "firing"]
    if firing_alerts:
        alert_rows = "".join(
            "<tr>"
            f"<td>{html.escape(str(item['name']))}</td>"
            f"<td>{'严重' if item['severity'] == 'critical' else '警告'}</td>"
            f"<td>{item['value']}</td>"
            f"<td>{item['warning_threshold']:g} / {item['critical_threshold']:g}</td>"
            f"<td>{html.escape(str(item['summary']))}</td>"
            f'<td><a href="{html.escape(str(item["runbook"]))}">排查</a></td>'
            "</tr>"
            for item in firing_alerts
        )
    else:
        alert_rows = '<tr><td colspan="6">当前没有触发告警</td></tr>'
    state_rows = (
        "".join(
            f"<tr><td>{html.escape(str(state))}</td><td>{count}</td></tr>"
            for state, count in tasks["by_state"].items()
        )
        or '<tr><td colspan="2">还没有任务</td></tr>'
    )
    if approvals:
        approval_rows = "".join(
            "<tr>"
            f"<td>{html.escape(str(item.get('id', '')))}</td>"
            f"<td>{html.escape(str(item.get('state', '')))}</td>"
            f"<td>{int(item.get('rejections', 0) or 0)}</td>"
            f"<td>{html.escape(str(item.get('reason', '')))}</td>"
            f"<td><code>platoon takeover {html.escape(str(item.get('id', '')))} "
            "continue|deliver|cancel</code></td>"
            "</tr>"
            for item in approvals
        )
    else:
        approval_rows = '<tr><td colspan="5">当前没有等待人工审批的任务</td></tr>'
    agent_rows = (
        "".join(
            f"<tr><td>{html.escape(str(state))}</td><td>{count}</td></tr>"
            for state, count in agents["by_state"].items()
        )
        or '<tr><td colspan="2">还没有角色</td></tr>'
    )
    supervisor_state = html.escape(str(payload["supervisor"].get("state")))
    supervisor_task = payload["supervisor"].get("task")
    supervisor_hint = f" · 任务 {html.escape(str(supervisor_task))}" if supervisor_task else ""
    body = f"""
<header>
  <p class="eyebrow">Platoon · 发布后监控</p>
  <h1>{html.escape(str(payload["org"]))}</h1>
  <p class="sub">版本 {html.escape(str(payload["version"]))} · 已运行 {float(payload["uptime_seconds"]):.1f}s
  · <a href="/metrics">JSON 指标</a> · <a href="/metrics?format=prometheus">Prometheus</a></p>
</header>
<section class="cards">
  <div class="metric"><span>任务总数</span><strong>{tasks["total"]}</strong></div>
  <div class="metric"><span>待审批</span><strong>{len(approvals)}</strong></div>
  <div class="metric"><span>活跃角色</span><strong>{agents["by_state"].get("active", 0)}</strong></div>
  <div class="metric"><span>预算利用率</span><strong>{utilization:.0%}</strong></div>
</section>
<section>
  <h2>告警</h2>
  <table><thead><tr><th>告警</th><th>级别</th><th>当前值</th>
  <th>警告 / 严重</th><th>摘要</th><th>排查</th></tr></thead>
  <tbody>{alert_rows}</tbody></table>
</section>
<section>
  <h2>任务状态</h2>
  <table><thead><tr><th>状态</th><th>数量</th></tr></thead><tbody>{state_rows}</tbody></table>
</section>
<section>
  <h2>待审批</h2>
  <table><thead><tr><th>任务</th><th>状态</th><th>打回</th><th>原因</th><th>下一步</th></tr></thead>
  <tbody>{approval_rows}</tbody></table>
</section>
<section class="split">
  <div>
    <h2>预算与用量</h2>
    <table><tbody>
      <tr><td>已用 / 上限</td><td>{budget["used"]} / {budget["limit"]}</td></tr>
      <tr><td>剩余</td><td>{budget["remaining"]}</td></tr>
      <tr><td>利用率</td><td>{utilization:.1%}</td></tr>
      <tr><td>模型调用</td><td>{budget["model_calls"]}</td></tr>
      <tr><td>模型成本</td><td>{budget["model_cost"]}</td></tr>
      <tr><td>显式 spend</td><td>{budget["spend"]}</td></tr>
    </tbody></table>
  </div>
  <div>
    <h2>角色状态</h2>
    <table><tbody>{agent_rows}</tbody></table>
    <p class="hint">监督状态：{supervisor_state}{supervisor_hint}</p>
  </div>
</section>
<footer>页面每 30 秒自动刷新。指标含义、告警线与排查入口见 <code>docs/OPS.md</code>。</footer>
"""
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="30">
<title>{html.escape(str(payload["org"]))} · 监控 · Platoon</title>
<style>
:root {{ color-scheme: light dark; }}
body {{ margin: 0; padding: 2rem 1rem; font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
  background: #f5f6f8; color: #1f2933; }}
main {{ width: min(96vw, 72rem); margin: 0 auto; }}
header {{ margin-bottom: 1.5rem; }}
.eyebrow {{ margin: 0 0 .3rem; color: #52606d; font-size: .8rem; letter-spacing: .08em;
  text-transform: uppercase; }}
h1 {{ margin: 0 0 .35rem; font-size: 2rem; }}
h2 {{ margin: 0 0 .75rem; font-size: 1.1rem; }}
.sub, .hint {{ margin: 0; color: #52606d; font-size: .9rem; line-height: 1.5; }}
a {{ color: #0f62fe; }}
.cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(11rem, 1fr));
  gap: 1rem; margin-bottom: 1.5rem; }}
.metric, section {{ background: #fff; border-radius: .8rem; padding: 1rem 1.2rem;
  box-shadow: 0 6px 24px rgb(15 23 42 / 8%); }}
.metric span {{ display: block; color: #52606d; font-size: .85rem; }}
.metric strong {{ font-size: 1.8rem; }}
section {{ margin-bottom: 1.25rem; }}
.split {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(18rem, 1fr)); gap: 1rem;
  background: transparent; box-shadow: none; padding: 0; }}
.split > div {{ background: #fff; border-radius: .8rem; padding: 1rem 1.2rem;
  box-shadow: 0 6px 24px rgb(15 23 42 / 8%); }}
table {{ width: 100%; border-collapse: collapse; font-size: .92rem; }}
th, td {{ padding: .45rem .5rem; border-bottom: 1px solid #e4e7eb; text-align: left;
  vertical-align: top; }}
th {{ color: #52606d; font-weight: 600; }}
footer {{ margin-top: 1.5rem; color: #52606d; font-size: .85rem; }}
@media (prefers-color-scheme: dark) {{
  body {{ background: #111827; color: #f3f4f6; }}
  .metric, section, .split > div {{ background: #1f2937; box-shadow: none; }}
  th, td {{ border-color: #374151; }}
  th, .sub, .hint, footer, .eyebrow, .metric span {{ color: #9ca3af; }}
  a {{ color: #60a5fa; }}
}}
</style>
</head>
<body><main>{body}</main></body>
</html>
"""
