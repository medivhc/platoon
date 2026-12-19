# P88 · I5 真实 tun-cake netlink 检查器接入验收记录（`p88-next`）

- 分支：`p88-next`（基于 `origin/main@235fdea`，独立 worktree）
- 日期：2026-12-19
- 对应 epic：issue #53 / `docs/INTEGRATION.md` 的 I5（网络全家桶链路与 tracekit 故障串联）
- 关联报告：[`docs/acceptance/p88-i5-tun-cake-check-report.md`](p88-i5-tun-cake-check-report.md)

## 背景与剩余场景

P87 的 `scripts/i5_netlink_rehearsal.py` 已生成 tun-cake `netlink` 兼容格式的 JSON chain
registry，但未真正调用 `tun-cake netlink check`；同时八个合同替身的 `/metrics` 返回 JSON，
而真实 tun-cake 检查器按 I2 的另一种合法格式解析 Prometheus 文本，导致生成的注册表无法被
真实检查器通过。P88 补齐这两项 I5 未覆盖场景：让排练产物可被真实 tun-cake 校验，并显式接入
可选真实二进制与 `--require-real` 边界。

## 交付内容

- `scripts/i5_netlink_rehearsal.py`：
  - 八个 I5 合同替身的 `/metrics` 改为标准 Prometheus 文本，暴露 `requests_total`、
    `errors_total`、`latency_ms_p99` 与 `i5_hops_total`，与 I2 及 tun-cake `netlink check`
    解析契约一致。
  - 新增 `--tun-cake PATH`：调用真实二进制执行
    `tun-cake netlink check -registry <生成的 JSON> -trace-id <共享 trace> -json`，结果纳入
    “trace 串联”检查；真实检查器以 `tun-cake-netlink-check` 组件登记为 `real_binary`，
    未传时报告明确写出 `tun_cake_check=not_run`。
  - 新增 `--require-real`：要求必须存在真实 tun-cake 可执行文件，缺失时稳定返回 `1` 且不落
    报告；`--contract-doubles` 下仍可通过显式 `--tun-cake` 指定真实检查器。
  - 报告标题与默认输出更新为 P88，保留八个网络服务全部为 `contract_double` 的逐项标注；
    真实检查器只证明注册表、健康、Prometheus 指标与共享 trace 文件契约，不把合同替身夸大为
    真实网络服务。
- `tests/acceptance/test_i5_netlink_rehearsal.py`：
  - 原合同替身 9/9 闭环继续守护，并断言 `tun_cake_check=not_run` 与 Prometheus 指标说明；
  - 新增显式 `--tun-cake` 缺失二进制拒绝、`--require-real` 缺真实 tun-cake 拒绝两条稳定错误
    边界；
  - 新增可执行检查器替身用例，验证 `netlink check -registry ... -trace-id ... -json` 参数
    形状、`real_binary` 组件标记与报告中 `tun_cake_check=PASS`。
- 真实证据报告：
  [`docs/acceptance/p88-i5-tun-cake-check-report.md`](p88-i5-tun-cake-check-report.md)，由
  `tun-cake` 仓库 `7ea2803` 构建的真实二进制在 `--require-real` 下跑出 `9/9` 通过，包含
  `tun-cake-netlink-check=real_binary` 与八跳 `contract_double` 标注。

## 验证

- `PYTHONPATH=src .venv/bin/python -m pytest -q`：`831 passed, 6 skipped`（837 条收集）。
- 真实检查器排练：`python scripts/i5_netlink_rehearsal.py --contract-doubles \
  --tun-cake /tmp/opencode/p88-bin/tun-cake --require-real` → `9/9` 通过。
- `ruff check .`、`ruff format --check .`、`mypy`：通过。
- `tools/check_trace.py`：MVP 覆盖 `51/51`。
- `tools/check_docs.py --verify-count`：文档计数与 837 条收集一致。
- `tools/check_health.py`、`tools/check_cli_examples.py`：通过。

## 边界与未宣称项

- 本次真实组件为 platoon HTTP 服务/tracekit 与真实 tun-cake `netlink check` 检查器；
  quicktunnel、cake-control、tun-cake、fwdstack、certwarden、certmesh、logboat、gopaste
  八个服务跳仍全部是 `contract_double`，不宣称真实八项目或 15 项目全量联调完成。
- 真实 tun-cake 检查器只读取健康、指标与 trace 文件并验证共享 trace id，不运行真实数据面
  分流、转发、证书签发、审计或分享；故障注入与修复仍由排练脚本在合同替身边界执行。
- 不修改 platoon 任务状态机、HTTP 契约、录制格式与版本号；不创建 tag、不直接修改或推送
  `main`。
