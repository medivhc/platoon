# P86 · G-INT 故障注入闭环排练报告

> 生成时间：2026-12-19 13:34:07 CST
> 分支 / 提交：`p86-gint-rehearsal` / `b4ca640`
> 环境：Python 3.13.5，Linux 5.15.0-139-generic
> 命令：`python scripts/gint_rehearsal.py --watchtower /tmp/opencode/p86-bin/watchtower --nexus-ui /tmp/opencode/p86-bin/nexus-ui --floweye /tmp/opencode/p86-bin/floweye --require-real --report docs/acceptance/p86-gint-rehearsal.md --json`
> 结论：**通过**（9/9）

## 组件模式

| 组件 | 模式 | 说明 |
| --- | --- | --- |
| platoon | `python_subprocess` | python -m platoon serve (real HTTP + trace) |
| floweye | `real_binary` | /tmp/opencode/p86-bin/floweye |
| watchtower-go | `real_binary` | /tmp/opencode/p86-bin/watchtower |
| nexus-ui | `real_binary` | /tmp/opencode/p86-bin/nexus-ui |

## 检查明细

| # | 阶段 | 检查 | 实际 | 结果 |
| --- | --- | --- | --- | --- |
| 1 | 准备 | 真实 platoon、目标服务、巡检器与看板启动并完成健康基线 | registry=registry.md; platoon=python_subprocess; floweye=real_binary; watchtower-go=real_binary; nexus-ui=real_binary | 通过 |
| 2 | 探测发现 | watchtower 连续失败达到阈值并判定目标异常 | consecutive_failures=2; failed_probes=2; redispatch_events=1 | 通过 |
| 3 | platoon 重派 | watchtower 调用 POST /api/redispatch 并收到 202 | work_package=watchtower:floweye; status=202; attempts=1 | 通过 |
| 4 | trace 定位 | platoon /api/trace/tail 可定位重派事件、trace id 与任务 | http=200; trace=0xe1be46c5c440ec72; task=t1; events=1 | 通过 |
| 5 | nexus-ui 故障可见 | 故障期间看板显示目标异常且可看到 platoon.redispatch trace | target_status=down; healthy=False; summary_unhealthy=1; html=200 | 通过 |
| 6 | 重派修复 | platoon 重派任务执行并交付修复结果 | task=t1; state=succeeded; artifact=gint-repair | 通过 |
| 7 | platoon 收口 | platoon 指标只记录一条重派任务且已成功收口 | http=200; tasks_total=1; non_terminal=0; succeeded=1 | 通过 |
| 8 | 修复与防重派 | 目标恢复后失败清零且同一故障不再重复重派 | before_redispatch=True; consecutive_failures=0; redispatch_total=1; ok_probes=3 | 通过 |
| 9 | nexus-ui 修复可见 | 修复后看板全健康且 trace 仍可回溯重派事件 | target_status=ok; healthy=True; summary={'total': 2, 'healthy': 2, 'unhealthy': 0, 'degraded': 0, 'errors': 0}; html=200 | 通过 |

## 边界与未宣称项

- 故障由排练脚本注入：目标为合同替身时 `/healthz` 模拟 503；指定真实 `--floweye` 时由脚本停止并重启目标进程。`watchtower-go` 当前没有内置故障注入命令，其被真实演练的职责是探测发现、阈值判定与调用 `POST /api/redispatch`。
- 目标恢复（修复动作）同样由排练脚本执行；重派任务以组织脚本交付 `gint-repair` 记录修复结果，用于验证“重派 → 修复收口 → 巡检恢复”的链路，不宣称 platoon 实际操控了 floweye 进程。
- 临时注册表只包含本次参与 HTTP 聚合的 platoon 与目标服务；`watchtower-go` 与 `nexus-ui` 是编排组件，不作为被探测服务写入该临时注册表。
- 本轮不宣称 15 个项目全部真实联调完成，也不替代真实集群故障注入；结论仅覆盖上表标注的组件模式与本报告列出的检查项。
- 汇总：组件模式 platoon=python_subprocess；floweye=real_binary；watchtower-go=real_binary；nexus-ui=real_binary；耗时 0.7s。
