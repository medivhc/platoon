# P90 · 第五轮长稳回归、基线核对与慢用例持续优化（`p90-par-soak`）

- 分支：`p90-par-soak`（基于 `origin/main@1972f6c`，不直接修改 `main`）
- 日期：2026-12-19
- 类型：并行线长稳回归扩轮次、全量基线核对、慢用例持续优化与文档计数同步
- 相关测试：`tests/e2e/test_rec_stability.py`、`tests/cli/test_http_api.py`、
  `tests/release/test_release_rehearsal.py`、`tests/acceptance/test_members_e2e.py`

## 1. 全量 pytest 基线核对

`origin/main@1972f6c` 已合入 P89-next（I5 真实 certwarden / cake-control 边界探针），
当前收集 **840 条**用例，基线为 `834 passed, 6 skipped`。本轮核对 README、CHANGELOG、
USER-GUIDE、ROADMAP、PLATFORMS 与跨平台看板当前计数均为 `834 passed, 6 skipped`（840 条收集），
无需修正历史阶段验收记录；新增本记录与 README 验收索引后静态文档检查通过。

基线耗时采样（Linux x86_64，CPython 3.13.5，`PYTHONPATH=src`）：

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q --durations=25 --junitxml=/tmp/p90-baseline.xml
```

JUnit 记录的 840 条用例自身耗时合计约 `172.53s`。目录分布：`tests/acceptance` 77.17s
（44.7%）、`tests/release` 41.18s（23.9%）、`tests/contract` 21.18s（12.3%）、
`tests/cli` 20.92s（12.1%）、`tests/e2e` 10.51s（6.1%），其余套件合计不足 1.5s。
前 3 条真实安装旅程合计约 `99.92s`，占全部用例耗时约 `57.9%`，仍是全量耗时主导项。

## 2. 最慢 10 个用例与持续优化动作

基线最慢 10 个用例（合计约 `114.24s`，占全部用例耗时约 `66.2%`）：

| 排名 | 基线耗时 s | 用例 | 本轮处理 |
| ---: | ---: | --- | --- |
| 1 | 39.15 | `tests/acceptance/test_user_journey_pack.py::test_user_installs_then_launches_turns_and_cancels` | 真实 venv 安装与网络引导主导；保留完整安装语义，后续建议共享预构建 wheel / pip 缓存。 |
| 2 | 36.31 | `tests/release/test_install_release.py::test_install_script_reuses_an_existing_venv_without_reinstalling` | 首次安装与复用同测，保留受损 ensurepip 回归语义；`get-pip.py` 下载安装为固定成本。 |
| 3 | 24.46 | `tests/acceptance/test_full_journey.py::test_install_create_org_submit_approve_and_replay` | 真实安装旅程，保留端到端语义；同受网络安装成本影响。 |
| 4 | 1.56 | `tests/acceptance/test_members_e2e.py::test_members_e2e_covers_invitation_acceptance_audit_and_paging` | 已采用按需轮询等待过期页；实测过期 TTL 因 `expires_at` 秒级截断语义不能低于 1s，本轮保留 1s 并记录边界，未改产品行为。 |
| 5 | 1.22 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_explicit_tun_cake_checker` | 真实 `platoon serve` + 9 条链路合同替身与显式检查器路径，保留边界断言。 |
| 6 | 1.20 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_contract_doubles_cover_full_chain` | 全链合同替身验收，保留 9/9 报告断言。 |
| 7 | 1.20 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_surfaces_service_probe_failure` | 服务探针失败面验证，保留稳定失败断言。 |
| 8 | 1.20 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_real_service_boundary_probes` | 真实边界探针路径，保留 11/11 与合同替身边界。 |
| 9 | 1.03 | `tests/release/test_release_metadata.py::test_release_e2e_script_writes_an_acceptance_report` | 发布端到端脚本子进程验收，保留报告断言。 |
| 10 | 1.01 | `tests/e2e/test_integration_engine.py::test_F_AGENT_010_d_engine_trace_id_is_recorded_and_optional` | 引擎 trace 记录与可选路径，保留双向断言。 |

本轮持续优化：`tests/release/test_release_rehearsal.py::test_timeout_kills_the_whole_process_group`
将孙进程晚写延迟 `0.4s → 0.3s`、超时后观察等待 `0.6s → 0.4s`，仍验证超时杀掉整个进程组，
实测单用例从约 `0.80s` 降至约 `0.62s`（墙钟 0.78s / 32,876 KiB）。

## 3. 第五轮长稳回归扩轮次与资源峰值

- `tests/e2e/test_rec_stability.py` 的 72 轮长稳/回放闭环扩展到 **80 轮**（160 个任务）：
  保持断线半写 `invalid_recording`、原子替换恢复与 `ForbiddenModel` 确定性回放断言。
- `tests/cli/test_http_api.py` 的 `POST /api/redispatch` 长稳循环与 G-INT 排练链路循环由
  56 轮扩展到 **64 轮**：交替覆盖默认根角色 `pm` 与显式 `to: dev`，校验任务全部
  `succeeded`、指标收口与监督者 `normal`；默认 serve 未启用 tracekit 时 G-INT 用例按
  既有约定显式 skip trace 断言。
- 单用例资源观测（`/usr/bin/time -v`，Linux x86_64，CPython 3.13.5）：

| 用例 | 轮次 | pytest 耗时 | 墙钟耗时 | 最大常驻内存（RSS） | 结果 |
| --- | ---: | ---: | ---: | ---: | --- |
| `test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable` | 80 | 0.29s | 0.44s | 46,148 KiB（约 45.1 MiB） | 通过 |
| `test_F_COMM_004_redispatch_long_run_repeated_cycles_stay_consistent` | 64 | 0.41s | 0.53s | 48,360 KiB（约 47.2 MiB） | 通过 |
| `test_F_COMM_004_gint_rehearsal_long_run_stability_and_trace_recovery` | 64 | 0.27s | 0.39s | 38,588 KiB（约 37.7 MiB） | tracekit 关闭时 skip |
| 上述两条 HTTP 用例同进程顺序运行 | 64 | 0.33s | 0.46s | 38,604 KiB（约 37.7 MiB） | 1 passed, 1 skipped |

本轮单用例观测最高峰值 `48,360 KiB`（约 47.2 MiB），较 P89 的 `44,960 KiB` 略有上升，
主要来自并发/轮次扩大的解释器峰值波动，扩轮后仍保持亚秒级，无持续内存增长迹象。

## 4. 文档计数与验收索引同步

- `docs/ROADMAP.md` 顶部追加 P90 第五轮长稳、全量基线核对与慢用例优化摘要，当前基线保持
  `834 passed, 6 skipped`，并追加 P90 章节。
- `README.md` 验收索引追加本记录入口。
- `README.md` / `CHANGELOG.md` / `docs/USER-GUIDE.md` / `docs/ROADMAP.md` /
  `docs/PLATFORMS.md` / `docs/cross-platform.md` 当前计数已一致为 `834 passed, 6 skipped`
  （840 条收集）；历史阶段验收记录保留各自当时计数，不改写历史。

## 5. 最终验证结果（2026-12-19）

- `PYTHONPATH=src .venv/bin/python -m pytest -q`：`834 passed, 6 skipped in 222.30s (0:03:42)`
- `ruff check .`：通过
- `ruff format --check .`：通过
- `mypy`：通过
- `python tools/check_docs.py --verify-count`：通过（840 collected）
- `python tools/check_trace.py`：通过
- `python tools/check_health.py`：通过

## 6. 边界

本轮扩展既有长稳循环轮次、优化测试等待方式并同步文档，不改变任务状态机、调度、HTTP
路由语义、错误码、录制格式、依赖或版本号；最慢 3 条真实安装旅程仍保留完整安装语义，
后续可继续通过预构建 wheel / pip 缓存降低网络安装成本，而不以跳过或弱化断言换取速度。
