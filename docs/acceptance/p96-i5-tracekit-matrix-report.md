# P93 · I5 八跳故障注入矩阵报告

> 生成时间：2026-12-20 05:05:31 CST
> 分支 / 提交：`p96-next` / `d715d53`
> 环境：Python 3.13.5，Linux 5.15.0-139-generic
> 命令：`python scripts/i5_fault_matrix.py --contract-doubles --tun-cake /tmp/opencode/p89-bin/tun-cake --require-real --certwarden /tmp/opencode/p89-bin/warden-server --cake-control /tmp/opencode/p89-bin/cake-control --fwdstack /tmp/opencode/p90-bin/fwdstack --tun-cake-probe /tmp/opencode/p91-bin/tun-cake --agent-runtime /tmp/opencode/p91-bin/agent-runtime --agent-fleet /tmp/opencode/p91-bin/agent-fleet --tracekit /tmp/opencode/p92-bin/tracekit --report docs/acceptance/p96-i5-tracekit-matrix-report.md --json`
> 结论：**通过**（8/8 跳，128/128 项检查）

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
| tun-cake-netlink-check | `real_binary` | /tmp/opencode/p89-bin/tun-cake netlink check -json |
| certwarden-probe | `real_binary` | /tmp/opencode/p89-bin/warden-server serve --config <isolated-temp>/server.yaml |
| cake-control-probe | `real_binary` | /tmp/opencode/p89-bin/cake-control -config <isolated-temp>/config.yaml |
| fwdstack-probe | `real_binary` | /tmp/opencode/p90-bin/fwdstack -version/-platform-info/-check-config/-run-for <isolated-temp>/fwdstack.yaml |
| tun-cake-probe | `real_binary` | /tmp/opencode/p91-bin/tun-cake -run -tun <ephemeral-tun> -metrics-listen 127.0.0.1:<free-port> -socket '' -trace-dir <isolated-temp>/trace |
| agent-runtime-probe | `real_binary` | /tmp/opencode/p91-bin/agent-runtime version/doctor/serve --config <isolated-temp>/config.json |
| agent-fleet-probe | `real_binary` | /tmp/opencode/p91-bin/agent-fleet version/doctor/coord --config <isolated-temp>/config.json |
| tracekit-probe | `real_binary` | /tmp/opencode/p92-bin/tracekit version/stats/query/tail --dir <isolated-temp>/tracekit-probe/segments |

## 故障注入矩阵

| # | 故障跳 | 角色 | 故障前完成 | 观察 failed_hop | 故障健康 | 主 trace id | 修复重放 trace id | 重派 trace id / 任务 | 主 trace 事件 | 修复 trace 事件 | trace 事件契约 | tracekit CLI 闭环 | 检查 | 结果 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | quicktunnel | tunnel | 0 | quicktunnel | 503 | 0x18f2c3a780de56a2 | 0x18f2c3a78c443be4 | 0x1f2c699400a23f4d / t1 | 17 (failed=1) | 16 (failed=0) | 22/17 (ok) | ok (49 事件 / main 17 / tail 3) | 16/16 | 通过 |
| 2 | cake-control | control-plane | 1 | cake-control | 503 | 0x18f2c3a780df7a62 | 0x18f2c3a78c577ffc | 0x1b5a166be9c1b6aa / t1 | 19 (failed=1) | 16 (failed=0) | 24/17 (ok) | ok (51 事件 / main 19 / tail 3) | 16/16 | 通过 |
| 3 | tun-cake | shaper | 2 | tun-cake | 503 | 0x18f2c3a780e15b73 | 0x18f2c3a78c47dea1 | 0xceb8721606ea6761 / t1 | 21 (failed=1) | 16 (failed=0) | 26/17 (ok) | ok (53 事件 / main 21 / tail 3) | 16/16 | 通过 |
| 4 | fwdstack | forwarder | 3 | fwdstack | 503 | 0x18f2c3a780dfa6ec | 0x18f2c3a78c5a1267 | 0x9bc5b401ab02206a / t1 | 23 (failed=1) | 16 (failed=0) | 28/17 (ok) | ok (55 事件 / main 23 / tail 3) | 16/16 | 通过 |
| 5 | certwarden | public-ca | 4 | certwarden | 503 | 0x18f2c3a827599749 | 0x18f2c3a82cf8ce9e | 0xfd3b2509420087ee / t1 | 25 (failed=1) | 16 (failed=0) | 30/17 (ok) | ok (57 事件 / main 25 / tail 3) | 16/16 | 通过 |
| 6 | certmesh | private-identity | 5 | certmesh | 503 | 0x18f2c3a8453e369f | 0x18f2c3a84b40dc2f | 0x83dfb96010ad80f0 / t1 | 27 (failed=1) | 16 (failed=0) | 32/17 (ok) | ok (59 事件 / main 27 / tail 3) | 16/16 | 通过 |
| 7 | logboat | audit | 6 | logboat | 503 | 0x18f2c3a845485495 | 0x18f2c3a84b676ff3 | 0x8f324ca29b3f25b5 / t1 | 29 (failed=1) | 16 (failed=0) | 34/17 (ok) | ok (61 事件 / main 29 / tail 3) | 16/16 | 通过 |
| 8 | gopaste | share | 7 | gopaste | 503 | 0x18f2c3a880b550e5 | 0x18f2c3a886582841 | 0xa1edc485892deac8 / t1 | 31 (failed=1) | 16 (failed=0) | 37/17 (ok) | ok (64 事件 / main 31 / tail 3) | 16/16 | 通过 |

## 边界与未宣称项

- P93 把 P87–P92 的单跳故障排练扩展为八个故障跳逐一隔离执行：每一行都由独立的 `scripts/i5_netlink_rehearsal.py --fault-hop <hop>` 子进程启动真实 `platoon serve` 与八个进程内合同替身，分别核对故障前完成跳数、故障跳健康 503、`audit.fault`、`platoon.redispatch` 重派与 trace 定位、`i5-netlink-repair` 收口、修复重放及全链恢复。
- quicktunnel、cake-control、tun-cake、fwdstack、certwarden、certmesh、logboat、gopaste 八个 I5 链路跳仍全部为明确标注的 `contract_double`；矩阵不把任何真实服务探针接入八跳链路，也不宣称 I5 网络全家桶已在真实八项目或 15 项目全量真实联调完成。
- quicktunnel、certmesh、logboat、gopaste 仍处于设计阶段，fwdstack 的 conntrack / NAT / 端口映射与 cake-control 上游接线仍未完成。
- 八个故障跳由八个独立临时环境分别验证，不是同时注入多故障，也不证明真实集群故障注入、真实数据面或真实网络服务写入 trace 的能力。
- 每行检查数来自该跳子排练的全部检查；若显式传入真实二进制探针，也只证明各自隔离临时配置下的边界契约，不替代八跳合同替身。
- trace 边界（主/修复/重派 trace 边界隔离）：主 trace 只在初始八跳与故障尝试中、故障跳之前的跳写 hop 事件，故障跳只写 1 条 status=503 的 `netlink.hop.failed` 且后续跳不执行；`audit.fault` 与 `netlink.redispatch` 归属主 trace，`platoon.redispatch` 归属第 3 个独立重派 trace；修复重放 trace 独立记录 8 跳各 1 次 start/end、0 条 failed 与 1 条 `audit.chain`。主 trace、修复重放 trace 与重派 trace 必须两两分离；trace 边界 8/8 通过。
- trace 事件契约（NDJSON 字段/级别/逐跳序列与事件集合）：主 trace 每个 hop 事件携带 `service` / `hop` / `role` / `chain_id` / `mode=contract_double`，hop.end 携带 `result=ok` 与 artifact，failed 唯一且 `status=503`；`fault.injected` / `fault.repaired` / `audit.chain` / `audit.fault` / `netlink.redispatch` 与 platoon `platoon.redispatch` 字段/值契约逐一匹配；修复重放 trace 仅含 8 跳双份 start/end 与 1 条 `audit.chain`；schema / 序列 / 事件集合错误均为 0；trace 事件契约 8/8 通过。
- 组件表中的真实探针项（如 tun-cake-netlink-check、certwarden-probe、cake-control-probe、fwdstack-probe、tun-cake-probe、agent-runtime-probe、agent-fleet-probe、tracekit-probe）与八个链路服务跳分开登记。
- 真实 tracekit CLI 逐跳闭环证据（指定 `--tracekit` 时）：每跳子排练在隔离聚合的 platoon 与八个合同替身 NDJSON 段上执行真实 `tracekit version` / `stats` / `query` / `tail`，矩阵核对版本探针、9 段 stats（必需事件名覆盖且事件数不少于主/修复 trace 合计）、修复 trace stats 17 条与 8/8 跳、修复 query 16 条与 8/8 跳覆盖、主 query `17 + 2 * 故障跳索引` 条（start/end 各 `8 + 索引`、唯一 failed=1）、`audit.fault` / `netlink.redispatch` / `platoon.redispatch` 各 1 条、三 trace 分离、tail 3 条与 `contract_gap=none`；本次 tracekit CLI 闭环 8/8 通过。
- 汇总：故障跳 8/8 通过，检查 128/128 通过、0 失败；trace 事件契约 8/8 通过；tracekit CLI 闭环 8/8 通过；耗时 6.5s。
