# P88 · I5 网络全家桶链路排练报告

> 生成时间：2026-12-19 17:55:08 CST
> 分支 / 提交：`p88-next` / `235fdea`
> 环境：Python 3.13.5，Linux 5.15.0-139-generic
> 命令：`python scripts/i5_netlink_rehearsal.py --contract-doubles --tun-cake /tmp/opencode/p88-bin/tun-cake --require-real --report docs/acceptance/p88-i5-tun-cake-check-report.md --json`
> 结论：**通过**（9/9）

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
| tun-cake-netlink-check | `real_binary` | /tmp/opencode/p88-bin/tun-cake netlink check -json |

## 链路参数

- chain id：`i5-netlink`
- 主 trace id：`0x18f29f137f148fe7`
- 修复重放 trace id：`0x18f29f1386793227`
- 注入故障跳：`certmesh`
- 重派任务：`t1`
- tun-cake netlink 检查：`real_binary`

## 检查明细

| # | 阶段 | 检查 | 实际 | 结果 |
| --- | --- | --- | --- | --- |
| 1 | 准备 | 真实 platoon 与八个 I5 合同替身启动并完成健康基线 | registry=i5-registry.json; hops=8/8; platoon=python_subprocess; eight_services=contract_double | 通过 |
| 2 | 链路执行 | 八跳按顺序完成隧道、策略、整形、转发、证书、审计与分享 | hops=8/8; chain=i5-netlink; failed_hop=-; tunnel=tunnel://public-edge/quicktunnel; share=share://paste/i5-artifact; error=- | 通过 |
| 3 | trace 串联 | 八跳 tracekit 事件共享同一 trace id 与 chain id | hops_with_trace=8/8; events=17; trace=0x18f29f137f148fe7; chain=i5-netlink; tun_cake_check=PASS | 通过 |
| 4 | 故障注入 | 指定跳返回 503，链路停在故障跳并写入 audit.fault | fault_hop=certmesh; health=503; completed=5; failed_hop=certmesh; audit_fault_events=1 | 通过 |
| 5 | platoon 重派 | 脚本调用真实 POST /api/redispatch 并收到 202 | work_package=i5:certmesh; status=202; task=t1 | 通过 |
| 6 | trace 定位 | platoon trace 与 logboat netlink.redispatch 可按 chain id 串联 | platoon_http=200; event=platoon.redispatch; trace=0xc0c2e956653f65; task=t1; netlink_redispatch=1 | 通过 |
| 7 | 重派收口 | platoon 重派任务执行并交付 i5-netlink-repair | task=t1; state=succeeded; artifact=i5-netlink-repair | 通过 |
| 8 | 修复重放 | 故障解除后八跳重放成功且 platoon 只收口一次重派 | hops=8/8; failed_hop=-; tasks_total=1; non_terminal=0; succeeded=1; redispatch_events=1; error=- | 通过 |
| 9 | 全链收口 | 八跳恢复全健康且重派 trace 仍可回溯 | healthy=8/8; platoon_http=200; redispatch_trace_events=1; logboat_events=8 | 通过 |

## 边界与未宣称项

- 本次真实组件：`platoon serve`（真实子进程 HTTP + tracekit），以及真实 `tun-cake` 二进制执行的 `netlink check`（仅验证八跳健康、Prometheus 指标与共享 trace 文件契约，tun-cake 跳本身仍为合同替身）；quicktunnel、cake-control、tun-cake、fwdstack、certwarden、certmesh、logboat、gopaste 八个 I5 网络服务仍全部为明确标注的进程内合同替身，不是真实服务进程。
- 合同替身实现了 I2 的 `/healthz`、Prometheus 文本 `/metrics`、`/version`、`/api/trace/tail` 与链路动作，并写入 `netlink.hop.start` / `netlink.hop.end` / `audit.chain` / `audit.fault` / `netlink.redispatch` 事件；这些结果只证明 platoon 侧重派、tracekit 链路与 tun-cake `netlink check` 解析契约，不证明各真实网络服务的转发、证书签发、审计或分享能力。
- quicktunnel、certmesh、logboat、gopaste 当前仍是设计阶段，fwdstack 转发 daemon 与 cake-control 上游接线仍未完成；本轮不宣称 I5 网络全家桶已在真实集群或真实八项目上完成，也不宣称 15 个项目全量真实联调完成。
- 故障由排练脚本在指定跳的合同替身上注入（链路动作返回 503），修复动作同样由脚本清除故障；platoon 重派任务以组织脚本交付 `i5-netlink-repair` 记录修复收口。
- 汇总：组件模式 platoon=python_subprocess；quicktunnel=contract_double；cake-control=contract_double；tun-cake=contract_double；fwdstack=contract_double；certwarden=contract_double；certmesh=contract_double；logboat=contract_double；gopaste=contract_double；tun-cake-netlink-check=real_binary；耗时 0.6s。
