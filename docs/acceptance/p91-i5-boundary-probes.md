# P91 · I5 真实 tun-cake / agent-runtime / agent-fleet 边界探针验收记录（`p91-next`）

- 分支：`p91-next`（基于 `origin/main@75894ac`，独立 worktree）
- 日期：2026-12-19
- 对应 epic：issue #53 / `docs/INTEGRATION.md` 的 I5（网络全家桶链路与 tracekit 故障串联）及 I2 标准接口边界取证
- 关联报告：[`docs/acceptance/p91-i5-boundary-probes-report.md`](p91-i5-boundary-probes-report.md)

## 背景与剩余场景

P90 已为 `scripts/i5_netlink_rehearsal.py` 补齐 certwarden / cake-control / fwdstack 真实边界
探针，但八个 I5 链路跳仍全部为 `contract_double`，其中 `tun-cake` 只通过 `--tun-cake`
执行 `netlink check`，尚未对 daemon 的 HTTP/指标/状态/tracekit 表面做独立取证；
`agent-runtime` 与 `agent-fleet` 虽然分别具备 I2 标准接口与协调器 HTTP 端点，也没有在排练
脚本中留下真实进程探针与契约差异证据。P91 在同一脚本中追加三个可选真实边界探针，同时
保持八个 I5 链路跳仍为明确标注的合同替身。

## 交付内容

- `scripts/i5_netlink_rehearsal.py`：
  - 新增 `--tun-cake-probe PATH`：以隔离临时目录、临时 TUN 名称、随机空闲端口的
    `-metrics-listen`、空 `-socket` 与独立 trace 目录启动 `tun-cake -run`；校验 `version`、
    CLI 配置回显、`/healthz`（JSON `ok`/`ready`）、`/metrics`（含 `tun_cake_build_info` 与
    `tun_cake_up` 的 Prometheus 文本）、`/status`、`/version` 与 tracekit
    `session.start` / `session.stop` 共享 trace id，并记录 `/api/trace/tail` 为 404 的契约差异
    `no-trace-tail`。独立于 `--tun-cake` 的 `netlink check`，组件名 `tun-cake-probe` 标注
    `real_binary`。
  - 新增 `--agent-runtime PATH`：以隔离临时配置（`provider.base_url` 为空，进入仅恢复模式）
    运行 `version`、`doctor`、`serve`；校验自动生成的 `0600` `api-token`、公开 `/healthz`、
    `/version`、`/metrics`（Prometheus 文本与 `?format=json`）、`/api/trace/tail`、无认证
    `/v1/healthz` 返回 401 `unauthorized`、Bearer `/v1/healthz` / `/v1/version`，以及
    tracekit `process.start` / `process.stop` / `api.request` 共享 trace id；组件名
    `agent-runtime-probe` 标注 `real_binary`。
  - 新增 `--agent-fleet PATH`：以隔离临时配置、SQLite 数据目录、coordinator 锁与 `0600`
    token 文件运行 `version`、`doctor`、`coord`；校验公开 `/v1/healthz`、`/v1/version`、
    无认证 `/v1/nodes` 返回 401 `unauthorized`、Bearer `/v1/nodes` 与 `/v1/metrics`
    （Prometheus 文本），并记录顶层 `/healthz`、`/version`、`/metrics` 为 404、
    `/v1/metrics` 需要认证以及缺少 trace 尾部接口的契约差异
    `v1-prefix/metrics-auth/no-trace-tail`；组件名 `agent-fleet-probe` 标注 `real_binary`。
  - 三个探针只追加真实组件表与检查明细，不接入八跳链路；JSON 摘要新增
    `tun_cake_probe` / `agent_runtime_probe` / `agent_fleet_probe`（未传时为 `not_run`）。
  - 保留 P87/P88/P89/P90 行为：无探针时仍为 9/9；`--tun-cake` / `--certwarden` /
    `--cake-control` / `--fwdstack` 与 `--require-real` 语义不变；报告标题与默认路径更新为
    P91，报告逐项写入三个新探针的真实边界与未宣称项。
- `tests/acceptance/test_i5_netlink_rehearsal.py`：
  - 更新 P91 报告标题、摘要与边界断言，补齐 `tun-cake-probe` / `agent-runtime` /
    `agent-fleet` 缺失二进制时的稳定拒绝（返回 `1`、无 traceback、不落报告）；
  - 新增三个可执行替身进程的组合探针用例，验证 12/12、三个探针组件为 `real_binary`、
    八跳仍为 `contract_double`、检查明细字段与契约差异；
  - 新增探针失败面用例（agent-runtime 缺少 trace 事件 / agent-fleet metrics 未鉴权），
    验证整次排练返回 `1` 且报告标记 `9/11` 失败，而链路九项仍保持通过。
- 真实证据报告：
  [`docs/acceptance/p91-i5-boundary-probes-report.md`](p91-i5-boundary-probes-report.md)，
  由 P91 新构建的 `tun-cake@0.5.0`、`agent-runtime@0.8.0-dev`、`agent-fleet@dev` 与 P89/P90
  的 certwarden / cake-control / fwdstack / tun-cake 二进制在 `--contract-doubles --require-real`
  下跑出 `15/15` 通过。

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
  --report docs/acceptance/p91-i5-boundary-probes-report.md --json
```

- 链路九项（准备、链路执行、trace 串联、故障注入、platoon 重派、trace 定位、重派收口、
  修复重放、全链收口）全部通过；八个 I5 链路跳仍为 `contract_double`。
- 检查 10/11/12 保留 P89/P90 的 certwarden / cake-control / fwdstack 真实边界探针结果。
- 检查 13（tun-cake）：
  `cli_version=0.5.0; config=ok; healthz=200(status=ready); metrics=200(prom=yes);
  status=200; http_version=200; trace_tail=404; trace_events=4; trace=0x... (match=yes);
  run_rc=0; contract_gap=no-trace-tail`。
- 检查 14（agent-runtime）：
  `version=0.8.0-dev; doctor=ok; token=0o600; healthz=200; version_http=200;
  metrics=200(prom=yes); metrics_json=200; v1_noauth=401; v1_auth=200; v1_version=200;
  trace_tail=200(events=22,api=yes); trace_events=25; trace=0x... (match=yes);
  run_rc=0; contract_gap=none`。
- 检查 15（agent-fleet）：
  `version=agent-fleet dev (commit unknown, built unknown); doctor=ok; token=0o600;
  healthz=200; version_http=200; nodes_noauth=401; nodes_auth=200; metrics=200(prom=yes);
  metrics_noauth=401; top_healthz=404; top_version=404; top_metrics=404; trace_tail=404;
  trace=none; run_rc=0; contract_gap=v1-prefix/metrics-auth/no-trace-tail`。
- 三个新探针在组件表中登记为 `real_binary`；`tun-cake` / `fwdstack` 等链路跳仍为
  `contract_double`。

## 验证

- `PYTHONPATH=src python -m pytest tests/acceptance/test_i5_netlink_rehearsal.py -q`：
  `12 passed`。
- `PYTHONPATH=src python -m pytest -q`：`838 passed, 6 skipped`（844 条收集）。
- `ruff check .`、`ruff format --check .`、`mypy`：通过。
- `tools/check_trace.py`：MVP 覆盖 `51/51`。
- `tools/check_docs.py --verify-count`：文档计数与 844 条收集一致。
- `tools/check_health.py`、`tools/check_cli_examples.py`：通过。

## 边界与未宣称项

- 真实 `tun-cake` 探针只在隔离临时配置、临时 TUN 名称、空控制 socket 与独立 trace 目录下
  验证单进程 CLI/配置、HTTP `/healthz`（JSON）、`/metrics`、`/status`、`/version` 与
  tracekit `session.start` / `session.stop` 共享 trace id；不发送真实数据包、不验证整形
  队列、转发或策略效果。真实二进制需要可用的 TUN 设备/权限（测试替身不创建 TUN）。
- `tun-cake` daemon 当前没有 `/api/trace/tail` HTTP 端点（返回 404），与 I2 trace 尾部
  统一入口存在差异；探针报告显式记录，不把 trace 落盘文件等同于 HTTP trace 接口。
- 真实 `agent-runtime` 探针以空 `provider.base_url` 进入仅恢复模式，只验证 `version`、
  `doctor`、`serve`、I2 公开端点、Bearer `/v1/*` 认证、Prometheus/JSON 指标与 tracekit
  进程/API 生命周期；不调用模型、不运行会话、工具或沙箱任务，不证明真实 provider/凭据/
  任务执行能力。
- 真实 `agent-fleet` 探针只验证 `version`、`doctor`、`coord`、公开 `/v1/healthz`、
  `/v1/version`、Bearer `/v1/nodes` 与 `/v1/metrics` 表面契约；顶层标准路径为 404、
  `/v1/metrics` 需要认证、未接入 tracekit，与 I2 统一契约存在差异；探针不注册节点、
  不创建任务、不验证调度、SSE 或 agent-runtime 真实执行链。
- `quicktunnel`、`cake-control`、`tun-cake`、`fwdstack`、`certwarden`、`certmesh`、
  `logboat`、`gopaste` 八个 I5 链路跳仍全部是 `contract_double`，真实探针进程不接入八跳
  链路；`quicktunnel` / `certmesh` / `logboat` / `gopaste` 仍为设计阶段，`fwdstack` 的
  conntrack / NAT / 端口映射与 `cake-control` 上游接线仍未完成。
- 本轮不宣称 I5 网络全家桶已在真实集群或真实八项目上完成，也不宣称 15 个项目全量真实
  联调完成；不修改 platoon 产品代码、任务状态机、HTTP 契约、录制格式与版本号；不修改
  sibling 仓库；不创建 tag，不直接修改或推送 `main`。
