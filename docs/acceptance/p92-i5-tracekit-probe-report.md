# P92 · I5 网络全家桶链路排练报告

> 生成时间：2026-12-19 23:18:14 CST
> 分支 / 提交：`p92-next` / `de13c4b`
> 环境：Python 3.13.5，Linux 5.15.0-139-generic
> 命令：`python scripts/i5_netlink_rehearsal.py --contract-doubles --tun-cake /tmp/opencode/p91-bin/tun-cake --require-real --certwarden /tmp/opencode/p89-bin/warden-server --cake-control /tmp/opencode/p89-bin/cake-control --fwdstack /tmp/opencode/p90-bin/fwdstack --tun-cake-probe /tmp/opencode/p91-bin/tun-cake --agent-runtime /tmp/opencode/p91-bin/agent-runtime --agent-fleet /tmp/opencode/p91-bin/agent-fleet --tracekit /tmp/opencode/p92-bin/tracekit --report docs/acceptance/p92-i5-tracekit-probe-report.md --json`
> 结论：**通过**（16/16）

## 组件模式

| 组件 | 模式 | 说明 |
| --- | --- | --- |
| platoon | `python_subprocess` | python -m platoon serve (real HTTP + trace) |
| quicktunnel | `contract_double` | in-process tunnel health/metrics/trace contract double |
| cake-control | `contract_double` | in-process control-plane health/metrics/trace contract double |
| tun-cake | `contract_double` | in-process shaper health/metrics/trace contract double |
| fwdstack | `contract_double` | in-process forwarder health/metrics/trace contract double |
| certwarden | `contract_double` | in-process public-ca health/metrics/trace contract double |
| certmesh | `contract_double` | in-process private-identity health/metrics/trace contract double |
| logboat | `contract_double` | in-process audit health/metrics/trace contract double |
| gopaste | `contract_double` | in-process share health/metrics/trace contract double |
| tun-cake-netlink-check | `real_binary` | /tmp/opencode/p91-bin/tun-cake netlink check -json |
| certwarden-probe | `real_binary` | /tmp/opencode/p89-bin/warden-server serve --config <isolated-temp>/server.yaml |
| cake-control-probe | `real_binary` | /tmp/opencode/p89-bin/cake-control -config <isolated-temp>/config.yaml |
| fwdstack-probe | `real_binary` | /tmp/opencode/p90-bin/fwdstack -version/-platform-info/-check-config/-run-for <isolated-temp>/fwdstack.yaml |
| tun-cake-probe | `real_binary` | /tmp/opencode/p91-bin/tun-cake -run -tun <ephemeral-tun> -metrics-listen 127.0.0.1:<free-port> -socket '' -trace-dir <isolated-temp>/trace |
| agent-runtime-probe | `real_binary` | /tmp/opencode/p91-bin/agent-runtime version/doctor/serve --config <isolated-temp>/config.json |
| agent-fleet-probe | `real_binary` | /tmp/opencode/p91-bin/agent-fleet version/doctor/coord --config <isolated-temp>/config.json |
| tracekit-probe | `real_binary` | /tmp/opencode/p92-bin/tracekit version/stats/query/tail --dir <isolated-temp>/tracekit-probe/segments |

## 链路参数

- chain id：`i5-netlink`
- 主 trace id：`0x18f2b0b4a62a6243`
- 修复重放 trace id：`0x18f2b0b4acd255db`
- 注入故障跳：`certmesh`
- 重派任务：`t1`
- tun-cake netlink 检查：`real_binary`
- 真实服务探针：certwarden_probe=real_binary；cake_control_probe=real_binary；fwdstack_probe=real_binary；tun_cake_probe=real_binary；agent_runtime_probe=real_binary；agent_fleet_probe=real_binary
- 真实 tracekit 闭环探针：tracekit_probe=real_binary

## 检查明细

| # | 阶段 | 检查 | 实际 | 结果 |
| --- | --- | --- | --- | --- |
| 1 | 准备 | 真实 platoon 与八个 I5 合同替身启动并完成健康基线 | registry=i5-registry.json; hops=8/8; platoon=python_subprocess; eight_services=contract_double | 通过 |
| 2 | 链路执行 | 八跳按顺序完成隧道、策略、整形、转发、证书、审计与分享 | hops=8/8; chain=i5-netlink; failed_hop=-; tunnel=tunnel://public-edge/quicktunnel; share=share://paste/i5-artifact; error=- | 通过 |
| 3 | trace 串联 | 八跳 tracekit 事件共享同一 trace id 与 chain id | hops_with_trace=8/8; events=17; trace=0x18f2b0b4a62a6243; chain=i5-netlink; tun_cake_check=PASS | 通过 |
| 4 | 故障注入 | 指定跳返回 503，链路停在故障跳并写入 audit.fault | fault_hop=certmesh; health=503; completed=5; failed_hop=certmesh; audit_fault_events=1 | 通过 |
| 5 | platoon 重派 | 脚本调用真实 POST /api/redispatch 并收到 202 | work_package=i5:certmesh; status=202; task=t1 | 通过 |
| 6 | trace 定位 | platoon trace 与 logboat netlink.redispatch 可按 chain id 串联 | platoon_http=200; event=platoon.redispatch; trace=0x9a962827ad2206c5; task=t1; netlink_redispatch=1 | 通过 |
| 7 | 重派收口 | platoon 重派任务执行并交付 i5-netlink-repair | task=t1; state=succeeded; artifact=i5-netlink-repair | 通过 |
| 8 | 修复重放 | 故障解除后八跳重放成功且 platoon 只收口一次重派 | hops=8/8; failed_hop=-; tasks_total=1; non_terminal=0; succeeded=1; redispatch_events=1; error=- | 通过 |
| 9 | 全链收口 | 八跳恢复全健康且重派 trace 仍可回溯 | healthy=8/8; platoon_http=200; redispatch_trace_events=1; logboat_events=8 | 通过 |
| 10 | 真实服务探针 | 真实 certwarden warden-server 边界探针校验 liveness/readyz/Prometheus 指标并记录契约差异 | healthz=200(ok); readyz=200(status=ready,checks=3/3); metrics=200(prom=yes); version=404; trace_tail=404; contract_gap=healthz-text/no-version/no-trace-tail | 通过 |
| 11 | 真实服务探针 | 真实 cake-control 边界探针校验 Bearer 认证、/v1 路由与未激活 readyz 503 契约 | noauth_healthz=401(code=server.unauthorized); auth_healthz=200; version=200(api=cake-control/v1); readyz=503(code=server.not_ready); metrics=200(prom=yes); metrics_noauth=401; top_healthz=404; top_version=404; trace_tail=404; contract_gap=v1-prefix/bearer-auth/readyz-503-before-policy/no-trace-tail | 通过 |
| 12 | 真实服务探针 | 真实 fwdstack 数据面边界探针校验版本、平台、配置、有界生命周期与 tracekit 并记录 HTTP 契约差异 | version=fwdstack 0.7.0-dev (commit b381b88, built 2026-12-19T00:00:00Z); platform=linux/amd64(tun=Linux TUN (/dev/net/tun)); check_config=ok; print_config=ok; run_for=0; trace_events=7; trace=0x9e0a86f7aeb26306; http_surface=none; contract_gap=no-http-surface/no-prometheus-metrics/no-trace-tail | 通过 |
| 13 | 真实服务探针 | 真实 tun-cake 数据面边界探针校验版本/配置/HTTP 健康/指标/状态与 tracekit 并记录标准接口差异 | cli_version=0.5.0; config=ok; healthz=200(status=ready); metrics=200(prom=yes); status=200; http_version=200; trace_tail=404; trace_events=4; trace=0x18f2b0b4c67bc6fb(match=yes); run_rc=0; contract_gap=no-trace-tail | 通过 |
| 14 | 真实服务探针 | 真实 agent-runtime 边界探针校验 version/doctor、I2 标准端点、Bearer 认证与 tracekit 生命周期 | version=0.8.0-dev; doctor=ok; token=0o600; healthz=200; version_http=200; metrics=200(prom=yes); metrics_json=200; v1_noauth=401; v1_auth=200; v1_version=200; trace_tail=200(events=22,api=yes); trace_events=25; trace=0x5044fb2e65ea1526(match=yes); run_rc=0; contract_gap=none | 通过 |
| 15 | 真实服务探针 | 真实 agent-fleet 边界探针校验 version/doctor/coord、Bearer 认证与 Prometheus 指标 并记录 I2 标准接口差异 | version=agent-fleet dev (commit unknown, built unknown); doctor=ok; token=0o600; healthz=200; version_http=200; nodes_noauth=401; nodes_auth=200; metrics=200(prom=yes); metrics_noauth=401; top_healthz=404; top_version=404; top_metrics=404; trace_tail=404; trace=none; run_rc=0; contract_gap=v1-prefix/metrics-auth/no-trace-tail | 通过 |
| 16 | 真实服务探针 | 真实 tracekit CLI 闭环探针校验 stats/query/tail 可回溯八跳、故障注入与重派 trace | version=tracekit 0.5.0; stats=segments=9,events=59; trace_stats=events=17,hops=8/8; query_hops=16; query_hop_coverage=8/8; query_fault=1; query_netlink=1; query_platoon=1; tail=3; trace=0x18f2b0b4acd255db; contract_gap=none | 通过 |

## 边界与未宣称项

- 本次真实组件：`platoon serve`（真实子进程 HTTP + tracekit），以及真实 `tun-cake` 二进制执行的 `netlink check`（仅验证八跳健康、Prometheus 指标与共享 trace 文件契约，tun-cake 跳本身仍为合同替身），以及真实 `certwarden`（`warden-server`）边界探针（仅以隔离临时配置校验 `/healthz`、`/readyz` 与 Prometheus `/metrics` 表面契约，并记录 `/version`、`/api/trace/tail` 缺失差异，certwarden 跳本身仍为合同替身），以及真实 `cake-control` 边界探针（仅以隔离临时配置校验 Bearer 认证、`/v1/healthz`、`/v1/version`、未激活策略时 `/v1/readyz` 返回 503 与 Prometheus `/metrics` 表面契约，并记录 `/v1` 前缀与顶层缺失差异，cake-control 跳本身仍为合同替身），以及真实 `fwdstack` 数据面边界探针（以隔离临时配置校验 `-version`、`-platform-info`、`-check-config`、`-print-config` 与 `-run-for` 有界生命周期及 tracekit NDJSON，并记录缺少 HTTP 标准接口的契约差异，fwdstack 跳本身仍为合同替身），以及真实 `tun-cake` 数据面边界探针（在隔离临时配置与临时 TUN 名称下校验 CLI/配置、`/healthz`、`/metrics`、`/status`、`/version` 与 tracekit `session.start`/`session.stop`，并记录缺少 trace tail 的契约差异，tun-cake 跳本身仍为合同替身），以及真实 `agent-runtime` 边界探针（以隔离恢复模式配置校验 `version`/`doctor`/`serve`、I2 公开 `/healthz`、`/version`、`/metrics`、`/api/trace/tail`、Bearer `/v1/*` 与 tracekit 生命周期；agent-runtime 不属于 I5 八跳），以及真实 `agent-fleet` 边界探针（以隔离 SQLite/锁/token 配置校验 `version`/`doctor`/`coord`、公开 `/v1/healthz`、`/v1/version`、Bearer `/v1/nodes` 与 `/v1/metrics`，并记录 `/v1` 前缀、metrics 认证与缺少标准接口/trace tail 的契约差异；agent-fleet 不属于 I5 八跳），以及真实 `tracekit` CLI 闭环探针（在隔离聚合的 platoon 与八个合同替身 NDJSON 段上运行 `version`/`stats`/`query`/`tail`，校验修复重放八跳共享 trace id、`audit.fault`、`netlink.redispatch` 与 `platoon.redispatch` 可被真实 CLI 查询；tracekit 探针不替代八跳，也不证明真实网络数据面）；quicktunnel、cake-control、tun-cake、fwdstack、certwarden、certmesh、logboat、gopaste 八个 I5 链路跳仍全部为明确标注的进程内合同替身，不是八跳链路使用的真实服务进程；即使运行 certwarden / cake-control / fwdstack / tun-cake / agent-runtime / agent-fleet 边界探针或 tracekit CLI 闭环探针，也不会把真实探针进程接入八跳链路。
- 合同替身实现了 I2 的 `/healthz`、Prometheus 文本 `/metrics`、`/version`、`/api/trace/tail` 与链路动作，并写入 `netlink.hop.start` / `netlink.hop.end` / `audit.chain` / `audit.fault` / `netlink.redispatch` 事件；这些结果只证明 platoon 侧重派、tracekit 链路与 tun-cake `netlink check` 解析契约，不证明各真实网络服务的转发、证书签发、审计或分享能力。
- 真实 `certwarden` 探针（`warden-server serve`）只验证隔离临时配置、数据目录与备份目录下单进程的 HTTP 表面契约：`/healthz` 返回纯文本 `ok`、`/readyz` 返回 200 `ready`（database/master_key/token_signing_key 均 ok）、`/metrics` 为含 `certwarden_http_requests_total` 的 Prometheus 文本，但 `/version` 与 `/api/trace/tail` 为 404，与 I2 统一 JSON `/healthz` / `/version` / trace 尾部契约存在差异。探针不执行证书签发、分发或真实 tracekit 事件串联。
- 真实 `cake-control` 探针（`cake-control -config`，`require_dataplane: false`）只验证隔离临时 SQLite/Unix socket 下单进程的 HTTP 表面契约：所有路由要求 Bearer 认证（无认证 `/v1/healthz` 与 `/metrics` 返回 401 `server.unauthorized`），`/v1/healthz` 为 `{"status":"ok"}`、`/v1/version` 的 `apiVersion` 为 `cake-control/v1`、`/metrics` 为含 `cake_control_build_info` 的 Prometheus 文本，但未激活策略时 `/v1/readyz` 返回 503 `server.not_ready`（detail `state=pending applied=0`），顶层 `/healthz`、`/version`、`/api/trace/tail` 为 404，与 I2 统一契约存在差异。探针不创建/激活策略、不运行数据面，也不证明真实整形或转发能力。
- 真实 `fwdstack` 探针（`fwdstack -version/-platform-info/-config/-run-for`）只验证隔离临时配置、无接口/无路由模式下单进程 CLI 表面与有界数据面生命周期：配置校验与回显成功，`-run-for` 启动并输出 `forwarding=udp` 后按 `run_for_elapsed` 正常停止，tracekit NDJSON 含同一 trace id 的 `dataplane.start` / `dataplane.stop`；但 fwdstack 当前没有 HTTP `/healthz`、`/metrics`、`/version`、`/api/trace/tail` 端点或监听参数（`-listen` 被拒绝），与 I2 统一 HTTP 接口契约存在差异。探针不打开真实 TUN、不验证转发数据面、NAT 或端口映射能力。
- 真实 `tun-cake` 数据面探针（`tun-cake -run`，隔离临时配置、临时 TUN 名称、随机空闲端口的 `-metrics-listen` 与独立 trace 目录）只验证单进程 CLI/配置、HTTP `/healthz`（JSON `ok`/`ready`）、`/metrics`（含 `tun_cake_build_info` 与 `tun_cake_up` 的 Prometheus 文本）、`/status`、`/version` 与 tracekit `session.start`/`session.stop` 共享 trace id；`/api/trace/tail` 为 404，与 I2 标准接口存在差异；探针不发送真实数据包、不验证整形队列、转发或策略效果，真实二进制需要可用的 TUN 设备/权限（测试替身不创建 TUN）。
- 真实 `agent-runtime` 探针（隔离临时配置、`provider.base_url` 为空进入仅恢复模式）校验 `version`、`doctor`、`serve`、公开 `/healthz`、`/version`、`/metrics`（Prometheus 文本与 `?format=json`）、`/api/trace/tail`、Bearer 保护的`/v1/healthz` / `/v1/version` 与 tracekit `process.start`/`process.stop` / `api.request` 共享 trace id；探针不调用模型、不运行会话、工具或沙箱任务，不证明真实 provider/凭据/任务执行能力。
- 真实 `agent-fleet` 探针（隔离临时配置、SQLite 数据目录、coordinator 锁与 `0600` token 文件）校验 `version`、`doctor`、`coord`、公开 `/v1/healthz`、`/v1/version`、Bearer 保护的 `/v1/nodes` `/v1/metrics`（Prometheus 文本），并记录顶层 `/healthz`、`/version`、`/metrics`、`/api/trace/tail` 为 404 与 `/v1/metrics` 需要认证的 I2 契约差异；agent-fleet 未接入 tracekit，探针不注册节点、不创建任务、不验证调度、SSE 或 agent-runtime 真实执行链。
- 真实 `tracekit` CLI 闭环探针（`tracekit version` / `stats` / `query` / `tail`）只读取隔离临时目录中由真实 platoon `/api/trace/tail` 与八个合同替身写出的 NDJSON 段副本，验证同一修复重放 trace id 的八跳事件、`audit.fault`、`netlink.redispatch` 与 `platoon.redispatch` 可由真实 CLI 统计、过滤查询并生成 tail 快照；不证明真实网络服务写入 trace，也不接入真实八跳链路。
- quicktunnel、certmesh、logboat、gopaste 当前仍是设计阶段，fwdstack 的 conntrack/NAT/端口映射与 cake-control 上游接线仍未完成；本轮不宣称 I5 网络全家桶已在真实集群或真实八项目上完成，也不宣称 15 个项目全量真实联调完成。
- 故障由排练脚本在指定跳的合同替身上注入（链路动作返回 503），修复动作同样由脚本清除故障；platoon 重派任务以组织脚本交付 `i5-netlink-repair` 记录修复收口。
- 汇总：组件模式 platoon=python_subprocess；quicktunnel=contract_double；cake-control=contract_double；tun-cake=contract_double；fwdstack=contract_double；certwarden=contract_double；certmesh=contract_double；logboat=contract_double；gopaste=contract_double；tun-cake-netlink-check=real_binary；certwarden-probe=real_binary；cake-control-probe=real_binary；fwdstack-probe=real_binary；tun-cake-probe=real_binary；agent-runtime-probe=real_binary；agent-fleet-probe=real_binary；tracekit-probe=real_binary；耗时 3.1s。
