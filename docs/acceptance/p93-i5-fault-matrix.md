# P93 · I5 八跳故障注入矩阵验收记录（`p93-next`）

- 分支：`p93-next`（基于 `origin/main@66b2de4`，独立 worktree）
- 日期：2026-12-20
- 对应 epic：issue #53 / `docs/INTEGRATION.md` 的 I5（网络全家桶链路与 tracekit 故障串联）
- 关联报告：[`docs/acceptance/p93-i5-fault-matrix-report.md`](p93-i5-fault-matrix-report.md)

## 背景与剩余场景

P92 之后 `scripts/i5_netlink_rehearsal.py` 可以用单个 `--fault-hop` 注入一次故障，并由真实
`platoon serve` 重派、真实 tracekit CLI 对隔离聚合 NDJSON 执行统计/查询/tail。但 P87–P92
的证据只覆盖默认故障跳 `certmesh`（或人工切换的单个跳），没有证明八个 I5 链路跳中的每一跳
都能作为故障点停在正确位置、写入 `audit.fault`、触发独立 `platoon.redispatch` 重派、交付
`i5-netlink-repair` 并以独立修复重放 trace id 完成全链恢复。同时子排练 JSON 摘要没有暴露
观察到的 `failed_hop`、故障前完成跳数或修复重放/重派 trace id，无法由外层工具逐跳校验。

## 交付内容

- `scripts/i5_netlink_rehearsal.py`：
  - JSON 摘要补充 `failed_hop`、`fault_completed`、`fault_health_status`、
    `repaired_trace_id` 与 `redispatch_trace_id`，供故障矩阵校验；既有检查数量、报告标题与
    P87–P92 参数/输出边界保持兼容。
- `scripts/i5_fault_matrix.py`：
  - 默认按 quicktunnel → cake-control → tun-cake → fwdstack → certwarden → certmesh →
    logboat → gopaste 的顺序，为每一跳创建独立临时环境运行
    `scripts/i5_netlink_rehearsal.py --fault-hop <hop> --json`；
  - 逐跳校验子排练通过、`fault_hop` 与观察 `failed_hop` 均为目标跳、`fault_completed`
    等于该跳在八跳顺序中的前序跳数、故障跳健康检查为 `503`、主 trace id / 修复重放
    trace id / 重派 trace id / 任务 ID 均存在，且主 trace id 与修复重放 trace id 不同；
  - 支持 `--hops` 子集（空或未知跳稳定返回 `1` 且不落报告），支持透传 P88–P92 的
    `--contract-doubles`、真实二进制探针与 `--require-real`；子排练失败时仍写失败报告与
    JSON 摘要（含失败明细），返回 `1` 且不输出 traceback；
  - 报告包含组件模式表、逐跳故障注入矩阵、失败明细与未宣称边界；八个 I5 网络服务跳仍
    全部标注 `contract_double`，真实探针不替代八跳链路。
- `tests/acceptance/test_i5_fault_matrix.py`：
  - 覆盖八跳合同替身全量矩阵：`8/8` 跳、`72/72` 项检查，逐跳核对前序完成跳数、
    `failed_hop`、503、主/修复重放/重派 trace id 分离、任务 ID 与报告内容；
  - 覆盖空/未知 `--hops` 稳定拒绝与缺失 tracekit 二进制时子排练失败传播（只执行指定
    `certmesh` 子集、报告标记失败且无 traceback）。
- 真实探针证据报告：
  [`docs/acceptance/p93-i5-fault-matrix-report.md`](p93-i5-fault-matrix-report.md)，由 P89–P92
  构建的 tun-cake / certwarden / cake-control / fwdstack / tun-cake-probe /
  agent-runtime / agent-fleet / tracekit 探针在八跳逐跳矩阵中跑出 `8/8` 跳、
  `128/128` 项检查通过。

## 真实证据明细

命令：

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
  --report docs/acceptance/p93-i5-fault-matrix-report.md --json
```

- 矩阵结果：`total_hops=8`、`passed_hops=8`、`failed_hops=0`、`checks_total=128`、
  `checks_passed=128`、`checks_failed=0`。
- 逐跳故障定位：

| 故障跳 | 角色 | 前序完成 | 观察 failed_hop | 健康 | 检查 |
| --- | --- | --- | --- | --- | --- |
| quicktunnel | tunnel | 0 | quicktunnel | 503 | 16/16 |
| cake-control | control-plane | 1 | cake-control | 503 | 16/16 |
| tun-cake | shaper | 2 | tun-cake | 503 | 16/16 |
| fwdstack | forwarder | 3 | fwdstack | 503 | 16/16 |
| certwarden | public-ca | 4 | certwarden | 503 | 16/16 |
| certmesh | private-identity | 5 | certmesh | 503 | 16/16 |
| logboat | audit | 6 | logboat | 503 | 16/16 |
| gopaste | share | 7 | gopaste | 503 | 16/16 |

- 每跳主 trace id、修复重放 trace id 与重派 trace id 均独立且非空；每跳重派任务收口并交付
  `i5-netlink-repair`。
- 组件表中 platoon 为 `python_subprocess`，tun-cake-netlink-check / certwarden-probe /
  cake-control-probe / fwdstack-probe / tun-cake-probe / agent-runtime-probe /
  agent-fleet-probe / tracekit-probe 为 `real_binary`；八个 I5 链路跳仍全部为
  `contract_double`。

## 验证

- `PYTHONPATH=src python -m pytest tests/acceptance/test_i5_fault_matrix.py -q`：
  `3 passed`。
- `PYTHONPATH=src python -m pytest tests/acceptance/test_i5_netlink_rehearsal.py -q`：
  `14 passed`。
- `PYTHONPATH=src python -m pytest -q`：`843 passed, 6 skipped`（849 条收集）。
- `ruff check .`、`ruff format --check .`、`mypy`：通过。
- `tools/check_trace.py`：MVP 覆盖 `51/51`。
- `tools/check_docs.py --verify-count`：文档计数与 849 条收集一致。
- `tools/check_health.py`、`tools/check_cli_examples.py`：通过。

## 边界与未宣称项

- 矩阵仅把单跳故障排练扩展为八个故障跳逐一在独立临时环境执行；不是同时注入多故障，也
  不证明真实集群故障注入能力。
- `quicktunnel`、`cake-control`、`tun-cake`、`fwdstack`、`certwarden`、`certmesh`、
  `logboat`、`gopaste` 八个 I5 链路跳仍全部是明确标注的 `contract_double`，真实服务探针
  与 tracekit CLI 探针均不接入八跳链路；`quicktunnel` / `certmesh` / `logboat` / `gopaste`
  仍为设计阶段，`fwdstack` 的 conntrack / NAT / 端口映射与 `cake-control` 上游接线仍未完成。
- 本轮不宣称 I5 网络全家桶已在真实八项目或真实集群完成，也不宣称 15 个项目全量真实联调
  完成；不修改 platoon 产品代码、任务状态机、HTTP 契约、录制格式与版本号；不修改 sibling
  仓库；不创建 tag，不直接修改或推送 `main`。
