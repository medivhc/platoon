# P87 · I5 网络全家桶链路排练验收记录（`p87-i5-network-family`）

- 分支：`p87-i5-network-family`（基于 `origin/main@6a79b6f`，独立 worktree）
- 日期：2026-12-19
- 对应 epic：issue #53 / `docs/INTEGRATION.md` 的 I1~I5（本次聚焦 I5 网络全家桶链路）
- 关联报告：[`docs/acceptance/p87-i5-netlink-rehearsal.md`](p87-i5-netlink-rehearsal.md)

## 交付内容

- 新增 [`scripts/i5_netlink_rehearsal.py`](../../scripts/i5_netlink_rehearsal.py)：可重复执行
  I5 网络全家桶链路排练。脚本始终启动真实 `python -m platoon serve`（开启 tracekit 与
  临时组织脚本），按以下链路完成 9 项检查：
  1. 准备：真实 platoon 与八个 I5 合同替身启动并完成健康基线，生成 tun-cake netlink
     兼容的 JSON chain registry；
  2. 链路执行：按 quicktunnel → cake-control → tun-cake → fwdstack → certwarden →
     certmesh → logboat → gopaste 顺序执行八跳动作并收集产物；
  3. trace 串联：核对八跳 tracekit 事件共享同一 trace id 与 `chain_id`；
  4. 故障注入：在指定跳（默认 certmesh，可用 `--fault-hop` 切换）返回 503，链路停在故障跳，
     logboat 替身写入 `audit.fault`；
  5. platoon 重派：脚本调用真实 `POST /api/redispatch` 收到 `202`，工作包为
     `i5:<fault_hop>`；
  6. trace 定位：platoon `/api/trace/tail` 返回 `platoon.redispatch`、trace id 与任务 ID，
     logboat 替身同时记录 `netlink.redispatch`；
  7. 重派收口：重派任务进入终态 `succeeded` 并交付 `i5-netlink-repair`；
  8. 修复重放：清除故障后八跳重放成功，platoon 指标只记录一条任务、无未终态任务、
     成功任务为 1，logboat 仅有一条 `netlink.redispatch`；
  9. 全链收口：八跳恢复全健康，platoon 重派 trace 仍可回溯且不重复。
- 组件模式显式区分并写入报告：
  - platoon：真实子进程 HTTP 服务 + tracekit；
  - quicktunnel / cake-control / tun-cake / fwdstack / certwarden / certmesh / logboat /
    gopaste：全部为进程内合同替身（`contract_double`），实现 I2 的 `/healthz`、
    `/metrics`、`/version`、`/api/trace/tail` 与链路动作。
- 输出 `--json` 摘要与 Markdown 报告（默认
  [`docs/acceptance/p87-i5-netlink-rehearsal.md`](p87-i5-netlink-rehearsal.md)），包含组件模式表、
  链路参数、检查明细与未宣称边界。
- 验收用例：[`tests/acceptance/test_i5_netlink_rehearsal.py`](../../tests/acceptance/test_i5_netlink_rehearsal.py)，
  覆盖合同替身 9/9 闭环与未知故障跳的稳定错误边界。

## 验证

- `PYTHONPATH=src .venv/bin/python -m pytest -q`：`828 passed, 6 skipped`（834 条收集）。
- 合同替身排练：`python scripts/i5_netlink_rehearsal.py --contract-doubles` → `9/9` 通过。
- `ruff check .`、`ruff format --check .`、`mypy`：通过。
- `tools/check_trace.py`：MVP 覆盖 `51/51`。
- `tools/check_docs.py --verify-count`：文档计数与 834 条收集一致。
- `tools/check_health.py`、`tools/check_cli_examples.py`：通过。

## 边界与未宣称项

- 本次真实组件只有 platoon HTTP 服务与 tracekit；八个 I5 网络服务全部是明确标注的
  `contract_double`，合同替身写入的 `netlink.hop.*` / `audit.*` / `netlink.redispatch`
  事件只证明 platoon 重派与 tracekit 链路编排契约，不代表各真实网络服务能力。
- quicktunnel、certmesh、logboat、gopaste 仍处于设计阶段；fwdstack 转发 daemon 与
  cake-control 上游接线尚未完成。本轮不宣称 I5 网络全家桶已在真实集群或真实八项目上
  完成，也不宣称 15 个项目全量真实联调完成。
- 故障与修复由排练脚本在合同替身边界执行；重派任务以组织脚本交付
  `i5-netlink-repair` 记录修复结果，不宣称 platoon 实际操作了网络服务进程。
- 不修改 platoon 任务状态机、HTTP 契约、录制格式与版本号；不创建 tag、不直接修改或
  推送 `main`。
