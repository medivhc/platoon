# 集成注册表（Integration Epic I2 / I3 / I4）

本文件是 15 项目组合的正式服务注册表，由 platoon 仓库维护。nexus-ui 驾驶舱、
watchtower-go 巡检器与后续自动化工具只解析下方 Markdown 中 `yaml` 代码块里的
`services` 列表；其余文字仅供人阅读。端口为本仓统一分配的本地演示默认值，部署时
按实际环境覆盖，避免 15 个项目默认端口冲突。

```yaml
services:
  - name: platoon
    base_url: http://127.0.0.1:8080
    health: /healthz
    metrics: /metrics
    trace: /api/trace/tail

  - name: agent-runtime
    base_url: http://127.0.0.1:8081
    health: /healthz
    metrics: /metrics
    trace: /api/trace/tail

  - name: tracekit
    base_url: http://127.0.0.1:8082
    health: /healthz
    metrics: /metrics
    trace: /api/trace/tail

  - name: floweye
    base_url: http://127.0.0.1:8083
    health: /healthz
    metrics: /metrics
    trace: /api/trace/tail

  - name: watchtower-go
    base_url: http://127.0.0.1:8084
    health: /healthz
    metrics: /metrics
    trace: /api/trace/tail

  - name: nexus-ui
    base_url: http://127.0.0.1:8090
    health: /healthz
    metrics: /metrics
    trace: /api/trace/tail
```

## 字段约定

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `name` | 是 | 服务唯一名；重复时保留首次出现 |
| `base_url` | 是 | `http://` 或 `https://` 根地址，末尾 `/` 会被忽略 |
| `health` | 否 | liveness 路径，默认 `/healthz`；也可写绝对 URL |
| `metrics` | 否 | Prometheus 文本或 JSON 指标路径，默认 `/metrics` |
| `trace` | 否 | tracekit NDJSON/文本尾部路径，默认 `/api/trace/tail` |

## platoon 提供的标准接口（I2）

- `GET /healthz`：公开 liveness，返回
  `{"ok": true, "status": "ok", "uptime": <秒>, "version": "<版本>"}`。
- `GET /version`：公开版本端点，返回 `{"version": "<版本>"}`。
- `GET /metrics`：JSON 指标；同时提供 `requests_total`、`errors_total`、
  `latency_ms_p99`。`GET /metrics?format=prometheus` 输出对应
  `platoon_requests_total`、`platoon_errors_total`、`platoon_latency_ms_p99`。
- `GET /api/trace/tail?lines=200`：返回 `PLTN_TRACE_DIR` / `PLATOON_TRACE_DIR`
  或本次运行 trace 目录下最近的 tracekit NDJSON 行；未开启 trace 时返回
  `200 text/plain` 空响应。配置令牌后 `/metrics`、`/api/trace/tail` 与其它业务接口
  一样要求 Bearer 令牌。
- `POST /api/redispatch`（I3/I4 业务接口，令牌保护）：接收
  `{"work_package": "...", "reason"?: "...", "service"?: "...", "detail"?: "...", "to"?: "..."}`，
  `work_package` 必填且非空；省略 `to` 时交给组织根角色。成功创建组织任务并返回 `202`
  JSON（`ok`、`redispatched`、`work_package` / `reason` / `service` / `detail` / `to`、
  `task` 与任务快照），同时记录 `platoon.redispatch` trace 事件；`work_package` 缺失、空白
  或字段类型错误返回 `400 invalid_request`，未知 `to` 返回 `400 unknown_agent`，非 POST
  方法返回 `405 method_not_allowed` 与 `Allow: POST`。nexus-ui 的单包转发与 watchtower-go
  的巡检重派均可直接调用此入口。
- 运行期配置优先读 `PLTN_*`（如 `PLTN_API_TOKEN`、`PLTN_API_URL`、
  `PLTN_TRACE_DIR`），同时兼容历史 `PLATOON_*`；两者同时存在时 `PLTN_*` 生效。

## 使用

```bash
# nexus-ui 聚合看板
go run ./cmd/nexus-ui -registry /home/appen/repos/platoon/docs/integration-registry.md

# watchtower-go 巡检
go run ./cmd/watchtower -registry /home/appen/repos/platoon/docs/integration-registry.md

# G-INT 故障注入闭环排练（脚本生成含 platoon + floweye 的临时注册表）
python scripts/gint_rehearsal.py --contract-doubles
python scripts/gint_rehearsal.py \
  --watchtower /path/to/watchtower --nexus-ui /path/to/nexus-ui \
  --floweye /path/to/floweye --require-real

# I5 网络全家桶链路排练（真实 platoon + 八个合同替身，可切换故障跳）
python scripts/i5_netlink_rehearsal.py --contract-doubles
python scripts/i5_netlink_rehearsal.py --contract-doubles --fault-hop gopaste --json

# P88：同一排练调用真实 tun-cake 二进制执行 netlink check（校验注册表/指标/trace）
python scripts/i5_netlink_rehearsal.py --contract-doubles \
  --tun-cake /path/to/tun-cake --require-real

# P89：同一排练追加真实 certwarden / cake-control 独立边界探针（八跳仍为合同替身）
python scripts/i5_netlink_rehearsal.py --contract-doubles \
  --certwarden /path/to/warden-server --cake-control /path/to/cake-control

# P90：追加真实 fwdstack 数据面边界探针（校验 CLI/生命周期/tracekit，记录 HTTP 契约差异）
python scripts/i5_netlink_rehearsal.py --contract-doubles \
  --fwdstack /path/to/fwdstack

# P91：追加真实 tun-cake daemon / agent-runtime / agent-fleet 边界探针（八跳仍为合同替身）
python scripts/i5_netlink_rehearsal.py --contract-doubles \
  --tun-cake-probe /path/to/tun-cake \
  --agent-runtime /path/to/agent-runtime \
  --agent-fleet /path/to/agent-fleet

# P92：追加真实 tracekit CLI 闭环探针（stats/query/tail 隔离聚合 NDJSON，八跳仍为合同替身）
python scripts/i5_netlink_rehearsal.py --contract-doubles \
  --tracekit /path/to/tracekit

# P93：八跳故障注入矩阵（逐跳独立临时环境验证故障定位、重派、修复与修复重放）
python scripts/i5_fault_matrix.py --contract-doubles
python scripts/i5_fault_matrix.py --contract-doubles --json
python scripts/i5_fault_matrix.py --contract-doubles --hops certmesh,gopaste

# P94：八跳矩阵追加故障 trace 边界与主/修复重放/重派三类 trace 隔离校验
python scripts/i5_fault_matrix.py --contract-doubles \
  --tracekit /path/to/tracekit --report /tmp/opencode/p94-i5-trace-boundary.md --json
```

P89 的 certwarden / cake-control 探针使用隔离临时配置，只核对健康、就绪、认证、版本与
Prometheus 指标表面契约并记录接口差异；真实探针进程不替代八跳合同替身，报告与 JSON 摘要
会分别标记 `certwarden-probe` / `cake-control-probe` 为 `real_binary`。P90 的 fwdstack 探针
以隔离临时配置与无接口/无路由模式校验 `-version`、`-platform-info`、`-check-config`、
`-print-config`、`-run-for` 与 tracekit NDJSON，并记录其缺少 HTTP `/healthz`、`/metrics`、
`/version`、`/api/trace/tail` 的 I2 契约差异，标记 `fwdstack-probe` 为 `real_binary`。P91 的
tun-cake daemon / agent-runtime / agent-fleet 探针以隔离临时配置校验 HTTP 表面、Bearer 认证、
Prometheus 指标与 tracekit 生命周期，分别标记 `tun-cake-probe` / `agent-runtime-probe` /
`agent-fleet-probe` 为 `real_binary`，并记录 tun-cake 缺少 `/api/trace/tail`、agent-fleet
`/v1` 前缀/指标认证与缺少 trace 尾部等 I2 契约差异。P92 的 tracekit 探针在隔离临时目录
聚合真实 platoon `/api/trace/tail` 与八个合同替身 NDJSON，使用真实 tracekit CLI 的
`version`/`stats`/`query`/`tail` 校验修复重放八跳 trace、故障与重派事件，标记
`tracekit-probe=real_binary`，不替代八跳合同替身。P93 的
[`scripts/i5_fault_matrix.py`](../scripts/i5_fault_matrix.py) 把同一排练按八个链路跳逐一
独立执行，核对故障前完成跳数、观察 `failed_hop`、503 健康、独立重派/修复重放 trace id、
任务收口与全链恢复，并透传 P88–P92 探针参数；矩阵报告标记 `8/8` 跳、真实探针组合
`128/128` 项检查通过，八个 I5 链路跳仍全部为 `contract_double`。P94 在该排练与矩阵上补齐 `trace_boundary` 核验：主 trace 故障尝试只允许故障跳前序跳双份 start/end、故障跳唯一 `status=503` 的 `netlink.hop.failed` 且后续跳不执行（hop 事件数严格为 `17 + 2 * index`），`audit.fault` / `netlink.redispatch` 归属主 trace；修复重放 trace 独立写 8 跳各 1 次 start/end、0 failed 与 1 条 `audit.chain`；`platoon.redispatch` 归属第 3 个独立重派 trace，三个 trace id 两两分离；真实 tracekit CLI 探针按主/重派 trace 分别过滤查询。矩阵逐跳校验该边界并在报告输出主/修复 trace 事件列，真实探针组合下 trace 边界 `8/8` 通过、检查 `128/128` 通过，八个 I5 链路跳仍全部为 `contract_double`，不宣称真实八项目或 15 项目全量联调完成。

注册表只负责发现地址与路径，不包含令牌；需要鉴权的服务在演示/部署侧通过环境变量或
反向代理注入凭据。I2 验收记录见
[`docs/acceptance/p82-i2-standard-interfaces.md`](acceptance/p82-i2-standard-interfaces.md)，
I3/I4 重派入口验收记录见
[`docs/acceptance/p84-i3-redispatch.md`](acceptance/p84-i3-redispatch.md)，
G-INT 闭环排练记录见
[`docs/acceptance/p86-gint.md`](acceptance/p86-gint.md) 与
[`docs/acceptance/p86-gint-rehearsal.md`](acceptance/p86-gint-rehearsal.md)。排练脚本的临时
注册表只覆盖 platoon 与目标 floweye；`watchtower-go` / `nexus-ui` 作为编排组件运行，
不写入该临时注册表，也不改变本文件作为 6 个演示服务正式注册表的角色。

## P95 · I5 三 trace NDJSON 事件契约校验

P95 在 P94 trace 边界校验之上，由 [`scripts/i5_netlink_rehearsal.py`](../scripts/i5_netlink_rehearsal.py)
的 `_trace_contract_evidence` 逐条校验主 trace 与修复重放 trace 的 NDJSON 记录字段、逐跳事件
序列、hop 字段/artifact 与 `fault.injected` / `fault.repaired` / `audit.chain` / `audit.fault` /
`netlink.redispatch` / `platoon.redispatch` 字段契约；主 trace 事件数 `22 + 2 * index`（gopaste
多 1 条 `audit.chain` 为 37），修复 trace 17 条。[`scripts/i5_fault_matrix.py`](../scripts/i5_fault_matrix.py)
逐跳校验 `trace_contract` 并在报告新增“trace 事件契约”列与通过率、JSON 摘要新增
`trace_contract_ok` / `trace_contract_passed_hops`（并行子排练遇到 `Address already in use`
瞬态端口冲突时最多重跑 3 次）。八个 I5 链路跳仍全部为 `contract_double`，
真实探针只作独立边界证据，不宣称真实八项目或 15 项目全量真实联调完成。

```bash
# P95：八跳矩阵逐跳校验三 trace NDJSON 事件契约
python scripts/i5_fault_matrix.py --contract-doubles --json
python scripts/i5_fault_matrix.py --contract-doubles \
  --report docs/acceptance/p95-i5-trace-contract-report.md --json
```

## P96 · I5 真实 tracekit CLI 逐跳闭环矩阵校验

P96 把真实 `tracekit` CLI 的 `version` / `stats` / `query` / `tail` 探针结果结构化，
并让八跳故障矩阵逐跳核对：每跳隔离聚合 platoon 与八个合同替身 NDJSON 段，stats 为
9 段且覆盖 `netlink.hop.start` / `netlink.hop.end` / `audit.chain` / `audit.fault` /
`netlink.redispatch` / `platoon.redispatch`，修复 trace stats 17 条与 8/8 跳，修复 query
16 条与 8/8 覆盖，主 query `17 + 2 * 故障跳索引` 条（start/end 各 `8 + 索引`、唯一
failed=1），故障/重派/platoon 查询各 1 条，三 trace 分离、tail 3 条且
`contract_gap=none`。矩阵报告新增“tracekit CLI 闭环”列与通过率，JSON 摘要新增
`tracekit_probe_requested` / `tracekit_probe_ok` / `tracekit_probe_passed_hops` 与每跳
tracekit 计数字段。八个 I5 链路跳仍全部为 `contract_double`，真实 CLI 只读取隔离聚合的
NDJSON 副本，不替代八跳链路，也不宣称真实八项目或 15 项目全量真实联调完成。

```bash
# P96：八跳矩阵逐跳校验真实 tracekit CLI 闭环证据
python scripts/i5_fault_matrix.py --contract-doubles --json
python scripts/i5_fault_matrix.py --contract-doubles \
  --tracekit /path/to/tracekit \
  --report docs/acceptance/p96-i5-tracekit-matrix-report.md --json
```
