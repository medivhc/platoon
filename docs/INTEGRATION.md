# INTEGRATION.md — 15 项目组合蓝图与自举闭环（Integration Epic W-I1~I5）

## 目标
用 15 个项目自己的服务跑通一次完整自举闭环：platoon 编排 -> agent-runtime 执行 -> tracekit 全链路 trace -> floweye 指标聚合 -> watchtower-go 巡检 -> nexus-ui 驾驶舱 -> 异常回写 platoon 重派。

## 分阶段（I-序工作包）
- I1 编排自举（platoon + agent-runtime）：platoon 组织声明把 agent-runtime 作为执行引擎；录制回放带 tracekit 事件；验收=一次 run 全程 trace 可查。

### I1 实施状态（`p78-i1-orchestrate`）

- 组织声明新增可选 `engine`（`type: agent-runtime`、`url`、`provider`、`token_env`、
  `workspace`、`trace_dir`、`timeout_s`）；非 `scripted` 角色的决策经 agent-runtime 的
  session / turn / message 流程产生，启动时做可达性与凭据检查。
- 每次引擎调用的用量计入 platoon 预算（按微美元换算整数单位），并记录引擎返回的
  `X-Trace-Id`；运行期引擎失败只让当前任务以 `model_unavailable` 失败，组织继续运行。
- 导出录制新增 `trace` 索引：platoon 与引擎的 NDJSON 目录、事件数、trace id，以及带
  `origin` 的合并关键事件；未开启 trace 时索引为空但导出成功。
- 功能点：F-AGENT-010、F-REC-004；场景见
  [`docs/specs/integration-scenarios.md`](specs/integration-scenarios.md)，验收用例见
  `tests/e2e/test_integration_engine.py`，验收记录见
  [`docs/acceptance/p78-i1-orchestrate.md`](acceptance/p78-i1-orchestrate.md)。
- I2 标准接口（全部项目）：每项目暴露三件套 —— /healthz（liveness）、/metrics（Prom 文本或 JSON）、tracekit NDJSON 端点（或落盘路径约定）；统一 /version。无端口冲突约束：各服务注册表 docs/integration-registry.md（本仓维护）。
- I3 驾驶舱（nexus-ui）：聚合各项目 healthz/metrics/trace 尾部，出统一看板；可从看板触发 platoon 重派。
- I4 巡检闭环（watchtower-go）：定时探测 registry 全部服务；异常 -> 调 platoon API 触发重派工作包。
- I5 网络全家桶（tun-cake/fwdstack/quicktunnel/certwarden/certmesh/logboat/gopaste/cake-control）：隧道建立->分流->证书自动签发与 mesh 分发->审计日志->内容暂存分享，一条链路演示 + tracekit 串联定位一次注入故障。

### I2 实施状态（`p82-i2-standard-interfaces`）

- platoon 提供公开 `GET /healthz`（`{ok,status,uptime,version}`）与公开 `GET /version`；
  `GET /metrics` 的 JSON 与 Prometheus 文本新增 `requests_total`、`errors_total`、
  `latency_ms_p99`；`GET /api/trace/tail?lines=200` 输出 tracekit NDJSON 尾部（未开启
  trace 时返回空文本）。
- 服务注册表落在 [`docs/integration-registry.md`](integration-registry.md)：登记 platoon
  与 I3/I4 演示服务的 `base_url`、health/metrics/trace 路径与互不冲突的本地端口。
- 运行期环境变量优先读 `PLTN_*`（`PLTN_API_URL`、`PLTN_API_TOKEN`、`PLTN_TRACE_*`），
  历史 `PLATOON_*` 保持兼容。
- 验收记录见
  [`docs/acceptance/p82-i2-standard-interfaces.md`](acceptance/p82-i2-standard-interfaces.md)。

### I3/I4 重派入口实施状态（`p84-i3-redispatch`）

- platoon 新增 `POST /api/redispatch`：接收 nexus-ui / watchtower-go 发送的
  `work_package`（必填）与可选 `reason`、`service`、`detail`、`to`，校验后创建组织任务，
  返回 `202` JSON（`ok`、`redispatched`、`task` 与任务快照）；省略 `to` 时交给组织根角色。
- 端点沿用任务接口的共享令牌鉴权（`Authorization: Bearer` 或 `X-Platoon-Token`），非法请求
  返回 `400 invalid_request`，未知承接角色返回 `400 unknown_agent`，非 POST 方法返回
  `405 method_not_allowed` 与 `Allow: POST`；成功重派记录 `platoon.redispatch` trace 事件。
- nexus-ui（I3）转发 `{"work_package","reason"}` 并把上游状态码与响应体原样返回；
  watchtower-go（I4）发送 `{"work_package","reason","service","detail"}` 且把任何 2xx 视为
  成功、对网络错误 / 429 / 5xx 重试，两端点调用链已可由 platoon 处理。
- 验收记录见
  [`docs/acceptance/p84-i3-redispatch.md`](acceptance/p84-i3-redispatch.md)。G-INT 要求的真实
  集群故障注入与全链路 15 项目演示仍按 I5 独立推进，不在本工作包内宣称完成。

### I5 / G-INT 故障注入闭环排练状态（`p86-gint-rehearsal`）

- 新增 [`scripts/gint_rehearsal.py`](../scripts/gint_rehearsal.py)：始终启动真实
  `platoon serve`（开启 tracekit）与临时注册表，注入一次故障后核对
  “探测发现 → trace 定位 → platoon 重派 → 修复 → nexus-ui 全程可见”共 9 项检查。
- 组件模式显式标注：目标支持真实 `floweye` 进程（脚本停止/重启以注入与修复故障）或
  `/healthz` 返回 503/200 的合同替身；`watchtower-go` 与 `nexus-ui` 可指定真实二进制，
  缺失时回退到实现相同探测/阈值/重派/聚合契约的进程内替身。`--contract-doubles` 强制
  替身供无 Go 的 CI 使用，`--require-real` 要求目标、巡检器与看板三者均为真实二进制。
- 报告输出 `--json` 摘要与 Markdown 报告（默认
  [`docs/acceptance/p86-gint-rehearsal.md`](acceptance/p86-gint-rehearsal.md)），包含组件模式表、
  检查明细与未宣称边界。真实模式已用 platoon + floweye + watchtower-go + nexus-ui
  二进制跑通 `9/9`；合同替身模式由 pytest 守住 CLI 与报告边界。
- 边界：当前 `watchtower-go` 没有内置故障注入命令，故障注入在目标服务边界执行；临时注册表
  只包含 platoon 与 floweye，watchtower-go / nexus-ui 是编排组件而非被探测服务；本轮不宣称
  15 个项目全量真实联调、I5 网络全家桶或真实集群故障注入完成。
- 验收记录见 [`docs/acceptance/p86-gint.md`](acceptance/p86-gint.md)。

### I5 网络全家桶链路排练状态（`p87-i5-network-family`）

- 新增 [`scripts/i5_netlink_rehearsal.py`](../scripts/i5_netlink_rehearsal.py)：始终启动真实
  `platoon serve`（开启 tracekit）与八个 I5 合同替身，生成 tun-cake netlink 兼容的 JSON
  chain registry，按 quicktunnel → cake-control → tun-cake → fwdstack → certwarden →
  certmesh → logboat → gopaste 执行链路；用同一 trace id / chain id 核对八跳 tracekit 事件。
- 在指定跳（默认 certmesh，可用 `--fault-hop` 切换）注入 503 故障并写入 `audit.fault`，
  调用真实 `POST /api/redispatch` 重派工作包 `i5:<fault_hop>`，从 platoon `/api/trace/tail`
  定位 `platoon.redispatch`、trace id 与任务 ID，logboat 替身记录 `netlink.redispatch`；
  重派任务交付 `i5-netlink-repair`，清除故障后八跳重放成功且仅收口一次重派。
- 组件模式显式区分：platoon 为真实子进程 HTTP 服务 + tracekit；八个 I5 网络服务全部为
  `contract_double`，实现 I2 `/healthz`、`/metrics`、`/version`、`/api/trace/tail` 与链路动作。
  报告输出 `--json` 摘要与 Markdown（默认
  [`docs/acceptance/p87-i5-netlink-rehearsal.md`](acceptance/p87-i5-netlink-rehearsal.md)），
  包含组件模式表、链路参数、检查明细与未宣称边界。
- 边界：quicktunnel、certmesh、logboat、gopaste 仍处于设计阶段，fwdstack 转发 daemon 与
  cake-control 上游接线尚未完成；本轮不宣称 I5 网络全家桶已在真实八项目/真实集群完成，也不
  宣称 15 个项目全量真实联调完成。验收记录见
  [`docs/acceptance/p87-i5-netlink.md`](acceptance/p87-i5-netlink.md)。

### I5 真实 tun-cake 检查器接入状态（`p88-next`）

- P87 的 `scripts/i5_netlink_rehearsal.py` 生成的 chain registry 未实际交给真实
  `tun-cake netlink check`，且八个合同替身 `/metrics` 原为 JSON，与真实检查器按
  Prometheus 文本解析的契约不一致。P88 将合同替身 `/metrics` 改为标准 Prometheus 文本
  （`requests_total`、`errors_total`、`latency_ms_p99`、`i5_hops_total`）。
- 新增 `--tun-cake PATH`：由真实 tun-cake 二进制执行
  `netlink check -registry <临时 JSON> -trace-id <共享 trace> -json`，结果纳入
  “trace 串联”检查，组件表以 `tun-cake-netlink-check=real_binary` 登记；`--require-real`
  要求真实检查器存在，缺失时稳定返回 `1` 且不落报告。未指定时报告明确写出
  `tun_cake_check=not_run`，不自动夸大为真实检查。
- 真实证据：`tun-cake@7ea2803` 构建的二进制在 `--require-real` 下通过八跳 9/9；八个网络
  服务跳仍全部为 `contract_double`。真实检查器只证明健康、Prometheus 指标与共享 trace
  文件契约，不证明各网络服务的真实数据面能力，也不宣称 15 项目全量真实联调完成。
- 验收记录见 [`docs/acceptance/p88-i5-tun-cake-check.md`](acceptance/p88-i5-tun-cake-check.md)
  与 [`docs/acceptance/p88-i5-tun-cake-check-report.md`](acceptance/p88-i5-tun-cake-check-report.md)。

### I5 真实服务边界探针状态（`p89-next`）

- P88 之后八个 I5 链路跳仍全部为 `contract_double`；`certwarden` 与 `cake-control` 已可
  以独立临时配置启动真实进程，但与 I2 统一接口存在契约差异。P89 为
  [`scripts/i5_netlink_rehearsal.py`](../scripts/i5_netlink_rehearsal.py) 新增可选
  `--certwarden PATH` 与 `--cake-control PATH`：分别在隔离临时目录启动
  `warden-server serve` 与 `cake-control -config`，探测真实健康、就绪、认证、版本与
  Prometheus 指标表面契约，并在报告与 JSON 摘要中登记独立探针组件
  （`certwarden-probe` / `cake-control-probe`，模式 `real_binary`）。
- 探针记录的真实契约差异：certwarden `/healthz` 返回纯文本 `ok`、`/readyz` 返回 200
  ready（database / master_key / token_signing_key 均 ok）、`/metrics` 含
  `certwarden_http_requests_total`，但 `/version` 与 `/api/trace/tail` 为 404；
  cake-control 所有路由要求 Bearer 认证（无认证 `/v1/healthz` 与 `/metrics` 返回 401），
  `/v1/healthz` 为 `{"status":"ok"}`、`/v1/version` 的 `apiVersion` 为
  `cake-control/v1`、`/metrics` 含 `cake_control_build_info`，但未激活策略时
  `/v1/readyz` 返回 `503 server.not_ready`（detail `state=pending applied=0`），顶层
  `/healthz`、`/version`、`/api/trace/tail` 为 404。
- 八个 I5 链路跳仍全部标注 `contract_double`，真实探针不接入八跳链路，也不执行证书签发、
  策略激活、TUN 数据面或真实 tracekit 串联；不宣称 I5 网络全家桶已在真实八项目/真实集群
  完成，也不宣称 15 个项目全量真实联调完成。
- 验收记录见 [`docs/acceptance/p89-i5-service-probes.md`](acceptance/p89-i5-service-probes.md)
  与 [`docs/acceptance/p89-i5-service-probes-report.md`](acceptance/p89-i5-service-probes-report.md)。

### I5 真实 fwdstack 数据面边界探针状态（`p90-next`）

- P89 之后八个 I5 链路跳仍全部为 `contract_double`；`fwdstack` 已可独立运行 CLI 与有界
  数据面生命周期，但尚未接入真实边界取证。P90 为
  [`scripts/i5_netlink_rehearsal.py`](../scripts/i5_netlink_rehearsal.py) 新增可选
  `--fwdstack PATH`：在隔离临时配置与无接口/无路由模式下校验 `-version`、
  `-platform-info`、`-check-config`、`-print-config`、`-run-for` 有界生命周期与 tracekit
  NDJSON 事件，并在报告与 JSON 摘要中登记独立探针组件 `fwdstack-probe`（模式
  `real_binary`）。
- 探针记录的真实契约差异：fwdstack 当前没有 HTTP `/healthz`、`/metrics`、`/version`、
  `/api/trace/tail` 端点或监听参数（`-listen` 被拒绝），与 I2 统一 HTTP 接口契约存在差异；
  `-run-for` 无接口运行可完成 `dataplane.start` / `dataplane.stop` 并写出共享 trace id 的
  tracekit NDJSON。
- 八个 I5 链路跳仍全部标注 `contract_double`，真实探针不接入八跳链路，也不打开真实 TUN、
  不验证转发数据面、NAT 或端口映射；不宣称 I5 网络全家桶已在真实八项目/真实集群完成，
  也不宣称 15 个项目全量真实联调完成。
- 验收记录见 [`docs/acceptance/p90-i5-fwdstack-probe.md`](acceptance/p90-i5-fwdstack-probe.md)
  与 [`docs/acceptance/p90-i5-fwdstack-probe-report.md`](acceptance/p90-i5-fwdstack-probe-report.md)。

### I5 真实 tun-cake / agent-runtime / agent-fleet 边界探针状态（`p91-next`）

- P90 之后八个 I5 链路跳仍全部为 `contract_double`；`tun-cake` 仅通过 `--tun-cake` 执行
  `netlink check`，daemon HTTP 表面与 `agent-runtime` / `agent-fleet` 尚未纳入真实进程
  取证。P91 为 [`scripts/i5_netlink_rehearsal.py`](../scripts/i5_netlink_rehearsal.py)
  新增可选 `--tun-cake-probe PATH`、`--agent-runtime PATH` 与 `--agent-fleet PATH`，
  在隔离临时配置下分别探测真实进程并登记独立组件
  `tun-cake-probe` / `agent-runtime-probe` / `agent-fleet-probe`（模式 `real_binary`）。
- 探针记录的真实契约差异：tun-cake daemon 的 `/healthz` 为 JSON、`/metrics` 含
  `tun_cake_build_info` / `tun_cake_up`、`/status` 与 `/version` 可用并写出共享 trace id 的
  tracekit NDJSON，但 `/api/trace/tail` 为 404；agent-runtime 的公开 `/healthz`、`/version`、
  `/metrics`（Prometheus 文本与 `?format=json`）、`/api/trace/tail` 与 Bearer `/v1/*`
  均符合预期，tracekit `process.start` / `process.stop` / `api.request` 共享 trace id；
  agent-fleet 的公开 `/v1/healthz` / `/v1/version` 可用、`/v1/nodes` 与 `/v1/metrics`
  需要 Bearer 认证，但顶层 `/healthz`、`/version`、`/metrics`、`/api/trace/tail` 为 404，
  且未接入 tracekit。
- 八个 I5 链路跳仍全部标注 `contract_double`，真实探针不接入八跳链路，也不调用模型、
  不运行会话/工具/沙箱任务、不注册 fleet 节点或创建任务；不宣称 I5 网络全家桶已在真实
  八项目/真实集群完成，也不宣称 15 个项目全量真实联调完成。
- 验收记录见 [`docs/acceptance/p91-i5-boundary-probes.md`](acceptance/p91-i5-boundary-probes.md)
  与 [`docs/acceptance/p91-i5-boundary-probes-report.md`](acceptance/p91-i5-boundary-probes-report.md)。

### I5 真实 tracekit CLI 闭环探针状态（`p92-next`）

- P91 之后八个 I5 链路跳仍全部为 `contract_double`；排练虽写出 tracekit NDJSON 并由脚本
  直接解析，尚未用真实 tracekit CLI 对全链证据执行统计、过滤查询与 tail 快照，且修复重放
  虽生成独立 `repaired_trace_id`，合同替身仍继续写入主 trace id。P92 为
  [`scripts/i5_netlink_rehearsal.py`](../scripts/i5_netlink_rehearsal.py) 新增可选
  `--tracekit PATH`，在隔离临时目录聚合真实 platoon `/api/trace/tail` 与八个合同替身的
  NDJSON 段，交由真实 tracekit CLI 运行 `version` / `stats` / `query` / `tail`，并登记独立
  组件 `tracekit-probe`（模式 `real_binary`）。
- 真实 tracekit CLI 统计到 9 段 59 条事件；按 `repaired_trace_id` 过滤统计为
  `events=17,hops=8/8`，`query --trace <repaired> --event netlink.hop.*` 返回 16 条
  `netlink.hop.start` / `netlink.hop.end` 事件、覆盖 8/8 跳且 `chain_id=i5-netlink`，
  `audit.fault` / `netlink.redispatch` / `platoon.redispatch` 各命中 1 条，`tail -n 3`
  返回同 trace id 的快照；报告记录 `contract_gap=none`，但只证明隔离 NDJSON 副本的
  CLI 查询契约。
- 修复修复重放 trace id 写入：重放前把八个合同替身的当前 trace id 切换为
  `repaired_trace_id`，主 trace 保留初始链路与故障注入事件，重放链路与 `audit.chain`
  独立成 17 条事件。八个 I5 链路跳仍全部标注 `contract_double`，真实 tracekit CLI
  探针不接入八跳链路，也不证明真实网络服务写入 trace 或数据面能力；不宣称 I5 网络
  全家桶已在真实八项目/真实集群完成，也不宣称 15 个项目全量真实联调完成。
- 验收记录见 [`docs/acceptance/p92-i5-tracekit-probe.md`](acceptance/p92-i5-tracekit-probe.md)
  与 [`docs/acceptance/p92-i5-tracekit-probe-report.md`](acceptance/p92-i5-tracekit-probe-report.md)。

### I5 八跳故障注入矩阵状态（`p93-next`）

- P92 只按单个 `--fault-hop` 验证一次故障注入与修复重放；P93 新增
  [`scripts/i5_fault_matrix.py`](../scripts/i5_fault_matrix.py)，按 quicktunnel →
  cake-control → tun-cake → fwdstack → certwarden → certmesh → logboat → gopaste 顺序，
  在八个独立临时环境逐跳调用 `scripts/i5_netlink_rehearsal.py --fault-hop <hop>`，
  核对每跳故障前完成跳数、观察到的 `failed_hop`、故障跳 503 健康、`audit.fault`、
  `platoon.redispatch` 重派与 trace 定位、`i5-netlink-repair` 收口、独立修复重放
  trace id、重放八跳成功与全链恢复。
- `scripts/i5_netlink_rehearsal.py` 的 JSON 摘要新增 `failed_hop`、`fault_completed`、
  `fault_health_status`、`repaired_trace_id` 与 `redispatch_trace_id`，供矩阵逐跳
  校验；矩阵报告输出组件模式表、逐跳故障注入矩阵、失败明细与未宣称边界，JSON 摘要
  输出 `total_hops` / `passed_hops` / `checks_total` / 每跳 trace id 与任务 ID。
  `--hops` 支持子集，空/未知跳稳定返回 `1` 且不落报告；子排练失败时矩阵仍写失败报告
  并返回 `1`，不输出 traceback。
- 矩阵支持透传 P88–P92 的 `--contract-doubles`、`--tun-cake`、`--certwarden`、
  `--cake-control`、`--fwdstack`、`--tun-cake-probe`、`--agent-runtime`、
  `--agent-fleet`、`--tracekit` 与 `--require-real`。真实证据中八跳逐跳各携带完整
  真实探针组合，矩阵 `8/8` 跳、`128/128` 项检查通过；八个 I5 链路跳仍全部标注
  `contract_double`，真实探针不替代八跳链路，矩阵只覆盖逐一隔离的故障注入，不是同时
  多故障或真实集群故障注入，也不宣称 I5 网络全家桶已在真实八项目/15 项目全量联调完成。
- 验收记录见 [`docs/acceptance/p93-i5-fault-matrix.md`](acceptance/p93-i5-fault-matrix.md)
  与 [`docs/acceptance/p93-i5-fault-matrix-report.md`](acceptance/p93-i5-fault-matrix-report.md)。

### I5 故障 trace 边界与三类 trace 隔离状态（`p94-next`）

- P93 已逐跳校验故障前完成跳数与 `failed_hop`，但 trace 证据未核对主 trace 的故障
  边界与事件归属。P94 在 [`scripts/i5_netlink_rehearsal.py`](../scripts/i5_netlink_rehearsal.py)
  新增 `_trace_boundary_evidence`：主 trace 的故障尝试只允许故障跳之前的跳各写 2 次
  start/end、故障跳写 1 次 start/end 与 1 条 `status=503` 的 `netlink.hop.failed`、
  后续跳不追加事件，主 trace hop 事件数严格为 `17 + 2 * 故障跳索引`；`audit.fault`
  与 `netlink.redispatch` 各 1 条归属主 trace；修复重放 trace 独立写 8 跳各 1 次
  start/end（16 条 hop 事件、0 failed）与 1 条 `audit.chain`；`platoon.redispatch` 1 条
  归属第 3 个重派 trace，主/修复重放/重派三个 trace id 两两分离。JSON 摘要与报告输出
  `trace_boundary` / `trace_boundary_ok`，全链收口检查纳入该边界。
- 真实 tracekit CLI 探针改为按 trace 过滤查询：主 trace 的 `netlink.hop.*`（含唯一 503
  failed）、`audit.fault`、`netlink.redispatch` 与重派 trace 的 `platoon.redispatch`，
  详情输出 `main_hops` / `main_failed` / `main_fault` / `main_netlink` /
  `redispatch_trace` / `trace_separation`；P92 报告标题与 16 项全探针检查数量保持兼容。
- [`scripts/i5_fault_matrix.py`](../scripts/i5_fault_matrix.py) 逐跳校验 `trace_boundary`
  与三 trace 分离，报告新增“主 trace 事件 / 修复 trace 事件”列、trace 边界说明与子排练
  失败检查提取，JSON 摘要新增 `trace_boundary_ok` / `trace_boundary_passed_hops` 与每跳
  事件计数字段。真实探针组合矩阵 `8/8` 跳、`128/128` 检查、trace 边界 `8/8` 通过；
  八个 I5 链路跳仍全部标注 `contract_double`，真实探针不替代八跳链路，也不宣称 I5
  网络全家桶已在真实八项目/15 项目全量真实联调完成。
- 验收记录见 [`docs/acceptance/p94-i5-trace-boundary.md`](acceptance/p94-i5-trace-boundary.md)
  与 [`docs/acceptance/p94-i5-trace-boundary-report.md`](acceptance/p94-i5-trace-boundary-report.md)。

## 组合接口要求（进各仓 issue 验收）
1. /healthz 返回 {ok,status,uptime,version}
2. /metrics 至少含 requests_total、errors_total、latency_ms_p99
3. tracekit 接入（Go 项目直接依赖 medivhc/tracekit；非 Go 项目约定 NDJSON 文件格式）
4. 配置统一走环境变量，前缀 PLTN_（platoon-native）
5. Windows/Android 支持不变（W-40 线并行，不合并验收）

## 验收定义（G-INT）
watchtower-go 注入一次模拟故障，链路：探测发现 -> trace 定位 -> platoon 重派 -> 修复 -> nexus-ui 全程可见。闭环通过即 Epic 完成。

P86 排练说明：上述链路已由 `scripts/gint_rehearsal.py` 在本地真实 platoon / floweye /
watchtower-go / nexus-ui 上跑通一次（`9/9`），并保留明确标注合同替身的 CI 模式；故障由排练
脚本在目标边界注入，因为当前 watchtower-go 尚无内置故障注入命令。该结果是 G-INT 的可复现
局部闭环证据，不等同于 I5 网络全家桶或 15 项目全量真实联调完成。详见
[`docs/acceptance/p86-gint.md`](acceptance/p86-gint.md) 与
[`docs/acceptance/p86-gint-rehearsal.md`](acceptance/p86-gint-rehearsal.md)。

## P95 · I5 三 trace NDJSON 事件契约与逐跳序列校验（`p95-next`）

- P94 已核对主/修复重放/重派三类 trace 的边界与隔离；P95 在
  [`scripts/i5_netlink_rehearsal.py`](../scripts/i5_netlink_rehearsal.py) 新增
  `_trace_contract_evidence`，逐条校验主 trace 与修复重放 trace 的 NDJSON 记录字段
  （`v=1`、非空 `ts`、合法 `level`、非空 `trace` / `event` 与 `kv` 对象），按故障跳索引
  核对逐跳事件序列（前序跳 `start/end/start/end`、故障跳 `start/end/failed`、后续跳仅
  `start/end`；修复 trace 每跳 `start/end`），并核对 hop 字段
  （`service` / `hop` / `role` / `chain_id` / `mode=contract_double`、hop.end `result=ok`
  与 artifact、failed `status=503`）以及 `fault.injected` / `fault.repaired` /
  `audit.chain` / `audit.fault` / `netlink.redispatch` 与 platoon `platoon.redispatch`
  字段/值契约。主 trace 事件数严格为 `22 + 2 * 故障跳索引`（gopaste 因故障尝试重跑
  logboat 多 1 条 `audit.chain` 为 37），修复 trace 17 条；JSON 摘要与报告输出
  `trace_contract` / `trace_contract_ok`，全链收口检查纳入事件契约条件。
- [`scripts/i5_fault_matrix.py`](../scripts/i5_fault_matrix.py) 逐跳校验 `trace_contract`
  （ok、fault_hop、三 trace id、主/修复总事件数、hop/audit.chain 计数、schema / 逐跳序列 /
  事件集合标志与零错误计数），报告新增“trace 事件契约”列与通过率，JSON 摘要新增
  `trace_contract_ok` / `trace_contract_passed_hops` 与每跳契约计数字段；并行子排练遇到
  `Address already in use` 瞬态端口冲突时最多重跑 3 次。真实探针组合下
  矩阵 `8/8` 跳、`128/128` 检查、事件契约 `8/8` 通过；八个 I5 链路跳仍全部标注
  `contract_double`，真实探针不替代八跳链路，也不宣称 I5 网络全家桶已在真实八项目/15 项目
  全量真实联调完成。
- 验收记录见 [`docs/acceptance/p95-i5-trace-contract.md`](acceptance/p95-i5-trace-contract.md)
  与 [`docs/acceptance/p95-i5-trace-contract-report.md`](acceptance/p95-i5-trace-contract-report.md)。

## P96 · I5 真实 tracekit CLI 逐跳闭环矩阵校验（`p96-next`）

- P95 已核对三类 trace 的 NDJSON 事件契约，但真实 `tracekit` CLI 探针的结构化证据只存在
  于单次排练检查明细，八跳矩阵仅校验子排练检查总数。P96 在
  [`scripts/i5_netlink_rehearsal.py`](../scripts/i5_netlink_rehearsal.py) 让
  `_run_tracekit_probe` 返回 `(Check, evidence)`，JSON 摘要新增 `tracekit_evidence` /
  `tracekit_probe_ok`，报告新增“真实 tracekit CLI 探针证据”参数行；evidence 覆盖版本、
  9 段 stats 与必需事件名、修复 trace stats 17 条 / 8 跳、修复 query 16 条 / 8 跳覆盖、
  主 query `17 + 2 * 故障跳索引` 条（start/end 各 `8 + 索引`、唯一 failed=1）、
  `audit.fault` / `netlink.redispatch` / `platoon.redispatch` 查询各 1 条、三 trace 分离、
  tail 3 条与 `contract_gap=none`。探针失败时明确写 `contract_gap=probe-failed`。
- [`scripts/i5_fault_matrix.py`](../scripts/i5_fault_matrix.py) 逐跳解析并校验
  `tracekit_evidence`：指定 `--tracekit` 或子排练报告 `real_binary` 时，任一版本、stats、
  query、tail、trace 分离或 `contract_gap` 契约不满足都会进入失败明细；报告新增
  “tracekit CLI 闭环”列与通过率，JSON 摘要新增 `tracekit_probe_requested` /
  `tracekit_probe_ok` / `tracekit_probe_passed_hops` 与每跳 tracekit 计数字段。未指定
  `--tracekit` 时报告明确写未运行，不把未运行误报为失败；并行子排练的
  `Address already in use` 瞬态重试保持有效。
- 真实探针组合下八跳矩阵 `8/8` 跳、`128/128` 检查、`tracekit_probe_ok=true`、
  `tracekit_probe_passed_hops=8`；每跳真实 tracekit stats 事件数分别为
  `49/51/53/55/57/59/61/64`，修复 trace stats 均为 17 条、修复 query 均为 16 条且
  8/8 覆盖，主 query 分别为 `17/19/21/23/25/27/29/31` 且唯一 failed=1，tail 均为 3 条。
  八个 I5 链路跳仍全部标注 `contract_double`，真实 CLI 只读取隔离聚合的 NDJSON 副本，
  不证明真实网络服务写入 trace 或真实数据面能力，也不宣称 I5 网络全家桶已在真实八项目/
  15 项目全量真实联调完成。
- 验收记录见 [`docs/acceptance/p96-i5-tracekit-matrix.md`](acceptance/p96-i5-tracekit-matrix.md)
  与 [`docs/acceptance/p96-i5-tracekit-matrix-report.md`](acceptance/p96-i5-tracekit-matrix-report.md)。

## P97-next-r3 · I5 多故障级联注入排练（`p97-next-r3`）

- P93–P96 只把单故障注入扩成八次独立子排练（每跳各自新环境、只注入一个 503），
  真实排障里常见的“同一链路同时多处故障、修一处后撞下一处”没有覆盖。本轮在
  [`scripts/i5_multifault_rehearsal.py`](../scripts/i5_multifault_rehearsal.py) 复用
  [`scripts/i5_netlink_rehearsal.py`](../scripts/i5_netlink_rehearsal.py) 的真实
  `python -m platoon serve` 子进程与八个合同替身，在**同一个** serve 进程上同时注入多个
  503，按 quicktunnel → cake-control → tun-cake → fwdstack → certwarden → certmesh →
  logboat → gopaste 的链路顺序逐跳处理：定位故障跳并写 `audit.fault` → 真实
  `POST /api/redispatch` 重派 → 重派任务交付 `i5-netlink-repair` → 清除该跳故障后以新的
  attempt trace 重跑链路 → 确认链路越过已修复跳并推进到下一个故障跳；全部修复后以新的
  修复重放 trace 完成八跳。
- 脚本不写死任何结果：`total`/`passed`/trace id/逐跳 hop 事件数/报告结论都来自真实
  serve 子进程的 HTTP 响应、八个合同替身的 trace 尾部与 platoon 任务快照。
  `_attempt_evidence` 逐条核对每次 attempt trace 的 hop 事件序列（故障跳之前的跳
  `start/end`、故障跳仅 `netlink.hop.failed` 且 `status=503`、其后跳零事件，总数为
  `2 * 故障跳索引 + 1`），`_replay_evidence` 核对修复重放 trace 八跳各一次
  `start/end`、共 16 条且无 failed；JSON 摘要输出 `serve`（pid / listening / health）、
  `fault_hops`、`attempt_trace_ids`、`redispatch_trace_ids`、`task_ids`、`work_packages`、
  `attempts`（含 `trace_evidence`）、`metrics_tasks`、`replay_evidence`、
  `chain_trace_separation_ok` 与 `redispatch_trace_isolated`；报告新增“级联明细”表。
- `--fault-hops` 要求至少两个故障跳，未知跳、重复跳与单跳都在写报告前以退出码 `1`
  拒绝；八个 I5 链路跳仍全部标注 `contract_double`，真实组件只有 `platoon serve` 子进程，
  不宣称真实八项目、真实集群故障注入或 15 项目全量真实联调完成。
- 验收记录见
  [`docs/acceptance/p97-i5-multifault-cascade.md`](acceptance/p97-i5-multifault-cascade.md)
  与 [`docs/acceptance/p97-i5-multifault-cascade-report.md`](acceptance/p97-i5-multifault-cascade-report.md)。

### P97-next-r3 并行端口抢占缺陷修复（`p97-next-r3`）

- 全量并行运行时八跳矩阵的 `gopaste` 子排练出现真实失败：`POST /api/redispatch` 返回
  `404`、trace 定位为空、重派任务等待超时。根因是 `PlatoonServer.start()` 在端口冲突时
  会重新挑选端口，而调用方仍使用启动前计算的 `platoon_url`，请求落到被抢占端口上的合同
  替身。
- 修复：`scripts/i5_netlink_rehearsal.py` 与 `scripts/i5_multifault_rehearsal.py` 统一改用
  `platoon.base_url`；新增 `_platoon_identity_ok` 用 `/health` 的 `ok` / `version` /
  `roles` 确认对端确实是本次 platoon 子进程；八跳排练的准备阶段检查由硬编码 `True`
  改为真实身份校验，JSON 摘要与报告输出 `url` / `identity`。
