# 发布后监控指标（OPS）

本文面向 Platoon v1.2.1 及之后的运维与值班同学，说明**发布后应该看什么、从哪里取数、
什么情况需要告警、出了问题先查哪里**。目标是用 HTTP 指标 API、内置监控面板、录制、审计
日志、tracekit 事件与性能基准搭出最小可观测面，不要求额外部署时序数据库。

> `platoon serve` 现在提供 `GET /metrics`（JSON 或 Prometheus 文本）与 `GET /dashboard`
> （浏览器可读的监控页）。两者都需要与其它接口相同的 Bearer 令牌；未配置令牌的本地
> 环境可直接访问。指标语义、告警线与已知边界见下文。

## 1. 数据源

| 数据源 | 获取方式 | 建议频率 | 主要用途 |
| --- | --- | --- | --- |
| 健康检查 | `GET /health` | 15s | 进程存活、版本、组织名与角色列表；无需令牌 |
| 标准 liveness | `GET /healthz` | 15s | I2 标准 `{ok,status,uptime,version}`；无需令牌 |
| 版本 | `GET /version` | 按需 | I2 统一版本端点 `{version}`；无需令牌 |
| 监控指标 | `GET /metrics` | 30s | 任务状态计数、审批积压、角色状态、预算、监督状态、内置告警与 HTTP 请求/错误/p99 |
| Prometheus 文本 | `GET /metrics?format=prometheus` | 30s | 直接交给 Prometheus 抓取或写入 textfile collector |
| 监控面板 | `GET /dashboard` | 人工查看 | 浏览器中的任务、审批、预算、告警与角色概览；30s 自动刷新 |
| 待审批任务 | `GET /approvals` | 30s | 审批积压明细、打回次数与原因 |
| 预算用量 | `GET /usage`、`GET /budget` | 60s | 预算消耗、模型调用、成本、利用率 |
| 任务提交 / 重派 | `POST /tasks`、`/webhook`、`POST /api/redispatch` | 按需 | 下发任务或把驾驶舱/巡检异常重派为组织任务；返回 `202` 与任务快照 |
| 单任务快照 | `GET /tasks/<id>` | 提交后按需 | 终态、结果、失败原因、`awaiting_human` 时的 `approval` |
| 成员名册 | `GET /members` | 5m | 成员数、角色分布、邀请状态 |
| 审计日志 | `<record-dir>/members.audit.jsonl` | 持续 tail | 接管、邀请、角色变更、拒绝与时间线 |
| 录制文件 | `--export` / `--record-dir` 下的 JSON | 按运行 | 任务事件、模型调用、人类操作；离线统计回放成功率 |
| tracekit 事件 | `PLATOON_TRACE_DIR` 下的 NDJSON | 持续 | 阶段耗时、派工/交付/验收、`platoon.redispatch` 重派、生命周期 |
| 性能基准 | `python -m tests.bench --json`、`tools/bench.py --json` | 每周 / 每次发布 | 中位数与 p95 趋势、回归门禁 |
| trace 尾部 | `GET /api/trace/tail?lines=200` | 看板按需 | I2/I3 标准 NDJSON 尾部；未开启 trace 时为空文本，配置令牌后需 Bearer |

最小采集只需要 `curl` 或任意 HTTP 客户端。Prometheus 可直接抓取
`/metrics?format=prometheus`；如果只能写 textfile，也建议用该端点生成 `platoon.prom`，
而不是在采集器里重复计算任务计数。

## 2. 指标定义

### 2.1 可用性与错误

| 指标 | 定义 | 来源 | 初始告警线 |
| --- | --- | --- | --- |
| `platoon_up` | `/metrics` 抓取成功为 1，否则 0 | `/metrics` | 连续 3 次为 0（P1） |
| `platoon_requests_total` | HTTP 请求总数（含当前 `/metrics` 抓取） | `/metrics` 的 `requests_total` | 突增时对照流量与限流 |
| `platoon_errors_total` | 返回 4xx/5xx 的 HTTP 请求数 | `/metrics` 的 `errors_total` | 5xx > 0 持续 5m（P1）；4xx 按错误码排查 |
| `platoon_latency_ms_p99` | 最近 10000 次已完成请求的 p99 延迟（毫秒） | `/metrics` 的 `latency_ms_p99` | 同机基线突变时查慢请求 |
| `platoon_http_errors_total{code}` | 按错误码累计 400/401/404/405/429/500 | 服务响应或访问日志 | 5xx > 0 持续 5m（P1） |
| `platoon_http_error_ratio` | 非 2xx 请求 / 总请求 | 访问日志 | > 5% 持续 10m（P2） |
| `platoon_rate_limited_total` | 429 次数 | `/tasks`、`/webhook`、`/api/redispatch` 响应 | 占提交量 > 10% 持续 10m（P2） |

`/health` 返回示例：

```json
{"ok": true, "version": "1.2.0", "org": "demo", "roles": ["pm", "dev"]}
```

### 2.2 审批积压

| 指标 | 定义 | 来源 |
| --- | --- | --- |
| `platoon_approval_backlog` | `GET /metrics` 的 `approvals.pending` | `/metrics` |
| `platoon_approval_oldest_age_seconds` | 当前时间 - 该任务首次出现在列表中的时间 | 监控侧维护 `first_seen` |
| `platoon_approval_rejections` | `GET /metrics` 的 `approvals.rejections` | `/metrics` |
| `platoon_approval_decisions_total{decision,outcome}` | continue/deliver/cancel 的次数与结果 | 审计日志 `action=takeover` |

`GET /approvals` 每项带 `id`、`state`、`rejections`、`reason` 与 `actions`：

```json
{
  "org": "demo",
  "total": 1,
  "approvals": [
    {
      "id": "t2",
      "state": "awaiting_human",
      "rejections": 3,
      "reason": "连续打回 3 次（上限 3），最近一次：缺少错误处理",
      "actions": [
        {"decision": "continue", "requires_payload": true},
        {"decision": "deliver", "requires_payload": true},
        {"decision": "cancel", "requires_payload": false}
      ]
    }
  ]
}
```

任务快照没有 `created_at`，因此“最老等待时长”需要监控侧记录首次看到的时间；进程重启后
从第一次重新看到开始计时，并在仪表盘上标注这是下界。

### 2.3 预算与模型成本

`GET /usage`（或 `/budget`）返回总账；`?agent=pm` 返回单个角色：

```json
{
  "org": "demo",
  "used": 120,
  "limit": 1000,
  "remaining": 880,
  "model_calls": 12,
  "model_cost": 0.42,
  "spend": 0.42,
  "utilization": 0.12
}
```

| 指标 | 定义 | 告警线 |
| --- | --- | --- |
| `platoon_budget_used` / `limit` | 总已用与总上限 | 利用率 > 0.9（P2），达到 1.0（P1） |
| `platoon_budget_utilization` | `used / limit` | 连续 3 个采集点上升过快时查模型调用量 |
| `platoon_model_calls_total` | `model_calls` | 与任务量同比异常升高时查打回/重试 |
| `platoon_model_cost` / `spend` | 模型成本与总支出 | 超过组织日预算（P2） |

### 2.4 任务成功与回放

`GET /metrics` 直接给出进程内任务表的聚合，不再需要从录制重算：

- `platoon_tasks_total{state}` / `tasks.by_state`：按状态统计的全部任务；
- `platoon_tasks_terminal_total{state}` / `tasks.terminal`：`succeeded` / `failed` / `cancelled`
  终态计数；
- `platoon_tasks_non_terminal`：尚未进入终态的任务数；
- `platoon_task_failure_ratio`：`failed` / 全部终态。

回放相关指标仍来自 CLI 与录制，因为回放可能发生在另一个进程或离线环境：

- `platoon_replay_total`：`platoon replay` 次数；
- `platoon_replay_diverged_total`：退出码 2 且错误码为 `replay_diverged` 的次数；
- `platoon_invalid_recording_total`：错误码为 `invalid_recording` 的次数。

初始告警线：失败率 > 20% 持续 30m（P2）；出现任意 `replay_diverged`（P1，说明同一录制
无法确定性复现，必须先保留录制与版本信息）。

### 2.5 性能

性能指标不是在线请求延迟，而是同机基线：

| 指标 | 场景 | P64 参考中位 | 门禁 |
| --- | --- | ---: | --- |
| `platoon_benchmark_median_ms{scenario="task-direct"}` | 人类 → worker 直接交付 | 0.190ms | 阈值 3ms |
| `platoon_benchmark_median_ms{scenario="task-pm"}` | PM 委派 → 验收 → 回交 | 0.364ms | 阈值 4ms |
| `platoon_benchmark_median_ms{scenario="task-throughput"}` | 500 条 × 5 轮单任务 | 0.276ms（约 3626 tasks/s） | 阈值 3ms |
| `platoon_benchmark_median_ms{scenario="launch",roles="1"}` | 单角色启动 | 1.90ms | 阈值 30ms |
| `platoon_benchmark_median_ms{scenario="cli-cold-start"}` | `python -m platoon --version` | 30.6ms | 阈值 300ms |

默认 `pytest` 会执行 `tests/bench/test_bench_thresholds.py`，超过阈值直接失败；精确的
10%～25% 回归用 `tools/bench_gate.py` 在同机交替采样后判断。完整数字见
[benchmarks.md](benchmarks.md) 第 11 节。

### 2.6 内置告警判定

`GET /metrics` 的 `alerts` 字段与 `/dashboard` 的“告警”区块使用同一份固定阈值，给出
**瞬时判定**；Prometheus 文本输出对应的 `platoon_alerts_firing`、`platoon_alert_firing`、
`platoon_alert_value`、`platoon_alert_threshold`、`platoon_alert_warning_threshold` 与
`platoon_alert_critical_threshold`。持续时长、抑制、通知与升级由外部
Prometheus / Alertmanager 负责，Platoon 不内置告警引擎。

| 告警 | 当前值来源 | 警告 | 严重 | 说明 |
| --- | --- | ---: | ---: | --- |
| `approval_backlog` | `approvals.pending` | ≥ 1 | ≥ 5 | 有人等待接管；先看 `GET /approvals` 的 `reason` 与 `rejections` |
| `budget_utilization` | `budget.utilization` | ≥ 0.9 | ≥ 1.0 | 预算接近或达到上限；确认单价、重试与打回 |
| `task_failure_ratio` | 终态任务 `failed` / 全部终态 | ≥ 0.2 | ≥ 0.5 | 终态样本少于 5 个时只展示比例，不升级为告警 |

每条告警在 JSON 中同时给出 `warning_threshold` 与 `critical_threshold`；`threshold` 表示
本次判定命中的那一级阈值，未触发时与警告阈值相同。Prometheus 文本用
`platoon_alert_warning_threshold` 与 `platoon_alert_critical_threshold` 分别暴露两级阈值，
面板的“警告 / 严重”列同时展示两者。

<a id="approval-backlog"></a>
**审批积压（`approval_backlog`）**：`value` 是待审批任务数，与 `/approvals` 的 `total`
一致。触发后先按 `reason`、`rejections` 与 `actions` 分派 owner/admin 接管；接管完成或
任务取消后，下一次抓取自动恢复为正常。积压为 0 时 `threshold` 仍返回警告阈值 1，便于
面板展示固定阈值。

<a id="budget-utilization"></a>
**预算利用率（`budget_utilization`）**：`value` 是 `used / limit`，不是 `spend` 单项。
警告与严重阈值分别是 90% 和 100%；达到 100% 后新任务可能以 `budget_exhausted` 失败。
处理顺序是暂停新任务、核对模型单价与重试、再决定提高预算或收敛任务范围。

<a id="task-failure-ratio"></a>
**任务失败率（`task_failure_ratio`）**：只看已进入 `failed` / `succeeded` / `cancelled`
的终态任务，`cancelled` 计入分母但不计入失败。为避免 1 个失败任务就把比例放大到 100%，
终态样本少于 5 个时保持 `ok`，摘要会说明样本不足；样本足够后按 20% / 50% 分级。人工取消
的失败（父任务因取消而失败）仍需结合审计与录制判断，不能只凭该比例归因。

告警摘要只包含计数、比例、阈值与排查入口，不包含任务目标、交付物、审批详细原因或模型
上下文。若组织需要更保守或更宽松的阈值，请在 Prometheus / 采集侧覆盖对应表达式，并把
调整理由写进自己的 runbook；`/metrics` 不接受查询参数调整阈值。

## 3. 采集示例

### 3.1 curl

```bash
export PLATOON_BASE=http://127.0.0.1:8080
export PLATOON_API_TOKEN=change-me

curl -fsS "$PLATOON_BASE/health"
curl -fsS -H "Authorization: Bearer $PLATOON_API_TOKEN" "$PLATOON_BASE/metrics"
curl -fsS -H "Authorization: Bearer $PLATOON_API_TOKEN" \
  "$PLATOON_BASE/metrics?format=prometheus"
curl -fsS -H "Authorization: Bearer $PLATOON_API_TOKEN" "$PLATOON_BASE/approvals"
curl -fsS -H "Authorization: Bearer $PLATOON_API_TOKEN" "$PLATOON_BASE/usage"
curl -fsS -H "Authorization: Bearer $PLATOON_API_TOKEN" "$PLATOON_BASE/members?limit=1"
```

浏览器监控页需要同样的 Bearer 令牌：未配置令牌时直接打开
`http://127.0.0.1:8080/dashboard`；配置令牌后建议放在反向代理后由代理注入
`Authorization`，不要把令牌放进 URL。`curl -f` 在 4xx/5xx 时返回非零，适合直接作为
健康检查；需要区分错误码时读取响应体的 `error` 字段。

### 3.2 最小 Python 采集器

下面的脚本只依赖标准库，直接读取 `/metrics`，输出一行 JSON，可接到任意日志/指标系统：

```python
# scrape_platoon.py
import json
import os
import time
from urllib.request import Request, urlopen

BASE = os.environ["PLATOON_BASE"]
TOKEN = os.environ["PLATOON_API_TOKEN"]
HEADERS = {"Authorization": f"Bearer {TOKEN}"}

started = time.time()
try:
    request = Request(BASE + "/metrics", headers=HEADERS)
    with urlopen(request, timeout=5) as response:
        metrics = json.load(response)
    metrics["scrape_duration_ms"] = round((time.time() - started) * 1000, 2)
except Exception as exc:  # 网络/鉴权/解析失败都算不可用
    metrics = {"up": 0, "error": str(exc)}

print(json.dumps(metrics, ensure_ascii=False))
```

建议用 systemd timer 或 cron 每 30s 执行一次。Prometheus 可以直接抓取
`/metrics?format=prometheus`，无需再写转换脚本。

## 4. 告警建议

| 级别 | 条件 | 首要动作 |
| --- | --- | --- |
| P1 | `platoon_up` 连续 3 次为 0 | 检查进程、端口、令牌与 `record-dir` 磁盘；重启后先 `platoon replay` 抽检 |
| P1 | `platoon_alerts_firing` 中存在严重告警（审批积压 ≥ 5、预算利用率 ≥ 1.0、失败率 ≥ 50%） | 按 `runbook` 进入对应小节；先保留录制与审计，再处理 |
| P1 | 出现任意 `internal_error`（500） | 查服务端 traceback 与请求路径；保留录制和审计 |
| P1 | 出现任意 `replay_diverged` | 保留录制、版本、组织声明；不要覆盖原录制，按 `invalid_recording` / 分叉指引排查 |
| P1 | 预算利用率达到 1.0 | 暂停新任务，确认是单价、重试还是打回导致 |
| P2 | 审批积压达到警告线，或最老等待 > 30m | 查 `reason` 与 `rejections`，通知 owner/admin 接管 |
| P2 | 5xx 比例 > 1% / 非 2xx 比例 > 5% | 按错误码分组；401 查令牌轮换，429 查限流配置 |
| P2 | 任务失败率达到警告线并持续 30m | 查 `failure_reason`、模型调用与工具错误 |
| P2 | 内置告警状态从 warning 升级为 critical | 复核样本量、预算与审批，必要时暂停新任务 |
| P2 | 阈值测试或基准门禁失败 | 先复跑同机基线，确认不是负载；再看中位数倍数 |
| P3 | CLI 冷启动 > 300ms 或单场景超过阈值 2× | 检查是否新增顶层重依赖，按 benchmarks 第 9 节定位 |

告警线是起点，不是 SLA。请按组织的任务量、审批人工作时间和预算规模调整；调整后把
阈值与理由写回本文或组织自己的 runbook。

## 5. 仪表盘布局

建议四行：

内置 `GET /dashboard` 已提供下面四块的最小版本：可用性、审批、预算、告警与任务/角色概览，
并每 30 秒自动刷新。外部 Prometheus/Grafana 可以在此基础上做趋势与历史对比：

1. **可用性**：`platoon_up`、5xx/429 比例、最近一次成功采集时间；
2. **审批**：积压数量、最老等待时长、按 `reason` 的打回次数 Top 5；
3. **预算**：used/limit、利用率、模型调用与成本趋势；
4. **告警与性能**：当前触发的内置告警、`task-direct`、`task-pm`、`task-throughput`、
   `launch`、`cli-cold-start` 的中位数与 p95，叠加 P64 观察线和阈值线。

任务成功率与回放指标可以放在第二块或单独一块；它们来自录制/日志，刷新频率可以低于
HTTP 指标。

## 6. 日志与追踪

- `platoon serve` 通过 `platoon.httpapi` logger 输出访问日志；邀请 URL 中的 token 会被替换为
  `<redacted>`，不会写进日志。
- `--json` 启动时先输出一行 `{"event": "listening", "url": ...}`，可用于进程管理器的就绪探针。
- 未捕获异常只在服务端记录 traceback，HTTP 响应固定为
  `{"error": "internal_error", ...}`，不泄露内部细节。
- 设置 `PLATOON_TRACE_DIR` 后，tracekit 事件包含 `pipeline.stage.start/end`、`task.dispatch`、
  `task.deliver`、`acceptance.result`、`lifecycle.start/stop`，按 trace id 串联。
  查询示例：

```bash
export PLATOON_TRACE_DIR=/var/log/tracekit/platoon
tracekit stats --dir "$PLATOON_TRACE_DIR" --by event --top 20
tracekit query --dir "$PLATOON_TRACE_DIR" --event 'acceptance.result' --kv 'result=rejected'
tracekit tail --dir "$PLATOON_TRACE_DIR" --level warn --json
```

- 审计日志 `members.audit.jsonl` 每行包含 `seq`、`at`、`actor`、`action`、`target`、`outcome`，
  需要时带 `detail`；适合做成员变更与接管审计，不建议作为高频指标的唯一来源。

## 7. 发布后检查清单

| 时间窗 | 检查 |
| --- | --- |
| 发布后 0–1h | `/health`、`/metrics`、`/dashboard`、错误码分布、审批积压、预算利用率；跑一次 `run → replay` smoke |
| 1–24h | 任务失败率、429、审计写入、磁盘余量；抽查 1 份录制能否回放 |
| 7d | 3×5 基准刷新、阈值测试、令牌轮换、审计/录制保留策略 |

发布回放与验收流程见 [RELEASE.md](RELEASE.md)，滚动升级见
[ROLLING-UPGRADE.md](ROLLING-UPGRADE.md)，HTTP 端点与错误语义见
[USER-GUIDE.md](USER-GUIDE.md) 8.2。

## 8. 已知边界

- 内置指标是**进程内快照**，不持久化历史；内置告警只是固定阈值的瞬时判定，没有告警引擎、
  持续时长、抑制或通知。趋势与历史对比仍需外部采集器或 Prometheus。
- `/metrics` 提供任务状态计数与审批积压，但 HTTP 仍没有任务列表接口；逐任务详情请用
  `GET /tasks/<id>` 与 `GET /approvals`，离线统计可继续使用录制、审计或 tracekit。
- 任务快照没有创建时间，审批等待时长是监控侧首次观察到的时间下界。
- `/healthz`、`/health` 与 `/version` 无需令牌；`/metrics`、`/api/trace/tail`、`/api/redispatch`
  与 `/dashboard` 和其它业务接口一样受 Bearer 令牌保护；浏览器不会自动带令牌，
  生产环境请通过反向代理注入 `Authorization`，不要把令牌放进 URL 或页面参数。
- 服务默认只监听 `127.0.0.1`，不内置 TLS；对外暴露时请放在反向代理后并启用令牌。
- 组织状态与任务表在进程内，崩溃后从 `record-dir` 恢复；重启窗口内的指标需要按不可用处理。
- 阈值与基线来自同一台共享开发机，跨机器只用于拦截数量级异常；更严格的 SLA 需要固定
  runner 与更长采样。
