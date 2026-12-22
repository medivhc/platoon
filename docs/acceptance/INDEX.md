# 验收矩阵

本文件由 `python tools/acceptance_matrix.py --write` 从 `docs/acceptance/*.md`
生成，`python tools/acceptance_matrix.py --check` 在 CI 中校验，请勿手改。

当前共 **149** 篇记录，其中 **124** 篇带日期字段。
新增记录后重新生成，矩阵会按文件名排序并逐篇链接。

| 记录 | 分支 | 基线 | 日期 | 摘要 |
| --- | --- | --- | --- | --- |
| [`P61.md`](P61.md) | `p61-accept-bench` | `4911658` | 2026-12-13 | — |
| [`i1-orchestrate.md`](i1-orchestrate.md) | — | — | — | — |
| [`p-next-accept.md`](p-next-accept.md) | `p-next-accept` | `0ad1bf8` | 2026-12-14 | — |
| [`p-next-regression.md`](p-next-regression.md) | `p-next-regression` | `0ad1bf8` | 2026-12-14 | — |
| [`p101-kb-version-conflict.md`](p101-kb-version-conflict.md) | `p101-next` | `b911059` | 2026-12-20 | 能力补齐（FEATURES.md `F-STATE-003`，此前标记为 `[后续]` 且无实现、无测试） |
| [`p102-model-tiers.md`](p102-model-tiers.md) | `p102-next` | `d7152b5` | 2026-12-20 | — |
| [`p103-par-soak.md`](p103-par-soak.md) | `p100-par-soak` | — | 2026-12-20 | 全量 pytest 基线核对、长稳/重派循环轮次核对、单用例资源峰值复核与文档索引同步 |
| [`p104-task-priority.md`](p104-task-priority.md) | `p103-next` | `ad86cb5` | 2026-12-21 | — |
| [`p105-par-soak.md`](p105-par-soak.md) | `p103-par-soak` | `acec520` | 2026-12-21 | 长稳回归轮次扩展、全量 pytest 基线核对、最慢用例优化与资源峰值记录 |
| [`p106-par-acceptance.md`](p106-par-acceptance.md) | `p106-par-acceptance` | `ee30aa0` | 2026-12-21 | CLI/HTTP/协作请求路径外部走查、长稳与资源实测、问题分级及 P2 修复 |
| [`p106-par-docs.md`](p106-par-docs.md) | `p101-par-docs` | `b911059` | 2026-12-20 | CLI/UX 文档刷新、自动生成参考文档、验收矩阵与文档一致性测试 |
| [`p107-org-template.md`](p107-org-template.md) | `p106-next` | `df10d65` | 2026-12-21 | 组织模板生成子命令契约、错误路径、TDD 与文档同步 |
| [`p108-agent-idle-sleep.md`](p108-agent-idle-sleep.md) | `p108-next` | `ca1eb95` | 2026-12-21 | 能力补齐（FEATURES.md `F-LIFE-002`，此前标记为 `[后续]` 且无实现、无测试） |
| [`p109-collab-request.md`](p109-collab-request.md) | `p107-next` | `ca1eb95` | 2026-12-21 | V2 能力补齐（`FEATURES.md` `F-COLLAB-001` 平级协作请求） |
| [`p11-python-matrix.md`](p11-python-matrix.md) | `p11-release-e2e` | `4905f81` | 2026-12-12 | — |
| [`p11-release-e2e.md`](p11-release-e2e.md) | `p58-ga-acceptance` | — | — | — |
| [`p110-capability-discovery.md`](p110-capability-discovery.md) | `p110-next` | `3370c8d` | 2026-12-21 | V2 能力补齐（`FEATURES.md` `F-COLLAB-002` 按能力找人） |
| [`p110-experience-deposition.md`](p110-experience-deposition.md) | `p109-next` | `3370c8d` | 2026-12-21 | 能力补齐（FEATURES.md `F-EVO-001`，此前标记为 `[V2]` 且无实现、无测试） |
| [`p110-par-acceptance.md`](p110-par-acceptance.md) | `p110-par-acceptance` | `3370c8d` | 2026-12-21 | 外部产品验收（CLI/HTTP/生命周期/协作请求全链路走查、边界分级与全量回归） |
| [`p111-evolution-proposals.md`](p111-evolution-proposals.md) | `p111-next` | `428f0e0` | 2026-12-21 | 能力补齐（FEATURES.md `F-EVO-002`，此前标记为 `[V2]` 且无实现、无测试） |
| [`p13-onboarding.md`](p13-onboarding.md) | `p13-onboarding` | `51fa587` | — | — |
| [`p13-test-infra.md`](p13-test-infra.md) | `p13-test-infra` | — | 2026-12-12 | — |
| [`p14-p3-loop.md`](p14-p3-loop.md) | `p14-p3-loop` | `330e812` | 2026-12-12 | — |
| [`p15-release-audit.md`](p15-release-audit.md) | `p15-release-audit` | `dd3fea5` | 2026-12-12 | — |
| [`p16-ux-polish.md`](p16-ux-polish.md) | `p16-ux-polish` | `3140f13` | 2026-12-12 | — |
| [`p18-release-audit.md`](p18-release-audit.md) | `p18-release-audit` | `fff73af` | 2026-12-12 | — |
| [`p19-docs-iteration.md`](p19-docs-iteration.md) | `p19-docs-iteration` | `e4bf87d` | 2026-12-12 | — |
| [`p27-user-journey.md`](p27-user-journey.md) | `p-next-accept` | — | — | — |
| [`p28-journey-hardening.md`](p28-journey-hardening.md) | `w28-journey-hardening` | `8f94279` | — | — |
| [`p29-bench-docs.md`](p29-bench-docs.md) | `p29-bench-docs` | `8b60071` | 2026-12-13 | — |
| [`p3-cli.md`](p3-cli.md) | — | `6b3ec9c` | — | — |
| [`p3-stage2.md`](p3-stage2.md) | — | `a8ac696` | — | — |
| [`p30-docsite.md`](p30-docsite.md) | `p30-docsite` | `a9b544e` | 2026-12-13 | — |
| [`p31-release-drill.md`](p31-release-drill.md) | `p31-release-drill` | `3bf1625` | 2026-12-13 | — |
| [`p32-contract-bench.md`](p32-contract-bench.md) | `p32-contract-bench` | `6542e1b` | 2026-12-13 | e2e harness 契约覆盖、性能基准常态化、文档与计数同步 |
| [`p33-cli-contract.md`](p33-cli-contract.md) | `p33-cli-contract` | — | 2026-12-13 | — |
| [`p34-error-ergonomics.md`](p34-error-ergonomics.md) | `p34-error-ergonomics` | `1850995` | 2026-12-13 | — |
| [`p35-installer-robust.md`](p35-installer-robust.md) | `p35-installer-robust` | `a686aef` | 2026-12-13 | — |
| [`p36-error-journey.md`](p36-error-journey.md) | `p36-error-journey` | `a686aef` | 2026-12-13 | — |
| [`p37-robustness-iter.md`](p37-robustness-iter.md) | `p37-robustness-iter` | `1c73ee6` | 2026-12-13 | — |
| [`p39-audit-perf.md`](p39-audit-perf.md) | `p39-audit-perf` | `1c73ee6` | 2026-12-13 | — |
| [`p40-release-readiness.md`](p40-release-readiness.md) | `p40-release-readiness` | `a5225ea` | 2026-12-13 | — |
| [`p41-perf-bench.md`](p41-perf-bench.md) | `p41-perf-bench` | `a5225ea` | 2026-12-13 | — |
| [`p43-docs-consistency.md`](p43-docs-consistency.md) | `p43-docs-consistency` | `18872ee` | 2026-12-13 | — |
| [`p43-p36-robustness.md`](p43-p36-robustness.md) | `p43-p36-robustness` | `17bd9d5` | 2026-12-13 | — |
| [`p44-org-roles.md`](p44-org-roles.md) | `p44-org-roles` | `17bd9d5` | 2026-12-13 | — |
| [`p45-members-ux.md`](p45-members-ux.md) | `p45-members-ux` | `64d16d5` | 2026-12-13 | — |
| [`p46-members-e2e.md`](p46-members-e2e.md) | `p-next-accept` | — | — | — |
| [`p47-parallel-docs.md`](p47-parallel-docs.md) | `p47-parallel-docs` | `497c289` | 2026-12-13 | — |
| [`p48-acceptance-iter.md`](p48-acceptance-iter.md) | `p48-acceptance-iter` | `c983b3b` | 2026-12-13 | — |
| [`p48-docs-iter.md`](p48-docs-iter.md) | `p48-docs-iter` | `78077b4` | 2026-12-13 | — |
| [`p49-ga-rc.md`](p49-ga-rc.md) | `p49-ga-rc` | `65e82b8` | 2026-12-13 | 已合入的成员管理闭环（P45/P46/P48）做发布前回归；核对 README |
| [`p50-release-finalize.md`](p50-release-finalize.md) | `p50-release-finalize` | `78077b4` | 2026-12-13 | 定稿版本号与 CHANGELOG（覆盖 P43～P49）；逐项核对安装器、CLI 帮助与 README |
| [`p50-ux-docs.md`](p50-ux-docs.md) | `p50-ux-docs` | `78077b4` | 2026-12-13 | — |
| [`p51-approvals-reason.md`](p51-approvals-reason.md) | `p51-approvals-reason` | `dd07662` | 2026-12-13 | — |
| [`p51-docs-sync.md`](p51-docs-sync.md) | `p51-docs-sync` | `dd07662` | 2026-12-13 | — |
| [`p51-replay-stability.md`](p51-replay-stability.md) | `p51-replay-stability` | `dd07662` | 2026-12-13 | 修复 W-73 稳定性复测记录的 `compare()` 偶发竞态，并补一条确定性回归。 |
| [`p52-stability-iter.md`](p52-stability-iter.md) | `p52-stability-iter` | `9b4ca4c` | 2026-12-13 | 扩展回放稳定性覆盖，修复时钟跳变误判与临时目录残留。 |
| [`p54-bench-refresh.md`](p54-bench-refresh.md) | `p54-bench-refresh` | `8d5d695` | 2026-12-13 | — |
| [`p54-refactor-iter.md`](p54-refactor-iter.md) | `p54-refactor-iter` | `8d5d695` | 2026-12-13 | — |
| [`p55-bench-refresh.md`](p55-bench-refresh.md) | `p55-bench-refresh` | `4520b65` | 2026-12-13 | — |
| [`p56-release-ops.md`](p56-release-ops.md) | `p56-release-ops` | `b3308fe` | 2026-12-13 | — |
| [`p57-approval-api-rc.md`](p57-approval-api-rc.md) | `p57-approval-api-rc` | `6542e1b` | 2026-12-13 | — |
| [`p58-e2e-suite.md`](p58-e2e-suite.md) | `p-next-accept` | — | — | — |
| [`p58-ga-acceptance.md`](p58-ga-acceptance.md) | `p58-ga-acceptance` | `2793cf7` | 2026-12-13 | 只加固 `scripts/members_e2e.py`、`scripts/journey_e2e.py`、 |
| [`p59-release-finalize.md`](p59-release-finalize.md) | `p59-release-finalize` | `f188a7a` | 2026-12-13 | — |
| [`p60-post-release.md`](p60-post-release.md) | `p60-post-release` | `7b586ec` | 2026-12-13 | — |
| [`p60-ux-docs-iter.md`](p60-ux-docs-iter.md) | `p60-ux-docs-iter` | `7b586ec` | 2026-12-13 | — |
| [`p62-perf-guard.md`](p62-perf-guard.md) | `p62-perf-guard` | `b3e7518` | 2026-12-13 | — |
| [`p62-ux-walkthrough.md`](p62-ux-walkthrough.md) | `p62-ux-walkthrough` | `e6a2573` | 2026-12-13 | — |
| [`p63-contract-audit.md`](p63-contract-audit.md) | `p63-contract-audit` | `b3e7518` | 2026-12-13 | — |
| [`p63-release-hardening.md`](p63-release-hardening.md) | `p63-release-hardening` | `b5fb7a6` | 2026-12-13 | — |
| [`p64-monitor-metrics.md`](p64-monitor-metrics.md) | `p64-monitor-metrics` | `c22f7d9` | 2026-12-14 | 审批 HTTP 错误语义回归、内置监控指标 API 与面板、`docs/OPS.md`、3×5 基准刷新 |
| [`p64-par-bench.md`](p64-par-bench.md) | `p64-par-bench` | `46817c9` | 2026-12-14 | — |
| [`p64-par-docs.md`](p64-par-docs.md) | `p64-par-docs` | `46817c9` | 2026-12-14 | 只按 README、`docs/QUICKSTART.md`、`docs/tutorial/` 与用户指南的公开说明， |
| [`p65-acceptance.md`](p65-acceptance.md) | `p65-acceptance` | `34ef417` | 2026-12-14 | Python API（`launch` / `submit` / `takeover` / `replay` / `compare`）、HTTP API |
| [`p65-par-board.md`](p65-par-board.md) | `p65-par-board` | `1f765b3` | 2026-12-14 | — |
| [`p65-par-ux.md`](p65-par-ux.md) | `p65-par-ux` | `c22f7d9` | 2026-12-14 | 对照最新 `main`，按 README、QUICKSTART 与五篇新手教程从全新 venv 复走安装、首跑、 |
| [`p66-cli-api-acceptance.md`](p66-cli-api-acceptance.md) | `p66-w13-acceptance` | `d36f106` | 2026-12-14 | 成员邀请 → 接受 → 角色变更 → 审批 → 回放的 CLI 与 HTTP 全链路，按产品使用者视角 |
| [`p67-remote-approval-cli.md`](p67-remote-approval-cli.md) | `p67-takeover` | `46817c9` | 2026-12-14 | 把 P66 验收记录的 P66-05（顶层 CLI 没有 `takeover` 命令）补成可用的远程审批 |
| [`p69-mainline-iter.md`](p69-mainline-iter.md) | `p69-mainline-iter` | `1f765b3` | 2026-12-14 | 安装后 CLI 完整旅程回归（安装 → 运行 → 错误路径）、P65 已知 P2 中的两项安全收敛 |
| [`p69-perf-bench.md`](p69-perf-bench.md) | `p69-perf-bench` | `1f765b3` | 2026-12-14 | — |
| [`p70-alerts-ux.md`](p70-alerts-ux.md) | `p70-alerts-ux` | `e59a77f` | 2026-12-14 | — |
| [`p70-docs-screenshots.md`](p70-docs-screenshots.md) | — | — | — | — |
| [`p70-docs.md`](p70-docs.md) | `p70-docs` | `d51c99c` | 2026-12-14 | — |
| [`p70-perf.md`](p70-perf.md) | `p70-perf` | `e59a77f` | 2026-12-14 | — |
| [`p71-load-iter.md`](p71-load-iter.md) | `p71-load-iter` | `d7618fa` | 2026-12-14 | — |
| [`p75-refactor.md`](p75-refactor.md) | `p75-refactor` | `e59a77f` | 2026-12-14 | — |
| [`p76-harness-api-dedup.md`](p76-harness-api-dedup.md) | `p76-harness-api-dedup` | `c906eb6` | 2026-12-14 | — |
| [`p76-ops-ux.md`](p76-ops-ux.md) | `p76-ops-ux` | `c906eb6` | 2026-12-14 | — |
| [`p76-perf.md`](p76-perf.md) | `p76-perf` | `c906eb6` | 2026-12-14 | — |
| [`p77-stability.md`](p77-stability.md) | `p77-iter` | `74fc8ab` | 2026-12-14 | — |
| [`p78-i1-orchestrate.md`](p78-i1-orchestrate.md) | `p78-i1-orchestrate` | `6aeacbd` | 2026-12-14 | — |
| [`p82-i2-standard-interfaces.md`](p82-i2-standard-interfaces.md) | `p82-i2-standard-interfaces` | `b396c6a` | 2026-12-19 | — |
| [`p82-par-stability.md`](p82-par-stability.md) | `p82-par-stability` | `b396c6a` | 2026-12-19 | 并行线验收 / 文档 / 长稳迭代（不改产品行为） |
| [`p83-xplat-macos.md`](p83-xplat-macos.md) | `p83-xplat-macos` | `b396c6a` | 2026-12-19 | — |
| [`p84-i3-redispatch.md`](p84-i3-redispatch.md) | `p84-i3-redispatch` | `b8d38b6` | 2026-12-19 | — |
| [`p84-par-stability.md`](p84-par-stability.md) | `p84-par-stability` | `b8d38b6` | 2026-12-19 | 并行线长稳回归 / 测试支撑审计 / 文档计数对齐（不改产品行为） |
| [`p85-install-venv-fail-fast.md`](p85-install-venv-fail-fast.md) | `p85-install-venv` | `aebb40d` | 2026-12-19 | `install.sh` 的 venv/ensurepip 前置探测、发行版错误提示、2 条回归测试、文档同步与主线测试支撑恢复 |
| [`p85-par-stability.md`](p85-par-stability.md) | `p85-par-stability` | `aebb40d` | 2026-12-19 | 并行线长稳/回放回归、P84 新接口覆盖、全量基线耗时采样（不改产品行为） |
| [`p86-gint-rehearsal.md`](p86-gint-rehearsal.md) | `p86-gint-rehearsal` | — | — | — |
| [`p86-gint.md`](p86-gint.md) | `p86-gint-rehearsal` | `b4ca640` | 2026-12-19 | — |
| [`p86-par-stability.md`](p86-par-stability.md) | `p86-par-stability` | `b4ca640` | 2026-12-19 | 并行线长稳/回放回归、P85 新接口覆盖、全量基线耗时采样（不改产品行为） |
| [`p87-i5-netlink-rehearsal.md`](p87-i5-netlink-rehearsal.md) | `p87-i5-network-family` | — | — | — |
| [`p87-i5-netlink.md`](p87-i5-netlink.md) | `p87-i5-network-family` | `6a79b6f` | 2026-12-19 | — |
| [`p87-par-bench.md`](p87-par-bench.md) | `p87-par-bench` | `8963435` | 2026-12-19 | 并行线性能基线采样与长稳回归扩轮次（不改产品行为） |
| [`p87-par-stability.md`](p87-par-stability.md) | `p87-par-stability` | `6a79b6f` | 2026-12-19 | 并行线长稳/回放回归、G-INT 排练链路覆盖、全量基线耗时采样（不改产品行为） |
| [`p88-i5-tun-cake-check-report.md`](p88-i5-tun-cake-check-report.md) | `p88-next` | — | — | — |
| [`p88-i5-tun-cake-check.md`](p88-i5-tun-cake-check.md) | `p88-next` | `235fdea` | 2026-12-19 | — |
| [`p88-par-soak.md`](p88-par-soak.md) | `p88-par-soak` | `235fdea` | 2026-12-19 | 并行线长稳回归扩轮次、全量基线核对与文档计数同步（不改产品行为） |
| [`p89-i5-service-probes-report.md`](p89-i5-service-probes-report.md) | `p89-next` | — | — | — |
| [`p89-i5-service-probes.md`](p89-i5-service-probes.md) | `p89-next` | `f26fee4` | 2026-12-19 | — |
| [`p89-par-soak.md`](p89-par-soak.md) | `p89-par-soak` | `f26fee4` | 2026-12-19 | 并行线长稳回归扩轮次、全量基线核对、最慢用例持续优化与文档计数同步 |
| [`p9-launch-pack.md`](p9-launch-pack.md) | — | `7c6e93f` | — | — |
| [`p90-i5-fwdstack-probe-report.md`](p90-i5-fwdstack-probe-report.md) | `p90-next` | — | — | — |
| [`p90-i5-fwdstack-probe.md`](p90-i5-fwdstack-probe.md) | `p90-next` | `1972f6c` | 2026-12-19 | — |
| [`p90-par-soak.md`](p90-par-soak.md) | `p90-par-soak` | `1972f6c` | 2026-12-19 | 并行线长稳回归扩轮次、全量基线核对、慢用例持续优化与文档计数同步 |
| [`p91-i5-boundary-probes-report.md`](p91-i5-boundary-probes-report.md) | `p91-next` | — | — | — |
| [`p91-i5-boundary-probes.md`](p91-i5-boundary-probes.md) | `p91-next` | `75894ac` | 2026-12-19 | — |
| [`p91-par-soak.md`](p91-par-soak.md) | `p91-par-soak` | `75894ac` | 2026-12-19 | 并行线长稳回归扩轮次、全量基线核对、慢用例持续优化与文档计数同步 |
| [`p92-i5-tracekit-probe-report.md`](p92-i5-tracekit-probe-report.md) | `p92-next` | — | — | — |
| [`p92-i5-tracekit-probe.md`](p92-i5-tracekit-probe.md) | `p92-next` | `de13c4b` | 2026-12-19 | — |
| [`p92-par-soak.md`](p92-par-soak.md) | `p92-par-soak` | `de13c4b` | 2026-12-19 | 并行线长稳回归扩轮次、全量基线核对、慢用例持续优化与文档计数同步 |
| [`p93-i5-fault-matrix-report.md`](p93-i5-fault-matrix-report.md) | `p93-next` | — | — | — |
| [`p93-i5-fault-matrix.md`](p93-i5-fault-matrix.md) | `p93-next` | `66b2de4` | 2026-12-20 | — |
| [`p93-par-soak.md`](p93-par-soak.md) | `p93-par-soak` | `66b2de4` | 2026-12-20 | 并行线长稳回归扩轮次、全量基线核对、慢用例持续优化与文档计数同步 |
| [`p94-i5-trace-boundary-report.md`](p94-i5-trace-boundary-report.md) | `p94-next` | — | — | — |
| [`p94-i5-trace-boundary.md`](p94-i5-trace-boundary.md) | `p94-next` | `b32ab14` | 2026-12-20 | — |
| [`p94-par-soak.md`](p94-par-soak.md) | `p94-par-soak` | `b32ab14` | 2026-12-20 | 并行线长稳回归扩轮次、全量基线核对、慢用例持续优化与文档计数同步 |
| [`p95-i5-trace-contract-report.md`](p95-i5-trace-contract-report.md) | `p95-next` | — | — | — |
| [`p95-i5-trace-contract.md`](p95-i5-trace-contract.md) | `p95-next` | `d8c0a60` | 2026-12-20 | — |
| [`p95-par-soak.md`](p95-par-soak.md) | `p95-par-soak` | `d8c0a60` | 2026-12-20 | 并行线长稳回归扩轮次、全量基线核对、I5 故障矩阵并行负载偶发失败加固与文档索引同步 |
| [`p96-i5-tracekit-matrix-report.md`](p96-i5-tracekit-matrix-report.md) | `p96-next` | — | — | — |
| [`p96-i5-tracekit-matrix.md`](p96-i5-tracekit-matrix.md) | `p96-next` | `d715d53` | 2026-12-20 | — |
| [`p96-par-soak.md`](p96-par-soak.md) | `p96-par-soak` | `d715d53` | 2026-12-20 | 长稳回归轮次扩展、全量 pytest 基线核对、最慢用例复核与文档索引同步 |
| [`p97-i5-multifault-cascade-report.md`](p97-i5-multifault-cascade-report.md) | `p97-next-r3` | — | — | — |
| [`p97-i5-multifault-cascade.md`](p97-i5-multifault-cascade.md) | `p97-next-r3` | `e00bf5d` | 2026-12-20 | — |
| [`p97-par-soak.md`](p97-par-soak.md) | `p97-par-soak` | `5b8345f` | 2026-12-20 | 长稳回归轮次扩展、全量 pytest 基线核对、八跳矩阵并发度调优与文档索引同步 |
| [`p98-par-soak.md`](p98-par-soak.md) | `p98-par-soak` | `cb10b35` | 2026-12-20 | 长稳回归轮次扩展、全量 pytest 基线核对、最慢用例复核与文档索引同步 |
| [`stage3-replay-compare.md`](stage3-replay-compare.md) | — | `fd7d17a` | — | — |
| [`w17-install-smoke.md`](w17-install-smoke.md) | — | — | — | — |
| [`w17-release.md`](w17-release.md) | `w17-release` | `35e8beb` | 2026-12-12 | — |
| [`w18-install-real.md`](w18-install-real.md) | `w18-post-release` | `b70c64f` | 2026-12-12 | — |
| [`w40-platforms.md`](w40-platforms.md) | `w40-cross` | `971ab21` | 2026-12-12 | — |
| [`w53-cli.md`](w53-cli.md) | `w53-cli` | `bed81a9` | 2026-12-12 | — |
| [`w73-testinfra-retest.md`](w73-testinfra-retest.md) | `w73-testinfra` | `3c04d85` | 2026-12-13 | — |
| [`w80-release-rehearsal.md`](w80-release-rehearsal.md) | `w80-phase2` | `c1986ab` | 2026-12-13 | — |
| [`w81-org-roles.md`](w81-org-roles.md) | `w81-org-roles` | `ccd0b3e` | 2026-12-13 | — |
| [`w82-ga-v3.md`](w82-ga-v3.md) | `w82-ga-v3` | `3140f13` | 2026-12-13 | — |
