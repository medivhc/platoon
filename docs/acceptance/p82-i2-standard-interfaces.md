# P82 · I2 标准接口验收记录（`p82-i2-standard-interfaces`）

- 分支：`p82-i2-standard-interfaces`（基于 `origin/main@b396c6a`，独立 worktree）
- 日期：2026-12-19
- 对应 epic：`docs/INTEGRATION.md` 的 I2；组合接口要求 1–4。
- 注册表：`docs/integration-registry.md`。

## 交付内容

- `GET /healthz`（公开）返回 `{ok,status,uptime,version}`；`GET /version`（公开）返回
  `{"version": ...}`，补上 I2 的统一 liveness 与版本发现。
- `GET /metrics` 的 JSON 与 Prometheus 文本新增 HTTP 请求观测：
  `requests_total`、`errors_total`（4xx/5xx）与 `latency_ms_p99`（最近 10000 次已完成
  请求）；Prometheus 名称为 `platoon_requests_total`、`platoon_errors_total`、
  `platoon_latency_ms_p99`。计数器线程安全，按 HTTP 服务进程隔离。
- `GET /api/trace/tail?lines=200` 提供 tracekit NDJSON 尾部文本端点；未开启 trace 时
  返回空 `200 text/plain`，不影响服务。`docs/integration-registry.md` 登记 platoon
  与组合演示服务地址、health/metrics/trace 路径，默认端口互不冲突。
- 运行期环境变量支持 `PLTN_*` 新前缀（`PLTN_API_TOKEN`、`PLTN_API_URL`、
  `PLTN_TRACE*`），历史 `PLATOON_*` 仍可用；同一变量两者都有时 `PLTN_*` 优先。
- 修复分支基线中 `tests/support` 与 `tests/cli/test_http_api.py` 的合并回归（缺失
  `free_port`、`run_cli` 未定义变量、缺失 `threading` / `wait_for_approval` 导入），
  并整理 `tests/e2e/test_integration_crosscheck.py` 的 lint 格式；测试断言语义不变。

## 验收用例

| 场景 | 用例 |
| --- | --- |
| I2 healthz / version / trace tail | `tests/cli/test_http_api.py::test_F_COMM_005_healthz_version_and_trace_tail_are_standard_interfaces` |
| I2 metrics JSON / Prometheus 字段 | `tests/cli/test_http_api.py::test_F_COMM_005_metrics_expose_http_requests_errors_and_p99` |
| PLTN_ 环境变量前缀 | `tests/cli/test_cli_remote_approval.py::test_F_CLI_011_remote_defaults_accept_pltn_env_prefix` |

## 回归结果

- `pytest -q`：见本分支最终验收输出；测试计数同步到 README / 用户指南 / 路线图 / CHANGELOG。
- `ruff check .`、`ruff format --check .`、`mypy`：通过。
- `tools/check_trace.py`：MVP 覆盖保持 `51/51`。
- `tools/check_docs.py --verify-count`、`tools/check_health.py`、`tools/check_cli_examples.py`：通过。
