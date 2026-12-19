# P91 · 第六轮长稳回归、基线核对与慢用例持续优化（`p91-par-soak`）

- 分支：`p91-par-soak`（基于 `origin/main@75894ac`，独立 worktree，不直接修改 `main`）
- 日期：2026-12-19
- 类型：并行线长稳回归扩轮次、全量基线核对、慢用例持续优化与文档计数同步
- 相关测试：`tests/e2e/test_rec_stability.py`、`tests/cli/test_http_api.py`、
  `tests/acceptance/test_i5_netlink_rehearsal.py`、`tests/acceptance/test_gint_rehearsal.py`、
  `tests/cli/test_cli_usage_examples.py`

## 1. 全量 pytest 基线核对

`origin/main@75894ac` 已合入 P90-next（I5 真实 fwdstack 数据面边界探针），当前收集
**842 条**用例，基线为 `836 passed, 6 skipped`。本轮核对 README、CHANGELOG、USER-GUIDE、
ROADMAP 与 PLATFORMS 当前计数均为 `836 passed, 6 skipped`；同时发现
`docs/cross-platform.md` 后续基线仍停留在 P89 的 `834 passed, 6 skipped`（该页不在
`check_docs.py` 自动计数覆盖范围），本轮已同步为 `836 passed, 6 skipped`，历史阶段
验收记录保留各自当时计数。

基线耗时采样（Linux x86_64，CPython 3.13.5，`PYTHONPATH=src`）：

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q --durations=25 --junitxml=/tmp/p91-baseline.xml
# 836 passed, 6 skipped in 188.19s (0:03:08)
```

JUnit 记录的 842 条用例自身耗时合计约 `185.37s`。目录分布：`tests/acceptance` 88.10s
（47.5%）、`tests/release` 41.97s（22.6%）、`tests/contract` 22.20s（12.0%）、
`tests/cli` 21.37s（11.5%）、`tests/e2e` 10.33s（5.6%），其余套件合计不足 1.4s。
前 3 条真实安装旅程合计约 `110.10s`，占全部用例耗时约 `59.4%`，仍是全量耗时主导项。

## 2. 最慢 10 个用例与持续优化动作

基线最慢 10 个用例（合计约 `124.38s`，占全部用例耗时约 `67.1%`）：

| 排名 | 基线耗时 s | 用例 | 本轮处理 |
| ---: | ---: | --- | --- |
| 1 | 42.50 | `tests/acceptance/test_user_journey_pack.py::test_user_installs_then_launches_turns_and_cancels` | 真实 venv 安装与网络引导主导；保留完整安装语义，后续建议共享预构建 wheel / pip 缓存。 |
| 2 | 37.24 | `tests/release/test_install_release.py::test_install_script_reuses_an_existing_venv_without_reinstalling` | 首次安装与复用同测，保留受损 ensurepip 回归语义；`get-pip.py` 下载安装为固定成本。 |
| 3 | 30.36 | `tests/acceptance/test_full_journey.py::test_install_create_org_submit_approve_and_replay` | 真实安装旅程，保留端到端语义；同受网络安装成本影响。 |
| 4 | 1.71 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_surfaces_fwdstack_probe_failure` | 排练脚本健康/终态轮询间隔由 `0.05s` 收紧到 `0.01s`，保留失败面与契约差异断言。 |
| 5 | 1.70 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_real_service_boundary_probes` | 同上收紧本地健康轮询粒度，保留真实探针 12/12 与合同替身边界。 |
| 6 | 1.57 | `tests/acceptance/test_members_e2e.py::test_members_e2e_covers_invitation_acceptance_audit_and_paging` | 已按需轮询过期页；`expires_at` 秒级截断使 1s TTL 为稳定下界，保留不变。 |
| 7 | 1.20 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_surfaces_service_probe_failure` | 收紧本地健康/任务轮询间隔，保留探针失败断言。 |
| 8 | 1.08 | `tests/release/test_release_metadata.py::test_release_e2e_script_writes_an_acceptance_report` | 发布端到端脚本子进程验收，保留报告与边界断言。 |
| 9 | 1.01 | `tests/e2e/test_integration_engine.py::test_F_AGENT_010_d_engine_trace_id_is_recorded_and_optional` | 引擎 trace 记录与可选路径，保留双向断言。 |
| 10 | 1.01 | `tests/acceptance/test_e2e_release.py::test_e2e_release_covers_replay_boundaries` | 脚本 14 项回放边界验收，保留全部报告断言。 |

本轮持续优化：`scripts/i5_netlink_rehearsal.py` 与 `scripts/gint_rehearsal.py` 的
本地健康/终态 `_wait_until` 轮询间隔由 `0.05s` 收紧到 `0.01s`，减少本地服务就绪
等待延迟；`tests/cli/test_cli_usage_examples.py::test_member_examples_execute_in_sequence`
的服务健康轮询由 `0.1s` 收紧到 `0.02s`（基线 0.97s，复测约 0.87s）。全部验收断言与
真实安装旅程语义保持不变。

## 3. 第六轮长稳回归扩轮次与资源峰值

- `tests/e2e/test_rec_stability.py` 的 80 轮长稳/回放闭环扩展到 **88 轮**（176 个任务）：
  保持断线半写 `invalid_recording`、原子替换恢复与 `ForbiddenModel` 确定性回放断言。
- `tests/cli/test_http_api.py` 的 `POST /api/redispatch` 长稳循环与 G-INT 排练链路循环由
  64 轮扩展到 **72 轮**：交替覆盖默认根角色 `pm` 与显式 `to: dev`，校验任务全部
  `succeeded`、指标收口与监督者 `normal`；默认 serve 未启用 tracekit 时 G-INT 用例按
  既有约定显式 skip trace 断言。
- 单用例资源观测（`/usr/bin/time -v`，Linux x86_64，CPython 3.13.5）：

| 用例 | 轮次 | pytest 耗时 | 墙钟耗时 | 最大常驻内存（RSS） | 结果 |
| --- | ---: | ---: | ---: | ---: | --- |
| `test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable` | 88 | 0.21s | 0.36s | 47,052 KiB（约 45.9 MiB） | 通过 |
| `test_F_COMM_004_redispatch_long_run_repeated_cycles_stay_consistent` | 72 | 0.31s | 0.42s | 48,780 KiB（约 47.6 MiB） | 通过 |
| `test_F_COMM_004_gint_rehearsal_long_run_stability_and_trace_recovery` | 72 | 0.29s | 0.40s | 38,920 KiB（约 38.0 MiB） | tracekit 关闭时 skip |
| 上述两条 HTTP 用例同进程顺序运行 | 72 | 0.34s | 0.45s | 38,944 KiB（约 38.0 MiB） | 1 passed, 1 skipped |

本轮单用例观测最高峰值 `48,780 KiB`（约 47.6 MiB），与 P90 的 `48,360 KiB` 基本持平，
扩轮后仍保持亚秒级，无持续内存增长迹象。

## 4. 文档计数与验收索引同步

- `docs/ROADMAP.md` 顶部追加 P91 第六轮长稳、全量基线核对与慢用例优化摘要，当前基线保持
  `836 passed, 6 skipped`，并追加 P91 章节。
- `README.md` 验收索引追加本记录入口。
- `README.md` / `CHANGELOG.md` / `docs/USER-GUIDE.md` / `docs/ROADMAP.md` /
  `docs/PLATFORMS.md` / `docs/cross-platform.md` 当前计数统一为 `836 passed, 6 skipped`
  （842 条收集）；历史阶段验收记录保留各自当时计数，不改写历史。

## 5. 最终验证结果（2026-12-19）

- `PYTHONPATH=src .venv/bin/python -m pytest -q`：`836 passed, 6 skipped in 206.99s (0:03:26)`
- `ruff check .`：通过
- `ruff format --check .`：通过
- `mypy`：通过
- `python tools/check_docs.py --verify-count`：通过（842 collected）
- `python tools/check_trace.py`：通过
- `python tools/check_health.py`：通过

## 6. 边界

本轮扩展既有长稳循环轮次、优化排练/示例本地轮询等待方式并同步文档，不改变任务状态机、
调度、HTTP 路由语义、错误码、录制格式、依赖或版本号；最慢 3 条真实安装旅程仍保留完整
安装语义，后续可继续通过预构建 wheel / pip 缓存降低网络安装成本，而不以跳过或弱化断言
换取速度。
