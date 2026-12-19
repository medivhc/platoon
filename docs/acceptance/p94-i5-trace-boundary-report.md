# P93 · I5 八跳故障注入矩阵报告

> 生成时间：2026-12-20 01:31:31 CST
> 分支 / 提交：`p94-next` / `b32ab14`
> 环境：Python 3.13.5，Linux 5.15.0-139-generic
> 命令：`python scripts/i5_fault_matrix.py --contract-doubles --tun-cake /tmp/opencode/p89-bin/tun-cake --require-real --certwarden /tmp/opencode/p89-bin/warden-server --cake-control /tmp/opencode/p89-bin/cake-control --fwdstack /tmp/opencode/p90-bin/fwdstack --tun-cake-probe /tmp/opencode/p91-bin/tun-cake --agent-runtime /tmp/opencode/p91-bin/agent-runtime --agent-fleet /tmp/opencode/p91-bin/agent-fleet --tracekit /tmp/opencode/p92-bin/tracekit --report docs/acceptance/p94-i5-trace-boundary-report.md --json`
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

| # | 故障跳 | 角色 | 故障前完成 | 观察 failed_hop | 故障健康 | 主 trace id | 修复重放 trace id | 重派 trace id / 任务 | 主 trace 事件 | 修复 trace 事件 | 检查 | 结果 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | quicktunnel | tunnel | 0 | quicktunnel | 503 | 0x18f2b7e6b4500a11 | 0x18f2b7e6baab7b21 | 0x60082c7aa3ea13f6 / t1 | 17 (failed=1) | 16 (failed=0) | 16/16 | 通过 |
| 2 | cake-control | control-plane | 1 | cake-control | 503 | 0x18f2b7e8bc3dd628 | 0x18f2b7e8c2a25dbf | 0xaabd4eb5ce7663ea / t1 | 19 (failed=1) | 16 (failed=0) | 16/16 | 通过 |
| 3 | tun-cake | shaper | 2 | tun-cake | 503 | 0x18f2b7e9f4096298 | 0x18f2b7e9fae0f599 | 0xc17e2b1d375245a3 / t1 | 21 (failed=1) | 16 (failed=0) | 16/16 | 通过 |
| 4 | fwdstack | forwarder | 3 | fwdstack | 503 | 0x18f2b7eab3dc6158 | 0x18f2b7eaba2047a3 | 0x8a8b09f4243fd736 / t1 | 23 (failed=1) | 16 (failed=0) | 16/16 | 通过 |
| 5 | certwarden | public-ca | 4 | certwarden | 503 | 0x18f2b7eb376dac9f | 0x18f2b7eb3d6c6cb0 | 0x5c6421aff587f1f7 / t1 | 25 (failed=1) | 16 (failed=0) | 16/16 | 通过 |
| 6 | certmesh | private-identity | 5 | certmesh | 503 | 0x18f2b7ed032d7066 | 0x18f2b7ed090171a7 | 0x19f739804fdac842 / t1 | 27 (failed=1) | 16 (failed=0) | 16/16 | 通过 |
| 7 | logboat | audit | 6 | logboat | 503 | 0x18f2b7f28a234d89 | 0x18f2b7f29369c78b | 0xcc4ec282064e0607 / t1 | 29 (failed=1) | 16 (failed=0) | 16/16 | 通过 |
| 8 | gopaste | share | 7 | gopaste | 503 | 0x18f2b7f725610670 | 0x18f2b7f72b4bf1e3 | 0x8165b077f1416a4d / t1 | 31 (failed=1) | 16 (failed=0) | 16/16 | 通过 |

## 边界与未宣称项

- P93 把 P87–P92 的单跳故障排练扩展为八个故障跳逐一隔离执行：每一行都由独立的 `scripts/i5_netlink_rehearsal.py --fault-hop <hop>` 子进程启动真实 `platoon serve` 与八个进程内合同替身，分别核对故障前完成跳数、故障跳健康 503、`audit.fault`、`platoon.redispatch` 重派与 trace 定位、`i5-netlink-repair` 收口、修复重放及全链恢复。
- quicktunnel、cake-control、tun-cake、fwdstack、certwarden、certmesh、logboat、gopaste 八个 I5 链路跳仍全部为明确标注的 `contract_double`；矩阵不把任何真实服务探针接入八跳链路，也不宣称 I5 网络全家桶已在真实八项目或 15 项目全量真实联调完成。
- quicktunnel、certmesh、logboat、gopaste 仍处于设计阶段，fwdstack 的 conntrack / NAT / 端口映射与 cake-control 上游接线仍未完成。
- 八个故障跳由八个独立临时环境分别验证，不是同时注入多故障，也不证明真实集群故障注入、真实数据面或真实网络服务写入 trace 的能力。
- 每行检查数来自该跳子排练的全部检查；若显式传入真实二进制探针，也只证明各自隔离临时配置下的边界契约，不替代八跳合同替身。
- trace 边界（主/修复/重派 trace 边界隔离）：主 trace 只在初始八跳与故障尝试中、故障跳之前的跳写 hop 事件，故障跳只写 1 条 status=503 的 `netlink.hop.failed` 且后续跳不执行；`audit.fault` 与 `netlink.redispatch` 归属主 trace，`platoon.redispatch` 归属第 3 个独立重派 trace；修复重放 trace 独立记录 8 跳各 1 次 start/end、0 条 failed 与 1 条 `audit.chain`。主 trace、修复重放 trace 与重派 trace 必须两两分离；trace 边界 8/8 通过。
- 组件表中的真实探针项（如 tun-cake-netlink-check、certwarden-probe、cake-control-probe、fwdstack-probe、tun-cake-probe、agent-runtime-probe、agent-fleet-probe、tracekit-probe）与八个链路服务跳分开登记。
- 汇总：故障跳 8/8 通过，检查 128/128 通过、0 失败；耗时 88.3s。
