# P64 验收：审批 HTTP 回归与发布后监控

- 分支：`p64-monitor-metrics`
- 基线：`origin/main@c22f7d9`（P62 / P63 / P64-par / P65 / P66 / P67 已合入）
- 日期：2026-12-14
- 范围：审批 HTTP 错误语义回归、内置监控指标 API 与面板、`docs/OPS.md`、3×5 基准刷新

## 1. 背景与目标

P60 补齐了审批查询 / 接管端点与统一错误信封，但回归用例只覆盖了主路径和少量错误；
P62 / P63 合入后，`tests/bench/test_bench_thresholds.py` 还丢失了 `import os`，导致全量
测试出现 20 个 fixture setup error。本轮先把默认测试恢复到全绿，再把审批 HTTP 闭环补成
可回归的契约，并为 v1.2.0 之后的运维提供一份可执行的监控指标说明。

四个交付物：

1. 审批 HTTP 闭环回归：覆盖鉴权、非法请求体、非法 `decision`、未知 / 非待审批 / 终态任务、
   取消后的审批清空、deliver 标量 payload，以及未实现方法的 JSON 405。
2. 内置监控 API 与面板：`Org.metrics()`、`GET /metrics`（JSON / Prometheus）与
   `GET /dashboard`（HTML，30 秒刷新），对应 F-COMM-005。
3. `docs/OPS.md`：数据源、指标定义、采集脚本、告警分级、仪表盘、日志 / 追踪与发布后检查清单。
4. `docs/benchmarks.md` 第 11 节：按 P61 相同的 3 轮 × 5 样本刷新基准并与 P61 对比。

## 2. 前置修复

`tests/bench/test_bench_thresholds.py` 在合入后引用 `os.environ` 但缺少 `import os`。
恢复导入后：

```text
$ python -m pytest tests/bench/test_bench_thresholds.py -q
27 passed
```

该修复不改变阈值配置，只恢复默认 `pytest` 对 19 个性能场景的门禁。

## 3. 审批 HTTP 回归

`tests/cli/test_http_api.py` 在 rebase 后由 `18 passed` 增至 `20 passed`（P64 阶段累计从
`10` 增至 `20`），新增用例：

| 用例 | 断言 |
| --- | --- |
| 空审批列表 | `GET /approvals` 返回 `{"org", "total": 0, "approvals": []}` |
| 审批路径鉴权 | 无令牌 / 错误令牌返回 `401 unauthorized`，`WWW-Authenticate: Bearer` |
| 非法请求体 | 空体、截断 JSON、JSON 数组、缺失 / 非字符串 / 大小写错误的 `decision` 均为 `400 invalid_request` |
| 未实现方法 | `PUT /approvals`、`PATCH /approvals/<id>/takeover` 返回 JSON `405 method_not_allowed` 与正确 `Allow`；`DELETE` 未鉴权先返回 `401`，未知路由返回 `404` |
| deliver 标量 | `payload: 42` 包装为 `{"value": 42}`，任务进入 `succeeded`，快照不再带 `approval` |
| cancel | 任务进入 `cancelled`，`GET /approvals` 总数归零 |
| 终态重复接管 | 已完成任务再次接管返回 `400 task_already_ended` |

实现侧只补了方法分派：`do_PUT` / `do_PATCH` / `do_DELETE` / `do_OPTIONS` 统一走
`_unsupported_method()`，按“鉴权 → 接管路由 → 已知路由 → 404”的顺序返回稳定 JSON 错误，
不再落到 `BaseHTTPRequestHandler` 默认的 501 HTML。既有业务语义、状态机与错误码未改。

命令与结果：

```text
$ python -m pytest tests/cli/test_http_api.py -q
20 passed in 2.00s
```

## 4. 监控 API 与面板

在 F-COMM-005 下新增 2 条 HTTP 契约测试与 2 条真实安装后的产品旅程：

| 用例 | 断言 |
| --- | --- |
| `test_F_COMM_005_metrics_and_dashboard_are_user_visible` | `/metrics` 返回任务、审批、角色、预算与监督快照；Prometheus 文本包含 `platoon_up` / `platoon_info` / `platoon_agents_state`；`/dashboard` 返回 HTML；非法 `format` 为 `400 invalid_request`；`POST /metrics` 为 `405 method_not_allowed` 且 `Allow: GET`；未鉴权为 `401 unauthorized` |
| `test_F_COMM_005_approval_backlog_flows_into_metrics_and_dashboard` | 子任务进入审批后，指标中的 `awaiting_human`、审批积压、打回次数与任务 ID 和 `/approvals` 一致；面板显示最近一次打回原因；接管取消后积压归零、任务计入 `cancelled`，面板显示空审批态 |
| `test_http_monitoring_dashboard_journey` | 真实安装后的 `platoon serve` 完成一次任务，`/metrics`、Prometheus 文本与 `/dashboard` 对任务终态、预算与监督状态给出一致结果 |
| `test_http_approval_monitoring_journey` | 真实安装后的审批积压链路：指标与面板出现待审批任务，接管取消后指标归零并记录终态 |

实现侧新增 `Org.metrics()` 与三个只读端点：

- `GET /metrics`：默认 JSON，外层带 `ok` / `up` / `org` / `version` / `uptime_seconds`；
- `GET /metrics?format=prometheus`：输出 Prometheus 文本，标签值转义反斜杠、换行与双引号；
- `GET /dashboard`：HTML 监控页，所有动态内容经过 HTML 转义，每 30 秒自动刷新。

指标只包含计数与摘要，不返回任务目标、交付物或模型上下文。`/metrics` 与 `/dashboard`
和任务接口共享 Bearer 鉴权；非 GET 方法按既有分派返回带 `Allow` 的 JSON 405。

## 5. 监控文档

新增 [`docs/OPS.md`](../OPS.md)，说明内置指标 API / 面板与外部采集的边界，并给出：

- 数据源与建议采集频率：`/health`、`/approvals`、`/usage`、`/tasks/<id>`、`/members`、
  审计日志、录制、tracekit NDJSON、基准命令；
- 指标定义：可用性 / 错误、审批积压与打回、预算与模型成本、任务终态与回放、性能；
- 最小 Python 采集器与 curl 示例；
- P1 / P2 / P3 告警线、仪表盘四行布局、日志脱敏与 tracekit 查询示例；
- 发布后 0–1h / 1–24h / 7d 检查清单；
- 已知边界：无任务列表、任务快照无 `created_at`、进程内状态、默认仅监听回环地址等。

文档入口已加入 README 文档列表与用户指南“发布与运维”能力说明，避免监控说明只存在于
验收记录中。

## 6. 基准刷新

在 `d9e126d` 上按 P61 相同方法执行 3 轮 × 每场景 5 样本，完整数字见
[`docs/benchmarks.md`](../benchmarks.md) 第 11 节。摘要：

| 场景 | P61 | P64 | 变化 |
| --- | ---: | ---: | ---: |
| launch roles=1 中位 | 2.203ms | 1.899ms | -13.8% |
| launch roles=8 中位 | 3.923ms | 3.441ms | -12.3% |
| task-direct 中位 | 0.227ms | 0.190ms | -16.3% |
| task-pm 中位 | 0.383ms | 0.364ms | -4.9% |
| task-throughput | 约 3667 tasks/s | 约 3626 tasks/s | -1.1% |
| cli-cold-start 中位 | 31.435ms | 30.585ms | -2.7% |

分层微基准全部落在 P61 的 ±6% 内（快照冷缓存 +5.3%，`scheduler-call` -5.2%）。
启动与任务链路的变快主要反映共享容器时段负载漂移，不作为新的性能承诺；本轮结论是
**未发现可复现回归**。

## 7. 验收命令

| 检查项 | 命令 | 结果 |
| --- | --- | --- |
| 审批 HTTP | `pytest tests/cli/test_http_api.py -q` | `20 passed` |
| 阈值门禁 | `pytest tests/bench/test_bench_thresholds.py -q` | `27 passed` |
| 全量测试 | `python -m pytest -q` | `718 passed, 4 skipped` |
| Lint | `ruff check .` | All checks passed |
| 格式 | `ruff format --check .` | 278 files already formatted |
| 类型 | `mypy` | Success: no issues found in 50 source files |
| 可追溯性 | `python tools/check_trace.py` | 功能点 86，MVP 51/51 |
| 文档一致性 | `python tools/check_docs.py --verify-count` | `718 passed / 4 skipped` |
| CLI 示例 | `python tools/check_cli_examples.py` | 17 个子命令，32 + 8 条示例通过 |
| 构建 | `python -m build` + `scripts/verify_artifact.py` | 见发布前复验 |

跳过项仍为 3 条 Windows / PowerShell 专用用例与 1 条 `platoon.api` 已存在的自检。

## 8. 结论与边界

- 审批 HTTP 的关键错误语义现在有回归保护，后续改路由或错误信封会先在测试中暴露。
- 监控指标有内置 JSON / Prometheus / HTML 三个视图，但都是进程内当前快照，不持久化历史；
  趋势、告警与跨重启对比仍需外部 Prometheus 或时序库。
- 指标只暴露计数与摘要；逐任务详情继续通过 `GET /tasks/<id>` 与 `GET /approvals` 获取。
- 基准刷新不修改代码热路径，数字用于同机趋势与数量级门禁，跨机器比较只作参考。
- 本轮不创建 tag、不直接修改 `main`；合入后由维护者按发布流程决定是否发版。
