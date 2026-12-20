# P97 · I5 多故障级联注入排练报告

> 生成时间：2026-12-20 16:01:17 CST
> 分支 / 提交：`p97-next-r3` / `563de25`
> 环境：Python 3.13.5，Linux 5.15.0-139-generic
> 命令：`/home/appen/repos/platoon/.venv/bin/python scripts/i5_multifault_rehearsal.py --contract-doubles --fault-hops certmesh,quicktunnel --report docs/acceptance/p97-i5-multifault-cascade-report.md --json`
> 结论：**通过**（13/13）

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

## 排练参数

- chain id：`i5-netlink`
- 同时注入故障跳：`quicktunnel, certmesh`
- 基线 trace id：`0x18f2e7717d7d7996`
- 修复重放 trace id：`0x18f2e771841c57e7`
- 真实 serve 子进程：pid=`4187898`；url=`http://127.0.0.1:34721`；health=200；identity=platoon；listening=yes
- 重派任务数：`2`；非终态 `0`；成功 `2`

## 级联明细

| # | 故障跳 | 跳序 | attempt trace | 已完成跳 | 停在第几跳 | 503 健康 | audit.fault | 重派 trace | 任务 | 交付 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | quicktunnel | 1 | `0x18f2e771829f8746` | 0 | quicktunnel | 503 | 1 | `0xe267da20ffb5339e` | t1 | i5-netlink-repair（hop 事件 1/1） |
| 2 | certmesh | 6 | `0x18f2e77183647261` | 5 | certmesh | 503 | 1 | `0xe267da20ffb5339e` | t2 | i5-netlink-repair（hop 事件 11/11） |

## 检查明细

| # | 阶段 | 检查 | 实际 | 结果 |
| --- | --- | --- | --- | --- |
| 1 | 准备 | 真实 platoon 与八个 I5 合同替身启动并完成健康基线 | registry=i5-registry.json; platoon=python_subprocess; pid=4187898; health=200; url=http://127.0.0.1:34721; identity=platoon; eight_services=contract_double | 通过 |
| 2 | 基线链路 | 注入故障前八跳链路完整通过 | hops=8/8; failed_hop=-; trace=0x18f2e7717d7d7996; error=- | 通过 |
| 3 | 多故障注入 | 多个故障跳同时返回 503，其余跳保持健康 | fault_hops=quicktunnel,certmesh; health=quicktunnel:503,certmesh:503 | 通过 |
| 4 | 故障定位 #1 | 链路停在故障跳 quicktunnel 并写入 audit.fault | fault_hop=quicktunnel; hop_index=1; completed=0; failed_hop=quicktunnel; audit_fault_events=1; trace=0x18f2e771829f8746; error=HTTP 503: {"ok": false, "hop": "quicktunnel", "error": "fault_injected"} | 通过 |
| 5 | 重派 #1 | 脚本调用真实 POST /api/redispatch 并收到 202 | work_package=i5:quicktunnel; status=202; task=t1 | 通过 |
| 6 | 重派收口 #1 | platoon 重派任务执行并交付 i5-netlink-repair | task=t1; state=succeeded; artifact=i5-netlink-repair; trace=0xe267da20ffb5339e | 通过 |
| 7 | 故障定位 #2 | 链路停在故障跳 certmesh 并写入 audit.fault | fault_hop=certmesh; hop_index=6; completed=5; failed_hop=certmesh; audit_fault_events=1; trace=0x18f2e77183647261; error=HTTP 503: {"ok": false, "hop": "certmesh", "error": "fault_injected"} | 通过 |
| 8 | 重派 #2 | 脚本调用真实 POST /api/redispatch 并收到 202 | work_package=i5:certmesh; status=202; task=t2 | 通过 |
| 9 | 重派收口 #2 | platoon 重派任务执行并交付 i5-netlink-repair | task=t2; state=succeeded; artifact=i5-netlink-repair; trace=0xe267da20ffb5339e | 通过 |
| 10 | 级联推进 | 修复前一跳后链路越过已修复跳并推进到下一个故障跳 | quicktunnel->certmesh: 0->5 | 通过 |
| 11 | 逐跳重派收口 | 每个故障跳各自一次 audit.fault、netlink.redispatch、platoon.redispatch 与重派任务 | attempts=quicktunnel:audit=1,netlink=1,platoon=1,task=t1,hops=1/1; certmesh:audit=1,netlink=1,platoon=1,task=t2,hops=11/11 | 通过 |
| 12 | 全链修复重放 | 全部故障修复后八跳重放成功且 platoon 重派任务数与故障跳数一致 | hops=8/8; failed_hop=-; trace=0x18f2e771841c57e7; tasks_total=2; non_terminal=0; succeeded=2; error=- | 通过 |
| 13 | 全链收口 | 八跳恢复全健康，多故障 trace 与重派 trace 分离且重派事件可回溯 | healthy=8/8; platoon_http=200; redispatch_events=2/2; repaired_hops=16/16; chain_traces_unique=yes; redispatch_traces_isolated=yes; replay_errors=0 | 通过 |

## 边界与未宣称项

- 本次真实组件：`platoon serve`（真实子进程 HTTP + tracekit）；quicktunnel、cake-control、tun-cake、fwdstack、certwarden、certmesh、logboat、gopaste 八个 I5 链路跳仍全部为明确标注的进程内合同替身，不是八跳链路使用的真实服务进程。
- 多故障指同一实验内同时在多个合同替身跳注入 503，并由脚本按链路顺序逐跳修复；故障注入与清除都由排练脚本完成，platoon 重派任务以组织脚本交付 `i5-netlink-repair` 记录修复收口。
- 合同替身实现了 I2 的 `/healthz`、Prometheus 文本 `/metrics`、`/version`、`/api/trace/tail` 与链路动作，并写入 `netlink.hop.start` / `netlink.hop.end` / `netlink.hop.failed` / `audit.chain` / `audit.fault` / `netlink.redispatch` 事件；这些结果只证明 platoon 侧重派、级联推进与 tracekit 链路契约，不证明真实网络服务的转发、证书签发、审计或分享能力。
- 本次不是真实集群故障注入，也不是真实八项目或 15 项目全量真实联调；quicktunnel、certmesh、logboat、gopaste 仍处于设计阶段。
- 本轮不宣称 I5 网络全家桶已在真实八项目或真实集群完成，不宣称 15 个项目全量真实联调完成，也不创建 tag 或修改版本号。
- 汇总：组件模式 platoon=python_subprocess；quicktunnel=contract_double；cake-control=contract_double；tun-cake=contract_double；fwdstack=contract_double；certwarden=contract_double；certmesh=contract_double；logboat=contract_double；gopaste=contract_double；耗时 1.2s。
