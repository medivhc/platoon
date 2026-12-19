# P95 · I5 三 trace NDJSON 事件契约与逐跳序列校验验收记录（`p95-next`）

- 分支：`p95-next`（基于 `origin/main@d8c0a60`，独立 worktree，不修改或推送 `main`）
- 日期：2026-12-20
- 对应 epic：issue #53 / `docs/INTEGRATION.md` 的 I5（网络全家桶链路与 tracekit 故障定位）
- 关联报告：[`docs/acceptance/p95-i5-trace-contract-report.md`](p95-i5-trace-contract-report.md)

## 背景与剩余场景

P94 已核对主 trace 的故障边界（`17 + 2 * 故障跳索引` 条 hop 事件、唯一
`status=503` 的 `netlink.hop.failed`、后续跳不追加事件）与主/修复重放/重派三类
trace 的隔离，但事件内容本身仍缺少显式契约校验：

- 未检查每条 tracekit NDJSON 记录都具备 `v=1`、非空 `ts`、合法 `level`、非空
  `trace` / `event` 与 `kv` 对象；
- 未核对 hop 事件字段值：`service` / `hop` / `role` / `chain_id` /
  `mode=contract_double`，`hop.end` 的 `result=ok` 与 artifact，failed 的
  `status=503` / `error=fault_injected`；
- 未核对 `fault.injected` / `fault.repaired` / `audit.chain` / `audit.fault` /
  `netlink.redispatch` 与 platoon `platoon.redispatch` 的字段/值契约；
- 未核对主 trace 与修复 trace 的逐跳事件序列（start/end/failed 的先后）与完整事件
  集合计数（主 trace 每跳 `22 + 2 * index` 条，gopaste 因故障尝试重跑 logboat 多 1 条
  `audit.chain` 为 37 条；修复 trace 17 条）；
- 矩阵未逐跳校验上述事件契约，也没有把失败契约原因累积到失败明细。

## 交付内容

- `scripts/i5_netlink_rehearsal.py`：
  - 新增 `_trace_contract_evidence`：核对主 trace 与修复重放 trace 的每条 NDJSON 记录
    字段（`v=1`、`ts` 非空、`level` 合法、`trace` / `event` 非空、`kv` 为对象）；
  - 按 `HOP_NAMES` 核对逐跳事件序列：故障跳之前的前序跳为 `start/end/start/end`、
    故障跳为 `start/end/failed`、后续跳仅 `start/end`；修复重放 trace 每跳均为
    `start/end`；
  - 核对 hop 事件字段与 artifact，以及 `fault.injected`、`fault.repaired`、
    `audit.chain`、`audit.fault`、`netlink.redispatch`、platoon `platoon.redispatch`
    的字段/值与重派 trace 归属；
  - 核对完整事件集合计数：主 trace `22 + 2 * index + extra_chain` 条、修复 trace
    `17` 条，其中 `extra_chain` 仅在故障跳位于 logboat 之后（gopaste）时为 1；
  - JSON 摘要新增 `trace_contract` / `trace_contract_ok`，报告新增“故障 trace 事件契约”
    参数行，“全链收口”检查纳入事件契约条件；既有 P87–P94 探针参数、检查数量与报告
    标题保持兼容。
- `scripts/i5_fault_matrix.py`：
  - 逐跳校验子排练 `trace_contract`：ok、fault_hop、三个 trace id、主/修复 trace 总事件
    数、hop start/end/failed 计数、`audit.chain` 计数（含 gopaste 额外 1 条）、
    fault.injected/fault.repaired/audit.fault/netlink.redispatch/platoon.redispatch 计数、
    schema / 逐跳序列 / 事件集合标志与错误计数为 0；
  - JSON 行新增 `trace_contract_ok`、`main_trace_total_events`、
    `repaired_trace_total_events`、`main_contract_*` / `repaired_contract_*` /
    `platoon_contract_redispatch_events` 与 `trace_contract_*` 错误计数字段；摘要新增
    `trace_contract_ok` / `trace_contract_passed_hops`；
  - 报告新增“trace 事件契约”列、事件契约说明与通过率，保留原表列与汇总文脉；
  - 失败明细记录契约错误，稳定失败且不输出 traceback；并行子排练若只在启动期遇到
    `Address already in use` 瞬态端口冲突，矩阵最多重跑该跳 3 次（每次使用新临时目录与随机
    端口），避免偶发冲突污染真实失败诊断。
- `tests/acceptance/test_i5_trace_boundary.py`：
  - 八跳矩阵合同替身用例逐跳断言 `trace_contract_ok`、主 trace 事件数
    `22/24/26/28/30/32/34/37`、修复 trace 17 条、hop 计数、`audit.chain` 计数、各契约
    标志与零错误计数，及报告新增列/通过率；
  - 单跳 `quicktunnel` 排练摘要与报告暴露完整 `trace_contract` 字段（主 22 条、修复
    17 条、schema/sequence/event_count 错误均为 0）；
  - 临时替身子排练返回错误 `trace_contract`（事件数 1/1、标志 false、错误计数非零）时
    矩阵稳定失败、写失败报告并列出具体契约问题，且无 traceback。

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
  --report docs/acceptance/p95-i5-trace-contract-report.md --json
```

- 矩阵结果：`total_hops=8`、`passed_hops=8`、`failed_hops=0`、
  `trace_contract_ok=true`、`trace_contract_passed_hops=8`、`checks_total=128`、
  `checks_passed=128`、`checks_failed=0`。
- 逐跳事件契约：

| 故障跳 | 角色 | 主 trace 事件 | 修复 trace 事件 | 主 audit.chain | 主 hop start/end/failed | 修复 hop start/end/failed | 契约 | 检查 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| quicktunnel | tunnel | 22 | 17 | 1 | 8/8/1 | 8/8/0 | ok | 16/16 |
| cake-control | control-plane | 24 | 17 | 1 | 9/9/1 | 8/8/0 | ok | 16/16 |
| tun-cake | shaper | 26 | 17 | 1 | 10/10/1 | 8/8/0 | ok | 16/16 |
| fwdstack | forwarder | 28 | 17 | 1 | 11/11/1 | 8/8/0 | ok | 16/16 |
| certwarden | public-ca | 30 | 17 | 1 | 12/12/1 | 8/8/0 | ok | 16/16 |
| certmesh | private-identity | 32 | 17 | 1 | 13/13/1 | 8/8/0 | ok | 16/16 |
| logboat | audit | 34 | 17 | 1 | 14/14/1 | 8/8/0 | ok | 16/16 |
| gopaste | share | 37 | 17 | 2 | 15/15/1 | 8/8/0 | ok | 16/16 |

- 主 trace 事件数严格为 `22 + 2 * index + extra_chain`（八跳 16 条 + 故障尝试前序跳
  各 2 条 + 故障跳唯一 failed 1 条 + `fault.injected` 1 条 + `fault.repaired` 1 条 +
  `audit.fault` 1 条 + `netlink.redispatch` 1 条 + `audit.chain` 1 条，仅 gopaste 故障
  尝试重跑 logboat 时多有 1 条 `audit.chain`），修复 trace 每跳稳定 17 条（16 条 hop +
  1 条 `audit.chain`）；schema / 序列 / 事件集合错误均为 0。
- 真实 `tracekit@0.5.0` 探针仍通过隔离聚合 NDJSON 完成 `version` / `stats` / `query` /
  `tail`，报告 `contract_gap=none`；P95 仅追加事件契约校验，不改变探针边界。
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

- P95 事件契约只针对八个进程内 `contract_double` 写出的 tracekit NDJSON 与真实 platoon
  事件，证明排练脚本能够核对字段、逐跳序列与事件集合契约，不证明真实网络服务写入 trace、
  真实数据面或真实集群故障注入能力。
- `quicktunnel`、`cake-control`、`tun-cake`、`fwdstack`、`certwarden`、`certmesh`、
  `logboat`、`gopaste` 八个 I5 链路跳仍全部为明确标注的 `contract_double`；真实二进制
  探针仍只作为隔离临时配置下的独立边界证据，不接入八跳链路。
- `quicktunnel` / `certmesh` / `logboat` / `gopaste` 仍处于设计阶段，`fwdstack` 的
  conntrack / NAT / 端口映射与 `cake-control` 上游接线仍未完成；不宣称 I5 网络全家桶已在
  真实八项目或真实集群完成，也不宣称 15 个项目全量真实联调完成。
- 未修改 platoon 产品代码、任务状态机、HTTP 契约、录制格式与版本号；未修改 sibling
  仓库；未创建 tag，未直接修改或推送 `main`。
