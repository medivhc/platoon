# P92 · I5 真实 tracekit CLI 闭环探针验收记录（`p92-next`）

- 分支：`p92-next`（基于 `origin/main@de13c4b`，独立 worktree）
- 日期：2026-12-19
- 对应 epic：issue #53 / `docs/INTEGRATION.md` 的 I5（网络全家桶链路与 tracekit 故障串联）
- 关联报告：[`docs/acceptance/p92-i5-tracekit-probe-report.md`](p92-i5-tracekit-probe-report.md)

## 背景与剩余场景

P91 之后八个 I5 链路跳仍全部为 `contract_double`；排练脚本已经写出 tracekit NDJSON 并用
Python 直接读取事件核对 trace id / chain id，但没有调用真实 tracekit CLI 对全链证据执行
`stats` / `query` / `tail`。同时脚本虽然为修复重放生成了独立 `repaired_trace_id`，八个合同
替身却仍按初始化时的主 trace id 写事件，导致报告中的“修复重放 trace id”并不真实存在于
重放事件中。P92 在同一排练脚本中追加可选真实 tracekit CLI 闭环探针，修复重放 trace id
的写入分离，同时保持八跳仍为明确标注的合同替身。

## 交付内容

- `scripts/i5_netlink_rehearsal.py`：
  - 新增 `--tracekit PATH`：把真实 platoon `/api/trace/tail`（已经过真实 HTTP 尾部接口）
    与八个合同替身的 NDJSON 段复制到隔离临时目录 `tracekit-probe/segments/`，交给真实
    tracekit CLI 执行：`version`；全量 `stats --top 0 --json`（校验 9 段与
    `netlink.hop.start` / `netlink.hop.end` / `audit.chain` / `audit.fault` /
    `netlink.redispatch` / `platoon.redispatch` 均存在）；按 `repaired_trace_id` 的
    `stats`；`query --trace <repaired> --event netlink.hop.* --format jsonl`；
    `audit.fault` / `netlink.redispatch` / `platoon.redispatch` 事件查询；以及
    `tail --trace <repaired> -n 3 -follow=false --json` 快照。
  - 在修复重放前把八个合同替身的当前 trace id 切换为 `repaired_trace_id`：主 trace 保留
    初始链路与故障注入（包含 `netlink.hop.failed`）证据，修复重放八跳与 `audit.chain`
    独立成为 17 条事件，可由真实 tracekit 按 trace id 过滤。
  - 报告与 JSON 摘要新增 `tracekit-probe` 组件与 `tracekit_probe` 字段（未传时
    `not_run`，传入后标记 `real_binary`），报告标题与默认路径更新为 P92；八个
    I5 链路跳继续全部标注 `contract_double`，未声明真实八项目/15 项目联调完成。
- `tests/acceptance/test_i5_netlink_rehearsal.py`：
  - 同步 P92 报告标题与摘要字段；
  - 缺失二进制稳定拒绝用例追加 `--tracekit`；
  - 新增真实/替身组合探针用例：以可执行 tracekit 替身验证 10/10、组件
    `tracekit-probe=real_binary`、八跳仍为 `contract_double`，以及 stats/query/tail
    明细（9 段、重放 trace 17 条事件/8 跳、查询 16 条、故障/重派/platoon 各 1 条、tail 3 条）；
  - 新增失败面用例：查询少一跳（gopaste）时返回 1 且报告标记 `9/10` 失败，
    `query_hops=14` / `query_hop_coverage=7/8`，链条九项仍保持通过。
- 真实证据报告：
  [`docs/acceptance/p92-i5-tracekit-probe-report.md`](p92-i5-tracekit-probe-report.md)，
  由 P92 构建的 `tracekit@0.5.0` 与 P91/P90/P89 的 tun-cake / agent-runtime / agent-fleet /
  fwdstack / certwarden / cake-control 二进制在 `--contract-doubles --require-real` 下跑出
  `16/16` 通过。

## 真实证据明细

命令：

```bash
PYTHONPATH=src python scripts/i5_netlink_rehearsal.py --contract-doubles \
  --tun-cake /tmp/opencode/p91-bin/tun-cake --require-real \
  --certwarden /tmp/opencode/p89-bin/warden-server \
  --cake-control /tmp/opencode/p89-bin/cake-control \
  --fwdstack /tmp/opencode/p90-bin/fwdstack \
  --tun-cake-probe /tmp/opencode/p91-bin/tun-cake \
  --agent-runtime /tmp/opencode/p91-bin/agent-runtime \
  --agent-fleet /tmp/opencode/p91-bin/agent-fleet \
  --tracekit /tmp/opencode/p92-bin/tracekit \
  --report docs/acceptance/p92-i5-tracekit-probe-report.md --json
```

- 链路九项（准备、链路执行、trace 串联、故障注入、platoon 重派、trace 定位、重派收口、
  修复重放、全链收口）全部通过；八个 I5 链路跳仍为 `contract_double`。
- 检查 10–15 保留 P89/P90/P91 的 certwarden / cake-control / fwdstack / tun-cake /
  agent-runtime / agent-fleet 真实边界探针结果。
- 检查 16（tracekit）：
  `version=tracekit 0.5.0; stats=segments=9,events=59; trace_stats=events=17,hops=8/8;
  query_hops=16; query_hop_coverage=8/8; query_fault=1; query_netlink=1;
  query_platoon=1; tail=3; trace=0x18f2b0b4acd255db; contract_gap=none`。
- 组件表中 `tracekit-probe` 为 `real_binary`；八个 I5 跳与 platoon 之外的所有真实服务探针
  均不替代合同替身。

## 验证

- `PYTHONPATH=src python -m pytest tests/acceptance/test_i5_netlink_rehearsal.py -q`：
  `14 passed`。
- `PYTHONPATH=src python -m pytest -q`：`840 passed, 6 skipped`（846 条收集）。
- `ruff check .`、`ruff format --check .`、`mypy`：通过。
- `tools/check_trace.py`：MVP 覆盖 `51/51`。
- `tools/check_docs.py --verify-count`：文档计数与 846 条收集一致。
- `tools/check_health.py`、`tools/check_cli_examples.py`：通过。

## 边界与未宣称项

- 真实 tracekit CLI 闭环探针只读取隔离临时目录中由真实 platoon `/api/trace/tail` 与八个
  合同替身写出的 NDJSON 段副本，验证真实工具可统计、过滤查询并生成 tail 快照；不证明
  真实网络服务写入 trace，也不把 tracekit CLI 探针接入八跳链路。
- `quicktunnel`、`cake-control`、`tun-cake`、`fwdstack`、`certwarden`、`certmesh`、`logboat`、
  `gopaste` 八个 I5 链路跳仍全部是 `contract_double`，真实服务探针进程不接入八跳链路；
  `quicktunnel` / `certmesh` / `logboat` / `gopaste` 仍为设计阶段，`fwdstack` 的
  conntrack / NAT / 端口映射与 `cake-control` 上游接线仍未完成。
- 本轮不宣称 I5 网络全家桶已在真实集群或真实八项目上完成，也不宣称 15 个项目全量真实
  联调完成；不修改 platoon 产品代码、任务状态机、HTTP 契约、录制格式与版本号；不修改
  sibling 仓库；不创建 tag，不直接修改或推送 `main`。
