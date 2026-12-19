# P89 · I5 真实服务边界探针验收记录（`p89-next`）

- 分支：`p89-next`（基于 `origin/main@f26fee4`，独立 worktree）
- 日期：2026-12-19
- 对应 epic：issue #53 / `docs/INTEGRATION.md` 的 I5（网络全家桶链路与 tracekit 故障串联）
- 关联报告：[`docs/acceptance/p89-i5-service-probes-report.md`](p89-i5-service-probes-report.md)

## 背景与剩余场景

P87 的 `scripts/i5_netlink_rehearsal.py` 以真实 `platoon serve` 加八个 `contract_double`
跑通八跳排练；P88 让八个替身的 `/metrics` 对齐 Prometheus 文本，并接入可选真实
`tun-cake netlink check` 检查器，但八个 I5 链路跳仍全部是合同替身。进一步检查发现，
`certwarden`（`warden-server serve`）与 `cake-control`（`cake-control -config`）已经可以
以独立临时配置启动真实 HTTP 进程，但两者与 I2 统一接口契约存在可观测差异，且尚未接入
真实八跳链路。P89 补齐“真实服务边界探针”场景：在不夸大为真实全网链的前提下，用真实
二进制核实健康、就绪、认证、版本与 Prometheus 指标表面契约，并把契约差异固定进报告与
JSON 摘要。

## 交付内容

- `scripts/i5_netlink_rehearsal.py`：
  - 新增 `--certwarden PATH`：启动真实 `warden-server serve --config <隔离临时配置>`，
    使用独立临时 `data_dir`、`backup_dir` 与 `admin_socket`，探针校验 `/healthz` 为
    `200` 纯文本 `ok`、`/readyz` 为 `200` 且 `database` / `master_key` /
    `token_signing_key` 均 `ok`、`/metrics` 为含 `certwarden_http_requests_total` 的
    Prometheus 文本，并记录 `/version` 与 `/api/trace/tail` 为 `404` 的契约差异。
  - 新增 `--cake-control PATH`：启动真实 `cake-control -config <隔离临时配置>`，
    使用独立临时 SQLite 数据库、Unix socket、loopback TCP 监听、随机端口与临时
    `auth_token`，探针校验无认证 `/v1/healthz` / `/metrics` 返回 `401` RFC 7807
    `server.unauthorized`、Bearer 认证后 `/v1/healthz` 为 `200 {"status":"ok"}`、
    `/v1/version` 的 `apiVersion` 为 `cake-control/v1`、`/metrics` 为含
    `cake_control_build_info` 的 Prometheus 文本、未激活策略时 `/v1/readyz` 返回
    `503 server.not_ready`（detail `state=pending applied=0`），并记录顶层 `/healthz`、
    `/version`、`/api/trace/tail` 为 `404` 及 `/v1` 前缀 / Bearer 认证差异。
  - 两个探针都只追加到真实组件表与检查明细，组件名分别为 `certwarden-probe` /
    `cake-control-probe`（`real_binary`）；`certwarden` 与 `cake-control` 链路跳继续显式
    标注 `contract_double`，不接入真实八跳链路。JSON 摘要新增
    `certwarden_probe` / `cake_control_probe`（未传时为 `not_run`）。
  - 保留 P87/P88 行为：无探针时仍为 9/9（`tun_cake_check=not_run`），原有
    `--tun-cake`、`--require-real` 与稳定错误文本不变；报告标题与默认路径更新为 P89，
    报告逐项写入真实探针边界与未宣称项。
- `tests/acceptance/test_i5_netlink_rehearsal.py`：
  - 保留合同替身 9/9 闭环、未知故障跳、缺失 tun-cake、`--require-real` 与真实
    tun-cake 检查器替身边界，并断言 P89 报告标题与探针 `not_run` 标记；
  - 新增缺失 `--certwarden` / `--cake-control` 二进制时的稳定拒绝（返回 `1`、无
    traceback、不落报告）；
  - 新增可执行 certwarden / cake-control 替身进程探针用例，验证 11/11、两个
    `real_binary` 探针组件、八跳 `contract_double` 不变、契约差异明细与真实组件边界；
  - 新增认证契约破坏（无认证仍返回 `200`）的失败面用例，验证探针失败会让整次排练
    返回 `1` 且报告标记 `9/10` 失败，而链路九项仍保持通过。
- 真实证据报告：
  [`docs/acceptance/p89-i5-service-probes-report.md`](p89-i5-service-probes-report.md)，
  由 `certwarden@9835463`（`go build ./cmd/warden-server`）、
  `cake-control@8f764c3`（`go build ./cmd/cake-control`）与
  `tun-cake@a10c467`（`go build ./cmd/tun-cake`）构建的真实二进制在
  `--contract-doubles --require-real` 下跑出 `11/11` 通过。

## 真实证据明细

命令：

```bash
python scripts/i5_netlink_rehearsal.py --contract-doubles \
  --tun-cake /tmp/opencode/p89-bin/tun-cake --require-real \
  --certwarden /tmp/opencode/p89-bin/warden-server \
  --cake-control /tmp/opencode/p89-bin/cake-control \
  --report docs/acceptance/p89-i5-service-probes-report.md --json
```

- 链路九项（准备、链路执行、trace 串联、故障注入、platoon 重派、trace 定位、重派收口、
  修复重放、全链收口）全部通过；八个 I5 链路跳仍为 `contract_double`。
- 检查 10（certwarden）：`healthz=200(ok); readyz=200(status=ready,checks=3/3);
  metrics=200(prom=yes); version=404; trace_tail=404;
  contract_gap=healthz-text/no-version/no-trace-tail`。
- 检查 11（cake-control）：`noauth_healthz=401(code=server.unauthorized);
  auth_healthz=200; version=200(api=cake-control/v1);
  readyz=503(code=server.not_ready); metrics=200(prom=yes); metrics_noauth=401;
  top_healthz=404; top_version=404; trace_tail=404;
  contract_gap=v1-prefix/bearer-auth/readyz-503-before-policy/no-trace-tail`。
- `tun-cake` 检查器 `netlink check` 在同一次排练中通过，报告组件表同时登记
  `tun-cake-netlink-check`、`certwarden-probe`、`cake-control-probe` 为 `real_binary`。

## 验证

- `PYTHONPATH=src python -m pytest tests/acceptance/test_i5_netlink_rehearsal.py -q`：
  `8 passed`。
- `PYTHONPATH=src python -m pytest -q`：`834 passed, 6 skipped`（840 条收集）。
- `ruff check .`、`ruff format --check .`、`mypy`：通过。
- `tools/check_trace.py`：MVP 覆盖 `51/51`。
- `tools/check_docs.py --verify-count`：文档计数与 840 条收集一致，修复 P88 合并后
  ROADMAP 仍为 828 的计数漂移。
- `tools/check_health.py`、`tools/check_cli_examples.py`：通过。

## 边界与未宣称项

- 真实探针仅验证独立临时配置下单进程的 HTTP 表面契约：certwarden 不执行证书签发 /
  分发 / 真实 tracekit 事件串联；cake-control 不创建或激活策略、不运行 TUN 数据面，
  也不验证整形转发能力。
- `quicktunnel`、`cake-control`、`tun-cake`、`fwdstack`、`certwarden`、`certmesh`、
  `logboat`、`gopaste` 八个 I5 链路跳仍全部是 `contract_double`，真实探针进程不接入
  八跳链路；本轮不宣称 I5 网络全家桶已在真实集群或真实八项目上完成，也不宣称 15 个
  项目全量真实联调完成。
- 故障注入与修复仍由排练脚本在合同替身边界执行；platoon 重派任务以组织脚本交付
  `i5-netlink-repair` 记录修复收口。
- 不修改 platoon 产品代码、任务状态机、HTTP 契约、录制格式与版本号；不修改 sibling
  仓库；不创建 tag，不直接修改或推送 `main`。
