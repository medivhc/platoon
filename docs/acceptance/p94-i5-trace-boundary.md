# P94 · I5 故障 trace 边界与三类 trace 隔离验收记录（`p94-next`）

- 分支：`p94-next`（基于 `origin/main@b32ab14`，独立 worktree，不修改或推送 `main`）
- 日期：2026-12-20
- 对应 epic：issue #53 / `docs/INTEGRATION.md` 的 I5（网络全家桶链路与 tracekit 故障定位）
- 关联报告：[`docs/acceptance/p94-i5-trace-boundary-report.md`](p94-i5-trace-boundary-report.md)

## 背景与剩余场景

P93 已把 I5 单跳故障排练扩展为八个链路跳逐一隔离执行，并核对故障前完成跳数、观察到的
`failed_hop`、故障跳健康 503、`platoon.redispatch` 重派、`i5-netlink-repair` 收口与修复
重放成功。但 P87–P93 仍留下一个 trace 定位缺口：

- 没有核验主 trace 在故障尝试中只记录故障跳之前的跳，故障跳只写一条 `status=503` 的
  `netlink.hop.failed`，且故障跳之后的跳不再产生 hop 事件；
- `audit.fault` 与 `netlink.redispatch` 只检查事件存在，没有确认它们归属主 trace；
- `platoon.redispatch` 只确认存在独立 trace id，没有确认其属于与主 trace、修复重放 trace
  两两分离的第 3 个重派 trace；
- 修复重放 trace 只核对八跳 start/end 数量，没有显式核对其不含 `netlink.hop.failed`；
- P92 真实 tracekit CLI 探针对 `audit.fault` / `netlink.redispatch` /
  `platoon.redispatch` 的查询未按主 trace / 重派 trace 过滤，也没有查询主 trace 的故障
  尝试边界。

## 交付内容

- `scripts/i5_netlink_rehearsal.py`：
  - 新增 `_trace_boundary_evidence`：按主 trace、修复重放 trace 与重派 trace 分别核对事件：
    主 trace 的前序跳各出现 2 次 start/end、故障跳 1 次 start/end 与 1 条 `status=503` 的
    `netlink.hop.failed`、后续跳仅保留初始八跳的 1 次 start/end，主 trace hop 事件数严格为
    `17 + 2 * 故障跳索引`；`audit.fault` 与 `netlink.redispatch` 各 1 条且按 `chain_id` /
    `fault_hop` / 任务归属主 trace；
  - 修复重放 trace 独立包含 8 跳各 1 次 start/end（共 16 条 hop 事件）、0 条 failed 与 1 条
    `audit.chain`；`platoon.redispatch` 1 条且归属重派 trace；主 trace、修复重放 trace 与
    重派 trace 三个 ID 两两分离；
  - JSON 摘要新增 `trace_boundary` 与 `trace_boundary_ok`，报告新增“故障 trace 边界”参数行，
    “全链收口”检查纳入 trace 边界条件；既有检查数量、报告标题与 P87–P92 参数保持兼容；
  - 真实 tracekit CLI 探针改为按 trace 过滤查询：主 trace 的 `netlink.hop.*`（含唯一 503
    failed 事件）、主 trace 的 `audit.fault` / `netlink.redispatch` 与重派 trace 的
    `platoon.redispatch`，并在详情中输出 `main_hops` / `main_failed` / `main_fault` /
    `main_netlink` / `redispatch_trace` / `trace_separation`。
- `scripts/i5_fault_matrix.py`：
  - 逐跳校验子排练 `trace_boundary`：事件数、唯一 503 failed、`audit.fault` /
    `netlink.redispatch` 归属主 trace、修复重放 16 条 hop 事件且 0 条 failed、修复重放
    `audit.chain` 1 条、重派 trace 1 条 `platoon.redispatch`、三 trace ID 两两分离；
  - 矩阵报告新增“主 trace 事件 / 修复 trace 事件”列、trace 边界说明与失败明细；JSON 行
    新增 `trace_boundary_ok`、`main_trace_hop_events`、`main_trace_failed_events`、
    `main_audit_fault_events`、`main_netlink_redispatch_events`、
    `repaired_trace_hop_events`、`repaired_trace_failed_events`、
    `repaired_audit_chain_events`、`redispatch_trace_events`，摘要新增
    `trace_boundary_ok` / `trace_boundary_passed_hops`；
  - 子排练失败且已落报告时从报告“失败”行提取具体检查与详情到失败摘要，便于定位探针失败；
    P93 缺失二进制场景仍回退 stderr 且不输出 traceback；报告标题沿用 P93 以保持既有验收
    兼容。
- `tests/acceptance/test_i5_trace_boundary.py`：
  - 八跳全量矩阵合同替身：`8/8` 跳与 `8/8` trace 边界通过、`72/72` 检查，逐跳断言主 trace
    hop 事件数 `17..31`、唯一 failed、修复重放 16 条且 0 failed、`audit.fault` /
    `netlink.redispatch` / `platoon.redispatch` 各 1 条与三 trace 分离，以及报告新增内容；
  - 单跳 `quicktunnel` 排练摘要与报告暴露完整 `trace_boundary` 字段（main 17 事件中
    start=8 / end=8 / failed=1，修复 16 事件中 start=8 / end=8 / failed=0）；
  - 临时替身子排练返回错误 trace 边界（main 99 事件、failed=0 等）时矩阵稳定失败并写失败
    报告、列出具体边界问题且无 traceback，证明新增校验确实在矩阵层生效。

## 真实证据明细

命令（八跳逐跳携带完整真实探针组合）：

```bash
PYTHONPATH=src python scripts/i5_fault_matrix.py --contract-doubles \
  --tun-cake /tmp/opencode/p89-bin/tun-cake --require-real \
  --certwarden /tmp/opencode/p89-bin/warden-server \
  --cake-control /tmp/opencode/p89-bin/cake-control \
  --fwdstack /tmp/opencode/p90-bin/fwdstack \
  --tun-cake-probe /tmp/opencode/p91-bin/tun-cake \
  --agent-runtime /tmp/opencode/p91-bin/agent-runtime \
  --agent-fleet /tmp/opencode/p91-bin/agent-fleet \
  --tracekit /tmp/opencode/p92-bin/tracekit \
  --report docs/acceptance/p94-i5-trace-boundary-report.md --json
```

- 矩阵结果：`total_hops=8`、`passed_hops=8`、`failed_hops=0`、
  `trace_boundary_ok=true`、`trace_boundary_passed_hops=8`、`checks_total=128`、
  `checks_passed=128`、`checks_failed=0`。
- 逐跳 trace 边界：

| 故障跳 | 角色 | 故障前完成 | 主 trace hop 事件 | 主 failed | 主 audit.fault | 主 netlink.redispatch | 修复 trace hop 事件 | 修复 failed | 重派 trace 事件 | 检查 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| quicktunnel | tunnel | 0 | 17 | 1 | 1 | 1 | 16 | 0 | 1 | 16/16 |
| cake-control | control-plane | 1 | 19 | 1 | 1 | 1 | 16 | 0 | 1 | 16/16 |
| tun-cake | shaper | 2 | 21 | 1 | 1 | 1 | 16 | 0 | 1 | 16/16 |
| fwdstack | forwarder | 3 | 23 | 1 | 1 | 1 | 16 | 0 | 1 | 16/16 |
| certwarden | public-ca | 4 | 25 | 1 | 1 | 1 | 16 | 0 | 1 | 16/16 |
| certmesh | private-identity | 5 | 27 | 1 | 1 | 1 | 16 | 0 | 1 | 16/16 |
| logboat | audit | 6 | 29 | 1 | 1 | 1 | 16 | 0 | 1 | 16/16 |
| gopaste | share | 7 | 31 | 1 | 1 | 1 | 16 | 0 | 1 | 16/16 |

- 主 trace hop 事件数随故障跳索引严格为 `17 + 2 * index`（初始八跳 16 条 + 故障尝试前序
  跳各 2 条 + 故障跳唯一 failed 1 条），故障跳之后不再追加故障尝试事件；修复重放 trace
  每跳稳定 16 条 hop 事件、0 条 failed 与 1 条 `audit.chain`；三个 trace id 每跳两两分离。
- 真实 `tracekit@0.5.0` 单跳（certmesh）探针详情：
  `stats=segments=9,events=59; trace_stats=events=17,hops=8/8; query_hops=16;
  query_hop_coverage=8/8; main_hops=27; main_failed=1; query_fault=1; query_netlink=1;
  query_platoon=1; main_fault=1; main_netlink=1; redispatch_trace=0xe6ea9df7b1dc7f9c;
  trace_separation=yes; tail=3; contract_gap=none`。
- 组件模式：platoon 为 `python_subprocess`；tun-cake-netlink-check / certwarden-probe /
  cake-control-probe / fwdstack-probe / tun-cake-probe / agent-runtime-probe /
  agent-fleet-probe / tracekit-probe 为 `real_binary`；八个 I5 链路跳仍全部为
  `contract_double`。

## 验证

- `PYTHONPATH=src python -m pytest tests/acceptance/test_i5_trace_boundary.py -q`：
  `3 passed`。
- `PYTHONPATH=src python -m pytest tests/acceptance/test_i5_fault_matrix.py -q`：
  `3 passed`。
- `PYTHONPATH=src python -m pytest tests/acceptance/test_i5_netlink_rehearsal.py -q`：
  `14 passed`。
- `PYTHONPATH=src python -m pytest -q`：`846 passed, 6 skipped`（852 条收集）。
- `ruff check .`、`ruff format --check .`、`mypy`：通过。
- `tools/check_trace.py`：MVP 覆盖 `51/51`。
- `tools/check_docs.py --verify-count`：文档计数与 852 条收集一致。
- `tools/check_health.py`、`tools/check_cli_examples.py`：通过。

## 边界与未宣称项

- 新增 trace 边界核验只针对八个进程内 `contract_double` 写出的 NDJSON 与真实 platoon
  tracekit 事件，证明排练脚本与真实 tracekit CLI 能按主/修复/重派三个 trace 定位故障、
  修复与重派，不证明真实网络服务写入 trace、真实数据面或真实集群故障注入能力。
- `quicktunnel`、`cake-control`、`tun-cake`、`fwdstack`、`certwarden`、`certmesh`、
  `logboat`、`gopaste` 八个 I5 链路跳仍全部为明确标注的 `contract_double`；真实二进制
  探针仍只作为隔离临时配置下的独立边界证据，不接入八跳链路。
- `quicktunnel` / `certmesh` / `logboat` / `gopaste` 仍处于设计阶段，`fwdstack` 的
  conntrack / NAT / 端口映射与 `cake-control` 上游接线仍未完成；不宣称 I5 网络全家桶已在
  真实八项目或真实集群完成，也不宣称 15 个项目全量真实联调完成。
- 矩阵仍只覆盖逐一隔离的故障注入，不是同时多故障；未修改 platoon 产品代码、任务状态机、
  HTTP 契约、录制格式与版本号；未修改 sibling 仓库；未创建 tag，未直接修改或推送 `main`。
