# P66 验收：监控指标产品化与产品旅程回归

- 分支：`main-dev`
- 基线：`origin/main@d36f106`（P65 已合入，`678 passed, 4 skipped`）
- 日期：2026-12-14
- 范围：监控指标 API/UI、2 条产品旅程测试、文档与发布自检

## 1. 背景与目标

P64 把发布后应看的指标写进 `docs/OPS.md`，但指标仍需外部脚本从 `/health`、`/approvals`、
`/usage` 等端点换算，用户没有一个稳定的聚合视图。本轮把同一份数据产品化：

1. `Org.metrics()` 聚合任务、审批、角色、预算与监督状态；
2. `GET /metrics` 输出 JSON，`?format=prometheus` 输出 Prometheus 文本；
3. `GET /dashboard` 提供浏览器可读的 HTML 监控页；
4. 用真实安装后的产品旅程固定“健康运行监控”和“审批积压处置”两条链路。

## 2. 指标模型

`Org.metrics()` 只暴露计数与摘要，不返回任务目标、交付物或模型上下文：

```json
{
  "tasks": {
    "total": 2,
    "non_terminal": 1,
    "by_state": {"awaiting_human": 1, "succeeded": 1},
    "terminal": {"cancelled": 0, "failed": 0, "succeeded": 1},
    "failure_ratio": 0.0
  },
  "approvals": {"pending": 1, "rejections": 2, "task_ids": ["t2"]},
  "agents": {"total": 2, "by_state": {"active": 1, "standby": 1}},
  "budget": {
    "used": 0,
    "limit": 20000,
    "remaining": 20000,
    "model_calls": 0,
    "model_cost": 0.0,
    "spend": 0.0,
    "utilization": 0.0
  },
  "supervisor": {"state": "awaiting_human", "task": "t2"}
}
```

`GET /metrics` 在聚合结果外层增加 `ok`、`up`、`org`、`version` 与 `uptime_seconds`。
`GET /metrics?format=prometheus` 输出 `platoon_up`、`platoon_info`、`platoon_tasks_total`、
`platoon_tasks_terminal_total`、`platoon_approval_backlog`、`platoon_agents_state`、
`platoon_budget_*`、`platoon_supervisor_awaiting_human` 等指标。

## 3. API 与 UI 行为

| 请求 | 行为 |
| --- | --- |
| `GET /metrics` | JSON 指标；要求 Bearer 令牌（未配置令牌时本地开放） |
| `GET /metrics?format=prometheus` | `text/plain; version=0.0.4`；同名指标可直接抓取 |
| `GET /metrics?format=jsonx` | `400 invalid_request`，提示仅支持 json / prometheus |
| `POST /metrics` | `405 method_not_allowed`，`Allow: GET` |
| `GET /dashboard` | HTML 监控页：关键指标卡、任务状态、待审批、预算、角色与监督状态；30s 自动刷新 |

`/dashboard` 对所有动态内容做 HTML 转义；审批原因、任务 ID 与状态来自 `org.approvals()`，
不额外拼接未转义字符串。令牌模式下 `/metrics` 与 `/dashboard` 和其它接口一样要求
`Authorization: Bearer <token>` 或 `X-Platoon-Token`。

## 4. 产品旅程测试

在 `tests/acceptance/test_user_journey_pack.py` 新增 2 条，均通过真实 `install.sh` 安装后的
`platoon` 子进程执行，不 import 内部模块：

1. **健康运行监控**：安装 → `serve` → `POST /tasks` → 轮询任务成功 → 校验 `/metrics` 的
   任务/角色/预算/监督字段 → 校验 Prometheus 文本 → 校验 `/dashboard` 显示同一成功状态。
2. **审批积压处置**：安装 → `serve` → 下发会连续打回的任务 → 等待 `awaiting_human` →
   校验 `/metrics` 的积压、打回次数与任务 ID → 面板展示最近一次打回原因 → HTTP 接管
   `cancel` → 校验审批归零、`cancelled` 终态与面板空态。

另在 `tests/cli/test_http_api.py` 新增 1 条 HTTP 契约测试，覆盖无令牌 `401`、空指标结构、
Prometheus 文本、HTML 面板、非法 `format` 与 `POST /metrics` 的 `405`。

## 5. 验收命令

| 检查项 | 命令 | 结果 |
| --- | --- | --- |
| HTTP 契约 | `pytest tests/cli/test_http_api.py -q` | `18 passed` |
| 新旅程 | `pytest tests/acceptance/test_user_journey_pack.py -q -k "monitoring"` | `2 passed` |
| 全量测试 | `python -m pytest -q` | `683 passed, 4 skipped` |
| Lint | `ruff check .` | All checks passed |
| 格式 | `ruff format --check .` | 270 files already formatted |
| 类型 | `mypy` | Success: no issues found in 49 source files |
| 可追溯性 | `python tools/check_trace.py` | 功能点 84，MVP 50/50 |
| 文档一致性 | `python tools/check_docs.py --verify-count` | `683 passed / 4 skipped` |
| CLI 示例 | `python tools/check_cli_examples.py` | 15 个子命令，27 + 6 条示例通过 |
| 构建 | `python -m build` + `scripts/verify_artifact.py` | 见发布前复验 |

跳过项仍为 3 条 Windows / PowerShell 专用用例与 1 条 `platoon.api` 已存在的自检。

## 6. 结论与边界

- 监控指标现在有稳定的用户可见入口：JSON、Prometheus 文本和 HTML 面板共享同一份
  `Org.metrics()`，避免文档与实现再次漂移。
- 指标是进程内当前快照，不持久化历史，也不内置告警引擎；趋势、告警与历史对比仍需外部
  Prometheus / 时序库。
- 浏览器访问 `/dashboard` 仍需 Bearer 令牌；生产环境应由反向代理注入，不把令牌放进 URL。
- 本轮不改变任务状态机、审批语义、录制格式或错误码；不创建 tag，也不直接修改 `main`。
