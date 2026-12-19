# P96 · I5 真实 tracekit CLI 逐跳闭环矩阵校验验收记录（`p96-next`）

- 分支：`p96-next`（基于 `origin/main@d715d53`，独立 worktree，不修改或推送 `main`）
- 日期：2026-12-20
- 对应 epic：issue #53 / `docs/INTEGRATION.md` 的 I5（网络全家桶链路与 tracekit 故障定位）
- 关联报告：[`docs/acceptance/p96-i5-tracekit-matrix-report.md`](p96-i5-tracekit-matrix-report.md)

## 背景与剩余场景

P95 已核对主/修复重放/重派三类 trace 的 NDJSON 字段、逐跳序列与事件集合，但真实
`tracekit` CLI 探针仍只在单次排练的检查明细中出现，结构化证据没有进入 JSON 摘要；
八跳故障矩阵虽然把 `--tracekit` 透传给每个子排练，也只校验子排练的检查总数，未逐跳
核对真实 CLI 的 `version` / `stats` / `query` / `tail` 结果是否与主 trace、修复重放
trace、重派 trace 的预期计数一致，也没有在矩阵报告里单独列出 tracekit 闭环状态。

- 未把 tracekit 探针的版本、stats 段数/事件数、必需事件名覆盖、修复 trace stats、
  修复/主 trace query、`audit.fault` / `netlink.redispatch` / `platoon.redispatch`
  查询、trace 分离、tail 快照与 `contract_gap` 输出为稳定 JSON 字段；
- 矩阵未逐跳校验真实 CLI 的 `main_query = 17 + 2 * 故障跳索引`、start/end 各
  `8 + 索引`、唯一 failed=1、修复 query 16 条且覆盖 8/8 跳；
- 矩阵报告没有 tracekit 闭环列与通过率，失败时也无法从失败明细定位到具体 CLI 契约。

## 交付内容

- `scripts/i5_netlink_rehearsal.py`：
  - `_run_tracekit_probe` 返回 `(Check, evidence)`，在既有检查结果之外输出结构化
    `tracekit_evidence`：`ok`、`version` / `version_ok`、`stats_ok` /
    `stats_segments` / `stats_events` / `stats_event_names_ok`、修复 trace stats
    （`trace_stats_events` / start/end）、修复 query（16 条、8/8 跳覆盖、start/end）、
    主 query（`17 + 2 * index` 条、start/end、唯一 failed）、`audit.fault` /
    `netlink.redispatch` / `platoon.redispatch` 查询计数、trace 分离、tail 3 条与
    `contract_gap`；
  - JSON 摘要新增 `tracekit_evidence` / `tracekit_probe_ok`，报告新增
    “真实 tracekit CLI 探针证据”参数行；成功时保留 `contract_gap=none`，探针失败时
    明确写 `contract_gap=probe-failed`，不把 CLI 失败误报为契约已对齐；
  - 既有 P87–P95 检查数量、报告标题与参数行保持兼容。
- `scripts/i5_fault_matrix.py`：
  - 逐跳解析子排练的 `tracekit_probe` 与 `tracekit_evidence`；当指定 `--tracekit`
    或子排练报告 `real_binary` 时，校验 evidence 存在、版本探针、9 段 stats、必需事件
    名、stats 事件数不少于主/修复 trace 合计、修复 trace stats 17 条与 8/8 跳、修复
    query 16 条与 8/8 覆盖、主 query `17 + 2 * index` 条（start/end `8 + index`、
    failed=1）、故障/重派/platoon 查询各 1 条、三 trace 分离、tail 3 条与
    `contract_gap=none`；
  - 报告新增“tracekit CLI 闭环”列、逐跳边界说明与通过率；JSON 摘要新增
    `tracekit_probe_requested` / `tracekit_probe_ok` /
    `tracekit_probe_passed_hops` 与每跳 tracekit 计数字段；
  - 未指定 `--tracekit` 时报告明确写“本次未指定 `--tracekit`，tracekit CLI 闭环探针
    未运行”，不会把未运行误报为失败；并行子排练的 `Address already in use` 瞬态重试
    保持不变。
- `tests/acceptance/test_i5_netlink_rehearsal.py`：扩展现有 P92 tracekit 用例，断言
  成功 evidence 的 stats/query/tail 计数与报告证据行，以及丢跳探针失败时的
  `ok=false`、`repaired_query_hop_coverage=7`、`contract_gap=probe-failed`；
- `tests/acceptance/test_i5_fault_matrix.py`：扩展现有矩阵用例，用临时 tracekit
  替身验证 `certmesh,gopaste` 两跳 `tracekit_probe_ok=true`、每跳 9 段 stats、
  修复 trace 17 条、主 query `27/31`、start/end `13/15`、failed=1、tail 3 条与报告
  通过率；
- `tests/acceptance/test_i5_trace_boundary.py`：扩展错误 trace 边界矩阵用例，构造
  错误 tracekit evidence，断言矩阵稳定失败、失败明细包含版本/stats/query/tail/
  contract_gap 契约问题且无 traceback；
- 未新增测试条数，基线保持 `846 passed, 6 skipped`（852 条收集）。

## 真实证据明细

命令（八跳逐跳携带真实 `tun-cake` / `certwarden` / `cake-control` / `fwdstack` /
`tun-cake-probe` / `agent-runtime` / `agent-fleet` / `tracekit` 探针组合）：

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
  --report docs/acceptance/p96-i5-tracekit-matrix-report.md --json
```

- 矩阵结果：`total_hops=8`、`passed_hops=8`、`failed_hops=0`、
  `trace_boundary_ok=true`、`trace_contract_ok=true`、
  `tracekit_probe_requested=true`、`tracekit_probe_ok=true`、
  `tracekit_probe_passed_hops=8`、`checks_total=128`、`checks_passed=128`、
  `checks_failed=0`。
- 逐跳真实 tracekit CLI 证据：

| 故障跳 | 主 query | start/end/failed | 修复 query | 修复覆盖 | stats 事件 | tail | 契约 | 检查 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| quicktunnel | 17 | 8/8/1 | 16 | 8/8 | 49 | 3 | ok | 16/16 |
| cake-control | 19 | 9/9/1 | 16 | 8/8 | 51 | 3 | ok | 16/16 |
| tun-cake | 21 | 10/10/1 | 16 | 8/8 | 53 | 3 | ok | 16/16 |
| fwdstack | 23 | 11/11/1 | 16 | 8/8 | 55 | 3 | ok | 16/16 |
| certwarden | 25 | 12/12/1 | 16 | 8/8 | 57 | 3 | ok | 16/16 |
| certmesh | 27 | 13/13/1 | 16 | 8/8 | 59 | 3 | ok | 16/16 |
| logboat | 29 | 14/14/1 | 16 | 8/8 | 61 | 3 | ok | 16/16 |
| gopaste | 31 | 15/15/1 | 16 | 8/8 | 64 | 3 | ok | 16/16 |

- 真实 `tracekit@0.5.0` 在每跳隔离聚合的 platoon 与八个合同替身 NDJSON 段上完成
  `version` / `stats` / `query` / `tail`：stats 均为 9 段且覆盖
  `netlink.hop.start` / `netlink.hop.end` / `audit.chain` / `audit.fault` /
  `netlink.redispatch` / `platoon.redispatch`，修复 trace stats 均为 17 条、8/8 跳；
  主 query 严格为 `17 + 2 * 故障跳索引`，修复 query 均为 16 条且 8/8 覆盖，
  `audit.fault` / `netlink.redispatch` / `platoon.redispatch` 各 1 条，三 trace
  分离，tail 3 条，`contract_gap=none`。
- 组件模式：platoon 为 `python_subprocess`；tun-cake-netlink-check / certwarden-probe /
  cake-control-probe / fwdstack-probe / tun-cake-probe / agent-runtime-probe /
  agent-fleet-probe / tracekit-probe 为 `real_binary`；八个 I5 链路跳仍全部为
  `contract_double`。

## 验证

- `PYTHONPATH=src python -m pytest tests/acceptance/test_i5_netlink_rehearsal.py -q`：
  `14 passed`。
- `PYTHONPATH=src python -m pytest tests/acceptance/test_i5_trace_boundary.py -q`：
  `3 passed`。
- `PYTHONPATH=src python -m pytest tests/acceptance/test_i5_fault_matrix.py -q`：
  `3 passed`。
- `PYTHONPATH=src python -m pytest -q`：`846 passed, 6 skipped`（852 条收集）。
- `ruff check .`、`ruff format --check .`、`mypy`：通过。
- `tools/check_trace.py`：MVP 覆盖 `51/51`。
- `tools/check_docs.py --verify-count`：文档计数与 852 条收集一致。
- `tools/check_health.py`、`tools/check_cli_examples.py`：通过。

## 边界与未宣称项

- P96 只把真实 tracekit CLI 对隔离聚合 NDJSON 副本的查询证据矩阵化，证明每跳排练
  能核对 CLI 的版本、stats、query 与 tail 契约；不证明真实网络服务写入 trace、真实
  数据面或真实集群故障注入能力。
- `quicktunnel`、`cake-control`、`tun-cake`、`fwdstack`、`certwarden`、`certmesh`、
  `logboat`、`gopaste` 八个 I5 链路跳仍全部为明确标注的 `contract_double`；真实二进制
  探针仍只作为隔离临时配置下的独立边界证据，不接入八跳链路。
- `quicktunnel` / `certmesh` / `logboat` / `gopaste` 仍处于设计阶段，`fwdstack` 的
  conntrack / NAT / 端口映射与 `cake-control` 上游接线仍未完成；不宣称 I5 网络全家桶已在
  真实八项目或真实集群完成，也不宣称 15 个项目全量真实联调完成。
- 未修改 platoon 产品代码、任务状态机、HTTP 契约、录制格式与版本号；未修改 sibling
  仓库；未创建 tag，未直接修改或推送 `main`。
