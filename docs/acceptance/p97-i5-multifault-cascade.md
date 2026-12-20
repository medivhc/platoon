# P97 · I5 多故障级联注入排练验收记录（`p97-next-r3`）

- 分支：`p97-next-r3`（基于 `origin/main@e00bf5d`，独立 worktree，不修改或推送 `main`）
- 日期：2026-12-20
- 对应 epic：issue #53 / `docs/INTEGRATION.md` 的 I5（网络全家桶链路与 tracekit 故障定位）
- 关联报告：[`docs/acceptance/p97-i5-multifault-cascade-report.md`](p97-i5-multifault-cascade-report.md)

## 背景与剩余场景

P93 八跳故障矩阵只把“逐一隔离的单故障注入”扩成八次独立子排练：每跳各自一个新临时
环境、新 `platoon serve` 进程、只注入一个 503 故障。真实排障场景里常见的是**同一链路
同时有多处故障**，修复一处后链路继续推进、撞上下一个故障，需要再次定位与重派；这条
“多故障 + 级联推进”路径此前没有任何脚本或断言覆盖。

上一轮 `p97-next-r2` 曾提交 `scripts/i5_multifault_rehearsal.py`，但该脚本并不启动任何
子进程：它把 `total=8`、`passed=8`、trace id、每跳 hop 事件数、重派 trace 与报告结论
全部写死在 `_json_summary()` 的字典里，测试断言也只是读这个字典。整支因此判废并重做。

本轮补齐的真实能力：

- 在**同一个**真实 `python -m platoon serve` 子进程与同一组八个合同替身上同时注入多个
  503 故障；
- 按八跳链路顺序逐跳定位、真实 `POST /api/redispatch` 重派、收口
  `i5-netlink-repair`、清除该跳故障后以**新的 attempt trace** 重跑链路，验证链路真的
  越过已修复跳并推进到下一个故障跳；
- 全部故障清除后以新的修复重放 trace 完成八跳，并核对 platoon 重派任务数恰好等于
  故障跳数、每条重派事件可按工作包与任务 ID 回溯、各 trace 互不重叠。

## 交付内容

- `scripts/i5_multifault_rehearsal.py`（重写，无预置结果）：
  - 通过 `importlib` 加载 `scripts/i5_netlink_rehearsal.py`，**复用**其
    `PlatoonServer`（真实 `python -m platoon serve` 子进程、listening 日志确认、
    `/healthz` 探活与端口抢占重试）、`HopDouble`（八个合同替身）、`_run_chain`、
    `_tail_events`、`_http_request`、`_write_registry`、`_wait_until`、`_terminate`
    与 `Check` 数据结构，不复制、也不伪造任何链路结果；
  - `--fault-hops` 至少两个、按八跳链路顺序归一化，重复项/未知跳/单跳都在写报告前
    以退出码 `1` 明确拒绝（不落报告、不输出 traceback）；
  - 检查序列全部由真实观测驱动：准备（子进程 pid/listening/health）→ 基线八跳 →
    多故障注入（多个 503、其余跳 200）→ 逐跳「故障定位 / 重派 / 重派收口」→
    级联推进 → 逐跳重派收口 → 全链修复重放 → 全链收口；
  - `_attempt_evidence` 逐条核对每次 attempt trace 的 hop 事件序列：故障跳之前的跳
    `start/end`、故障跳仅 `netlink.hop.failed`（`status=503`）、其后跳零事件，总 hop
    事件严格为 `2 * 故障跳索引 + 1`；`_replay_evidence` 核对修复重放 trace 八跳各
    `start/end`、共 16 条且无 failed；
  - 组织脚本为 `pm` 提供 8 个 `deliver` 回合（`MAX_FAULT_HOPS`），让每个故障跳的重派
    任务都能真实进入 `succeeded` 并交付 `i5-netlink-repair`，而不是靠等待超时掩盖；
  - JSON 摘要输出 `serve`（pid / base_url / health / listening / log）、
    `fault_hops`、`baseline_trace_id`、`attempt_trace_ids`、`redispatch_trace_ids`、
    `task_ids`、`work_packages`、`attempts`（含 `trace_evidence`）、
    `metrics_tasks`、`replay_evidence`、`chain_trace_separation_ok` 与
    `redispatch_trace_isolated`；
  - 报告新增“级联明细”表（故障跳 / 跳序 / attempt trace / 已完成跳 / 停在第几跳 /
    503 健康 / audit.fault / 重派 trace / 任务 / 交付 + hop 事件计数）与未宣称边界。
- `tests/acceptance/test_i5_multifault_rehearsal.py`（新增 3 条，全部只跑子进程）：
  - 主用例 `--fault-hops certmesh,quicktunnel`：断言输入乱序仍按链路顺序处理、真实
    子进程证据（pid>0、listening、health=200）、八个跳全部 `contract_double`、
    逐跳 `completed_count` 为 `0/5`、每跳 `health_status=503`、`audit_fault_events=1`、
    `netlink_redispatch_events=1`、`redispatch_trace_events=1`、任务 `succeeded` 且交付
    `i5-netlink-repair`、attempt hop 事件数 `2*index-1`、基线/两次 attempt/修复重放
    trace 互不相同、重派 trace 与它们分离、`metrics_tasks={total:2,non_terminal:0,
    succeeded:2}`、修复重放 16 条 hop 事件，并逐条断言报告标题、结论、级联明细与
    全部检查行文本；
  - 三故障用例 `--fault-hops gopaste,tun-cake,fwdstack`：断言已完成跳数严格单调
    `2/3/7`、后一次尝试确实越过前一故障跳、3 个任务与 3 个 attempt trace 互不相同、
    3 个 attempt 的 `trace_evidence.ok` 全为真、`metrics_tasks` 总数为 3；
  - 非法参数用例：单跳、未知跳、重复跳三种输入均返回 `1`、错误信息写 stderr、
    不生成报告文件、stdout 为空。
- 新增 3 条用例后收集数由 852 增至 855，全量通过/跳过计数见下方“验证”一节的实测结果。

## 真实证据明细

命令：

```bash
PYTHONPATH=src python scripts/i5_multifault_rehearsal.py --contract-doubles \
  --fault-hops certmesh,quicktunnel \
  --report docs/acceptance/p97-i5-multifault-cascade-report.md --json
```

- 摘要：`ok=true`、`total=13`、`passed=13`、`failed=0`、`chain_id=i5-netlink`、
  `fault_hops=["quicktunnel","certmesh"]`、`fault_count=2`；
- 真实子进程：`serve.pid` 为当次 `python -m platoon serve` 的进程号（每次运行不同）、
  `serve.base_url` 为启动后的真实监听地址、`serve.health_status=200`、
  `serve.identity=platoon`（`/health` 返回 `ok`/`version`/`roles`，确认不是被抢占端口的
  替身）、`serve.listening=true`、`serve.log=platoon.log`；
- 级联明细（按链路顺序）：

| # | 故障跳 | 跳序 | 已完成跳 | 停在第几跳 | 503 健康 | audit.fault | netlink.redispatch | 重派 trace 事件 | 任务 | 交付 | attempt hop 事件 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | quicktunnel | 1 | 0 | quicktunnel | 503 | 1 | 1 | 1 | t1 | i5-netlink-repair | 1/1 |
| 2 | certmesh | 6 | 5 | certmesh | 503 | 1 | 1 | 1 | t2 | i5-netlink-repair | 11/11 |

- 级联推进：`quicktunnel -> certmesh: 0 -> 5`，证明修复第一跳后链路确实越过
  quicktunnel 并推进到 certmesh；
- 修复重放：`replay_evidence.ok=true`、`hop_events=16/16`、`errors=[]`；
- 重派收口：`metrics_tasks={total:2, non_terminal:0, succeeded:2}`，`task_ids` 与
  `work_packages` 均互不相同；
- trace 分离：基线、两次 attempt、修复重放共 4 个 trace 互不相同
  （`chain_trace_separation_ok=true`），重派 trace 与它们全部分离
  （`redispatch_trace_isolated=true`）；
- 三故障复跑（`--fault-hops gopaste,tun-cake,fwdstack`）：`ok=true`、`16/16` 检查、
  已完成跳 `2/3/7`、attempt hop 事件 `5/7/15`、`metrics_tasks` 总数 3。

## 验证

- `PYTHONPATH=src python -m pytest tests/acceptance/test_i5_multifault_rehearsal.py -q`：
  `3 passed`。
- `PYTHONPATH=src python -m pytest tests/acceptance/test_i5_netlink_rehearsal.py -q`：
  `14 passed`（复用的单故障排练未受影响）。
- `PYTHONPATH=src python -m pytest -q`：`849 passed, 6 skipped`（855 条收集，墙钟
  `3:30.95`，最大 RSS `88,312 KiB`）。
- `ruff check`、`ruff format --check`：通过。
- `tools/check_version.py`（`1.2.1` 三处一致）、`tools/check_docs.py --verify-count`
  （`849 passed / 6 skipped` 与 855 条收集一致）、`tools/check_trace.py`
  （MVP `51/51`）：通过。
- 并行全量运行曾暴露真实缺陷：`PlatoonServer.start()` 在端口冲突时换端口，但
  `_collect` 仍用启动前的 `platoon_url`，导致重派/任务/trace/metrics 打到被抢占端口上的
  合同替身并返回 404（`gopaste` 子排练 3 项检查失败）。本轮统一改用 `platoon.base_url`
  并新增 `_platoon_identity_ok`（`/health` 的 `ok`/`version`/`roles` 校验对端身份），
  准备阶段检查从硬编码 `True` 改为真实身份校验；修复后全量 849 passed 稳定通过。

## 边界与未宣称项

- 八个 I5 链路跳仍全部为明确标注的 `contract_double`；本排练的真实组件只有
  `python -m platoon serve` 子进程（真实 HTTP + tracekit）与合同替身的进程内 HTTP
  服务，不证明真实网络服务的转发、证书签发、审计或分享能力。
- 多故障指同一实验内同时在多个合同替身跳注入 503，并由脚本按链路顺序逐跳修复；不是
  真实集群故障注入，也不是真实八项目或 15 项目全量真实联调。
- 真实 `platoon serve` 进程内所有 HTTP 请求共享同一 trace 上下文，因此多次
  `platoon.redispatch` 的 trace id 相同；本排练按工作包与任务 ID 区分每次重派事件，
  只要求重派 trace 与基线/attempt/修复重放 trace 分离，不宣称每次重派有独立 trace。
- `quicktunnel` / `certmesh` / `logboat` / `gopaste` 仍处于设计阶段；`fwdstack` 的
  conntrack / NAT / 端口映射与 `cake-control` 上游接线仍未完成。
- 未修改 platoon 产品代码、任务状态机、HTTP 契约、录制格式与版本号；未修改 sibling
  仓库；未创建 tag，未直接修改或推送 `main`。
