# P93 · I5 八跳故障注入矩阵报告

> 生成时间：2026-12-20 00:24:29 CST
> 分支 / 提交：`p93-next` / `66b2de4`
> 环境：Python 3.13.5，Linux 5.15.0-139-generic
> 命令：`python scripts/i5_fault_matrix.py --contract-doubles --tun-cake /tmp/opencode/p89-bin/tun-cake --require-real --certwarden /tmp/opencode/p89-bin/warden-server --cake-control /tmp/opencode/p89-bin/cake-control --fwdstack /tmp/opencode/p90-bin/fwdstack --tun-cake-probe /tmp/opencode/p91-bin/tun-cake --agent-runtime /tmp/opencode/p91-bin/agent-runtime --agent-fleet /tmp/opencode/p91-bin/agent-fleet --tracekit /tmp/opencode/p92-bin/tracekit --report docs/acceptance/p93-i5-fault-matrix-report.md --json`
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

| # | 故障跳 | 角色 | 故障前完成 | 观察 failed_hop | 故障健康 | 主 trace id | 修复重放 trace id | 重派 trace id / 任务 | 检查 | 结果 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | quicktunnel | tunnel | 0 | quicktunnel | 503 | 0x18f2b44ef4f03f05 | 0x18f2b44efb7b4a45 | 0xc1fbfb00e5d67110 / t1 | 16/16 | 通过 |
| 2 | cake-control | control-plane | 1 | cake-control | 503 | 0x18f2b44f3c3ec194 | 0x18f2b44f41eb4e5f | 0xcf9d6cffb3f7e513 / t1 | 16/16 | 通过 |
| 3 | tun-cake | shaper | 2 | tun-cake | 503 | 0x18f2b44ffa16fc2d | 0x18f2b44fffb31845 | 0xc9ce5a1954f026f7 / t1 | 16/16 | 通过 |
| 4 | fwdstack | forwarder | 3 | fwdstack | 503 | 0x18f2b45099f4e583 | 0x18f2b4509fcd9df4 | 0x4542f0ce945a03ec / t1 | 16/16 | 通过 |
| 5 | certwarden | public-ca | 4 | certwarden | 503 | 0x18f2b450fe71f8c7 | 0x18f2b4510464aa43 | 0x714c61db73884115 / t1 | 16/16 | 通过 |
| 6 | certmesh | private-identity | 5 | certmesh | 503 | 0x18f2b4516314e924 | 0x18f2b45168cba9b6 | 0x71d8f35d69b279f / t1 | 16/16 | 通过 |
| 7 | logboat | audit | 6 | logboat | 503 | 0x18f2b451c7537792 | 0x18f2b451ccfd0268 | 0x56e5e50b89a71c5a / t1 | 16/16 | 通过 |
| 8 | gopaste | share | 7 | gopaste | 503 | 0x18f2b45268358ef5 | 0x18f2b4526dfe012d | 0xc51c05e771aa8c7c / t1 | 16/16 | 通过 |

## 边界与未宣称项

- P93 把 P87–P92 的单跳故障排练扩展为八个故障跳逐一隔离执行：每一行都由独立的 `scripts/i5_netlink_rehearsal.py --fault-hop <hop>` 子进程启动真实 `platoon serve` 与八个进程内合同替身，分别核对故障前完成跳数、故障跳健康 503、`audit.fault`、`platoon.redispatch` 重派与 trace 定位、`i5-netlink-repair` 收口、修复重放及全链恢复。
- quicktunnel、cake-control、tun-cake、fwdstack、certwarden、certmesh、logboat、gopaste 八个 I5 链路跳仍全部为明确标注的 `contract_double`；矩阵不把任何真实服务探针接入八跳链路，也不宣称 I5 网络全家桶已在真实八项目或 15 项目全量真实联调完成。
- quicktunnel、certmesh、logboat、gopaste 仍处于设计阶段，fwdstack 的 conntrack / NAT / 端口映射与 cake-control 上游接线仍未完成。
- 八个故障跳由八个独立临时环境分别验证，不是同时注入多故障，也不证明真实集群故障注入、真实数据面或真实网络服务写入 trace 的能力。
- 每行检查数来自该跳子排练的全部检查；若显式传入真实二进制探针，也只证明各自隔离临时配置下的边界契约，不替代八跳合同替身。
- 组件表中的真实探针项（如 tun-cake-netlink-check、certwarden-probe、cake-control-probe、fwdstack-probe、tun-cake-probe、agent-runtime-probe、agent-fleet-probe、tracekit-probe）与八个链路服务跳分开登记。
- 汇总：故障跳 8/8 通过，检查 128/128 通过、0 失败；耗时 17.1s。
