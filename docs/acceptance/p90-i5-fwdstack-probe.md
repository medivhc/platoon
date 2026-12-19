# P90 · I5 真实 fwdstack 数据面边界探针验收记录（`p90-next`）

- 分支：`p90-next`（基于 `origin/main@1972f6c`，独立 worktree）
- 日期：2026-12-19
- 对应 epic：issue #53 / `docs/INTEGRATION.md` 的 I5（网络全家桶链路与 tracekit 故障串联）
- 关联报告：[`docs/acceptance/p90-i5-fwdstack-probe-report.md`](p90-i5-fwdstack-probe-report.md)

## 背景与剩余场景

P89 为 `scripts/i5_netlink_rehearsal.py` 补齐了 certwarden / cake-control 真实服务边界探针，
但八个 I5 链路跳仍全部为 `contract_double`，且 `fwdstack` 已有可运行的转发 daemon CLI
（`-version`、`-platform-info`、`-check-config`、`-print-config`、`-run-for` 有界生命周期
与 tracekit NDJSON），却尚未纳入真实边界取证。P90 在同一排练脚本中追加可选真实 `fwdstack`
探针：在隔离临时配置与无接口/无路由模式下校验 CLI 表面、配置校验与回显、有界数据面生命
周期及 tracekit 事件，并把“缺少 I2 HTTP 标准接口”的契约差异固定进报告与 JSON 摘要，同时
保持八跳仍为明确标注的合同替身。

## 交付内容

- `scripts/i5_netlink_rehearsal.py`：
  - 新增 `--fwdstack PATH`：以隔离临时 `fwdstack.yaml`（`trace: true`、独立 trace 目录、
    `ifaces: []`、`routes: []`）与独立 `FWDSTACK_CONFIG_DIR` / `FWDSTACK_STATE_DIR` 运行真实
    二进制；校验 `-version` 输出 `fwdstack <version>`、`-platform-info` 含 goos/goarch/
    tun_backend/config_dir/state_dir/shutdown_signals、`-check-config` 输出
    `configuration OK`、`-print-config` 回显 `trace: true` 与 `trace_path`，
    `-run-for 150ms` 启动并输出 `forwarding=udp` 后按 `run_for_elapsed` 正常停止；读取
    tracekit NDJSON 校验 `dataplane.start` / `dataplane.stop` 共享同一 trace id。
  - 以 `-listen 127.0.0.1:0` 被拒绝（非零退出）确认当前 CLI 没有 HTTP 监听参数，并在检查
    明细与报告中记录契约差异
    `contract_gap=no-http-surface/no-prometheus-metrics/no-trace-tail`。
  - 探针只追加到真实组件表与检查明细，组件名为 `fwdstack-probe`（`real_binary`）；
    `fwdstack` 链路跳继续显式标注 `contract_double`，不接入真实八跳链路。JSON 摘要新增
    `fwdstack_probe`（未传时为 `not_run`）。
  - 保留 P87/P88/P89 行为：无探针时仍为 9/9；`--tun-cake` / `--certwarden` /
    `--cake-control` 与 `--require-real` 语义不变；报告标题与默认路径更新为 P90，报告逐项
    写入真实探针边界与未宣称项。
- `tests/acceptance/test_i5_netlink_rehearsal.py`：
  - 保留合同替身 9/9 闭环、未知故障跳、缺失二进制与既有真实探针边界，更新 P90 报告标题与
    摘要断言（`fwdstack_probe=not_run`）；
  - 新增缺失 `--fwdstack` 二进制时的稳定拒绝（返回 `1`、无 traceback、不落报告）；
  - 新增可执行 fwdstack 替身进程探针用例，验证 10/10、`fwdstack-probe` 为 `real_binary`、
    八跳 `contract_double` 不变、检查明细字段与 HTTP 契约差异；
  - 新增 tracekit 事件缺失的失败面用例，验证探针失败会让整次排练返回 `1` 且报告标记
    `9/10` 失败，而链路九项仍保持通过。
- 真实证据报告：
  [`docs/acceptance/p90-i5-fwdstack-probe-report.md`](p90-i5-fwdstack-probe-report.md)，
  由 `fwdstack@b381b88`（`go build ./cmd/fwdstack`）与 P89 的 `certwarden` /
  `cake-control` / `tun-cake` 真实二进制在 `--contract-doubles --require-real` 下跑出
  `12/12` 通过。

## 真实证据明细

命令：

```bash
PYTHONPATH=src python scripts/i5_netlink_rehearsal.py --contract-doubles \
  --tun-cake /tmp/opencode/p89-bin/tun-cake --require-real \
  --certwarden /tmp/opencode/p89-bin/warden-server \
  --cake-control /tmp/opencode/p89-bin/cake-control \
  --fwdstack /tmp/opencode/p90-bin/fwdstack \
  --report docs/acceptance/p90-i5-fwdstack-probe-report.md --json
```

- 链路九项（准备、链路执行、trace 串联、故障注入、platoon 重派、trace 定位、重派收口、
  修复重放、全链收口）全部通过；八个 I5 链路跳仍为 `contract_double`。
- 检查 10/11 保留 P89 的 certwarden / cake-control 真实边界探针结果。
- 检查 12（fwdstack）：
  `version=fwdstack 0.7.0-dev (commit b381b88, built 2026-12-19T00:00:00Z);
  platform=linux/amd64(tun=Linux TUN (/dev/net/tun)); check_config=ok;
  print_config=ok; run_for=0; trace_events=7; trace=0x6b980c7efb0efbc6;
  http_surface=none;
  contract_gap=no-http-surface/no-prometheus-metrics/no-trace-tail`。
- `fwdstack-probe` 在组件表中登记为 `real_binary`；`fwdstack` 链路跳仍为 `contract_double`。

## 验证

- `PYTHONPATH=src python -m pytest tests/acceptance/test_i5_netlink_rehearsal.py -q`：
  `10 passed`。
- `PYTHONPATH=src python -m pytest -q`：`836 passed, 6 skipped`（842 条收集）。
- `ruff check .`、`ruff format --check .`、`mypy`：通过。
- `tools/check_trace.py`：MVP 覆盖 `51/51`。
- `tools/check_docs.py --verify-count`：文档计数与 842 条收集一致。
- `tools/check_health.py`、`tools/check_cli_examples.py`：通过。

## 边界与未宣称项

- 真实 `fwdstack` 探针只在隔离临时配置、无接口/无路由模式下验证单进程 CLI 表面与有界
  数据面生命周期：不打开真实 TUN、不验证 IPv4/IPv6 转发数据面、NAT/端口映射或真实网络
  策略；日志只证明 CLI 输出、退出码与 tracekit NDJSON 共享 trace id 契约。
- `fwdstack` 当前没有 HTTP `/healthz`、`/metrics`、`/version`、`/api/trace/tail` 端点或
  监听参数，与 I2 统一 HTTP 接口契约存在差异；报告对此显式记录，不把 CLI 探针结果等同于
  I2 HTTP 标准接口完成。
- `quicktunnel`、`cake-control`、`tun-cake`、`fwdstack`、`certwarden`、`certmesh`、
  `logboat`、`gopaste` 八个 I5 链路跳仍全部是 `contract_double`，真实探针进程不接入八跳
  链路；quicktunnel / certmesh / logboat / gopaste 仍为设计阶段，fwdstack 的 conntrack /
  NAT / 端口映射与 cake-control 上游接线仍未完成。
- 本轮不宣称 I5 网络全家桶已在真实集群或真实八项目上完成，也不宣称 15 个项目全量真实
  联调完成；不修改 platoon 产品代码、任务状态机、HTTP 契约、录制格式与版本号；不修改
  sibling 仓库；不创建 tag，不直接修改或推送 `main`。
