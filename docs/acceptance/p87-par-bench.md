# P87 第二轮 · 全量耗时 Top-20 归因与长稳再扩一轮（`p87-par-bench`）

- 分支：`p87-par-bench`（基于 `origin/main@8963435`，不直接修改 `main`）
- 日期：2026-12-19
- 类型：并行线性能基线采样与长稳回归扩轮次（不改产品行为）
- 相关测试：`tests/e2e/test_rec_stability.py`、`tests/cli/test_http_api.py`

## 1. 基线与测试计数

`origin/main@8963435` 已合入 P87 第一轮（长稳 52 轮 / 重派 36 轮 + G-INT 链路覆盖），
本轮基线保持 `826 passed, 6 skipped`（832 条收集）。本轮只扩大既有长稳循环轮次，
不新增测试用例，因此 `README.md`、`CHANGELOG.md`、`docs/USER-GUIDE.md`、`docs/ROADMAP.md`
与 `docs/PLATFORMS.md` 的当前计数仍为 `826 passed, 6 skipped`；`docs/ROADMAP.md` 中 P86
执行结果里残留的“830 条收集”已更正为“832 条收集”。验收索引新增本文档入口。

## 2. 全量 pytest 基线耗时 Top-20 与最慢模块归因

基线命令（Linux x86_64，CPython 3.13.18，`PYTHONPATH=src`）：

```bash
python -m pytest -q --durations=30 --junitxml=/tmp/p87bench-baseline.xml
# 826 passed, 6 skipped in 217.94s (0:03:37)
```

JUnit 记录的 832 条用例自身耗时合计 217.20s，Top-20 合计 158.06s（占 72.8%）：

| 排名 | 用例耗时 s | 用例 | 状态 |
| ---: | ---: | --- | --- |
| 1 | 47.58 | `tests/acceptance/test_user_journey_pack.py::test_user_installs_then_launches_turns_and_cancels` | pass |
| 2 | 47.07 | `tests/acceptance/test_full_journey.py::test_install_create_org_submit_approve_and_replay` | pass |
| 3 | 46.45 | `tests/release/test_install_release.py::test_install_script_reuses_an_existing_venv_without_reinstalling` | pass |
| 4 | 3.08 | `tests/acceptance/test_members_e2e.py::test_members_e2e_covers_invitation_acceptance_audit_and_paging` | pass |
| 5 | 1.36 | `tests/cli/test_p45_members_ux.py::test_invitation_page_explains_expired_and_revoked` | pass |
| 6 | 1.20 | `tests/release/test_release_rehearsal.py::test_timeout_kills_the_whole_process_group` | pass |
| 7 | 1.08 | `tests/cli/test_cli.py::test_run_announces_when_a_task_needs_human_approval` | pass |
| 8 | 1.02 | `tests/acceptance/test_e2e_release.py::test_e2e_release_covers_replay_boundaries` | pass |
| 9 | 1.01 | `tests/release/test_release_metadata.py::test_release_e2e_script_writes_an_acceptance_report` | pass |
| 10 | 1.01 | `tests/e2e/test_integration_engine.py::test_F_AGENT_010_d_engine_trace_id_is_recorded_and_optional` | pass |
| 11 | 1.01 | `tests/e2e/test_sup.py::test_F_SUP_001_b_idle_agents_are_not_mistaken_for_lost` | pass |
| 12 | 0.96 | `tests/acceptance/test_gint_rehearsal.py::test_gint_rehearsal_contract_doubles_cover_full_loop` | pass |
| 13 | 0.93 | `tests/bench/test_bench_thresholds.py::test_hot_path_median_stays_within_budget[spec-yaml-parse[roles=50]]` | pass |
| 14 | 0.79 | `tests/cli/test_cli_usage_examples.py::test_member_examples_execute_in_sequence` | pass |
| 15 | 0.61 | `tests/cli/test_cli_members.py::test_invite_accept_and_list_invitations` | pass |
| 16 | 0.59 | `tests/cli/test_cli_ux.py::test_each_subcommand_help_has_a_runnable_example` | pass |
| 17 | 0.59 | `tests/acceptance/test_user_journey_pack.py::test_invite_accept_role_change_and_remove_journey` | pass |
| 18 | 0.58 | `tests/acceptance/test_user_journey_pack.py::test_audit_cli_traces_membership_actions` | pass |
| 19 | 0.57 | `tests/cli/test_cli_exit_contract.py::test_membership_contract_errors_have_stable_codes` | pass |
| 20 | 0.55 | `tests/cli/test_cli_usage_examples.py::test_readonly_examples_execute` | pass |

最慢模块归因（按模块聚合，Top-12）：

| 模块 | 用例数 | 合计耗时 s | 占全量比 |
| --- | ---: | ---: | ---: |
| `tests/acceptance/test_user_journey_pack.py` | 21 | 51.92 | 23.9% |
| `tests/release/test_install_release.py` | 22 | 47.97 | 22.1% |
| `tests/acceptance/test_full_journey.py` | 1 | 47.07 | 21.7% |
| `tests/contract/test_http_api_contract.py` | 34 | 14.04 | 6.5% |
| `tests/contract/test_cli_http_boundary_contract.py` | 21 | 8.18 | 3.8% |
| `tests/cli/test_cli.py` | 30 | 4.10 | 1.9% |
| `tests/cli/test_cli_exit_contract.py` | 40 | 3.60 | 1.7% |
| `tests/e2e/test_integration_engine.py` | 6 | 3.55 | 1.6% |
| `tests/cli/test_http_api.py` | 31 | 3.46 | 1.6% |
| `tests/acceptance/test_members_e2e.py` | 1 | 3.08 | 1.4% |
| `tests/e2e/test_integration_crosscheck.py` | 7 | 3.03 | 1.4% |
| `tests/cli/test_p45_members_ux.py` | 15 | 2.90 | 1.3% |

归因结论：耗时高度集中于真实安装 / 首次建组织 / 既有 venv 复用 3 条安装链路用例，
合计 141.10s（65.0%）；前 3 个模块合计 146.96s（67.7%）。排除这 3 条后其余 829 条
用例总耗时约 76.1s，单条最慢已降至 3.08s，说明后续优化重点是 install/venv 复用与
首次旅程 setup，而不是 CLI / 契约 / e2e 套件本身。

## 3. 长稳回归再扩一轮与资源峰值

- `tests/e2e/test_rec_stability.py` 的 52 轮长稳/回放闭环扩展到 **56 轮**（112 个任务）：
  继续覆盖断线半写 `invalid_recording`、原子替换恢复与 `ForbiddenModel` 确定性回放。
- `tests/cli/test_http_api.py` 的 `POST /api/redispatch` 长稳循环与 G-INT 排练链路循环由
  36 轮扩展到 **40 轮**，交替覆盖默认根角色 `pm` 与显式 `to: dev`，校验任务全部
  `succeeded`、指标收口与监督者 `normal`；默认 serve 未启用 tracekit 时 G-INT 用例仍按
  既有约定显式 skip trace 断言。
- 单用例资源观测（`/usr/bin/time -v`，CPython 3.13.18，Linux x86_64）：

| 用例 | 墙钟耗时 | 最大常驻内存（RSS） | 结果 |
| --- | ---: | ---: | --- |
| `test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable`（56 轮） | 0.25s | 43,712 KiB（约 42.7 MiB） | 通过 |
| `test_F_COMM_004_redispatch_long_run_repeated_cycles_stay_consistent`（40 轮） | 0.33s | 38,776 KiB（约 37.9 MiB） | 通过 |
| `test_F_COMM_004_gint_rehearsal_long_run_stability_and_trace_recovery`（40 轮） | 0.26s | 38,464 KiB（约 37.6 MiB） | tracekit 关闭时 skip |
| 上述两条 HTTP 用例同进程顺序运行 | 0.59s | 48,436 KiB（约 47.3 MiB） | 1 passed, 1 skipped |

扩轮后内存峰值保持稳定（单进程两 HTTP 用例合计约 47 MiB），耗时增加为亚秒级。

## 4. 最终验证结果（2026-12-19）

- `PYTHONPATH=src python -m pytest -q`：`826 passed, 6 skipped in 223.76s (0:03:43)`
- `ruff check .`：通过
- `ruff format --check .`：通过
- `mypy`：通过（63 source files）
- `python tools/check_trace.py`：功能点 89 个，MVP 覆盖 `51/51`
- `python tools/check_docs.py --verify-count`：通过（832 collected）
- `python tools/check_health.py`：通过

## 5. 边界

本轮只扩展测试循环轮次并更新文档，不改变任务状态机、调度、HTTP 路由语义、错误码、
录制格式、依赖或版本号；全量耗时受机器负载影响，绝对耗时用于同机对比，不作为 CI 硬门槛。
