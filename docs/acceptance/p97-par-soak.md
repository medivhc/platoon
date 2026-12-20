# P97 · 第十二轮长稳回归、全量基线核对与矩阵并发调优（`p97-par-soak`）

- 分支：`p97-par-soak`（基于 `origin/main@5b8345f`，独立 worktree，不直接修改 `main`）
- 日期：2026-12-20
- 类型：长稳回归轮次扩展、全量 pytest 基线核对、八跳矩阵并发度调优与文档索引同步
- 相关测试：`tests/e2e/test_rec_stability.py`、`tests/cli/test_http_api.py`、
  `tests/acceptance/test_i5_fault_matrix.py`、`tests/acceptance/test_i5_trace_boundary.py`、
  `scripts/i5_fault_matrix.py`

## 1. 全量 pytest 基线核对

`origin/main@5b8345f` 当前收集 **852 条**用例，文档（README、CHANGELOG、USER-GUIDE、
ROADMAP、PLATFORMS、cross-platform）声明的当前基线均为 `846 passed, 6 skipped`，
历史验收记录保留各自当时计数。

基线采样（Linux x86_64，CPython 3.13.5，`PYTHONPATH=src`，独占运行）：

```bash
HTTPS_PROXY=http://10.144.144.3:7897 NO_PROXY=127.0.0.1,localhost \
  PYTHONPATH=src .venv/bin/python -m pytest -q --durations=30 --junitxml=/tmp/p97-baseline.xml
# 846 passed, 6 skipped in 130.05s (0:02:10)
```

基线最慢 10 个用例（同一次全量运行 `--durations=30` 采样）：

| 排名 | 基线耗时 s | 用例 | 说明 |
| ---: | ---: | --- | --- |
| 1 | 10.30 | `tests/acceptance/test_full_journey.py::test_install_create_org_submit_approve_and_replay` | 真实安装旅程，保留完整安装与回放语义。 |
| 2 | 7.82 | `tests/release/test_install_release.py::test_install_script_reuses_an_existing_venv_without_reinstalling` | 真实 venv 复用与 pip 引导回归，保留完整语义。 |
| 3 | 7.29 | `tests/acceptance/test_user_journey_pack.py::test_user_installs_then_launches_turns_and_cancels` | 会话级共享安装夹具；保留真实 venv 安装。 |
| 4 | 5.84 | `tests/acceptance/test_i5_fault_matrix.py::test_i5_fault_matrix_injects_every_hop_in_isolated_rehearsals` | 八跳并行矩阵；本轮将子排练并发由 4 调到 8。 |
| 5 | 2.99 | `tests/cli/test_cli_usage_examples.py::test_member_examples_execute_in_sequence` | CLI 示例顺序执行，保留完整命令输出断言。 |
| 6 | 2.81 | `tests/acceptance/test_members_e2e.py::test_members_e2e_covers_invitation_acceptance_audit_and_paging` | 真实 serve + CLI/HTTP 旅程，保留完整断言。 |
| 7 | 2.43 | `tests/acceptance/test_i5_trace_boundary.py::test_i5_fault_matrix_validates_trace_boundary_for_every_hop` | 同一八跳并行矩阵路径，本轮复用并发度调优。 |
| 8 | 2.20 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_surfaces_fwdstack_probe_failure` | fwdstack 探针失败面验证。 |
| 9 | 1.69 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_p92_tracekit_probe` | 真实 tracekit CLI 闭环探针。 |
| 10 | 1.68 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_fwdstack_boundary_probe` | fwdstack 边界探针。 |

最慢 3 条仍为真实安装旅程 / venv 复用用例，耗时由真实 venv、pip 引导与依赖安装成本
主导；本轮不跳过或弱化任何安装步骤与断言，也不以削弱覆盖换取墙钟时间。I5 排练用例
继续沿用 P95 的替身换端口重试、注册表延后写入、platoon listening 日志与健康双校验及
超时余量；基线未再出现端口抢占偶发失败。

## 2. 八跳故障矩阵并发度调优

- `scripts/i5_fault_matrix.py` 将每跳独立临时环境子排练的 `ThreadPoolExecutor` 并发度
  由 `min(4, len(selected))` 提升为 `min(8, len(selected))`，八跳可在一轮内并行完成；
  `executor.map` 仍保持 `selected` 顺序，报告行序、组件选择与 JSON 摘要保持确定性。
- 在 P95 端口与启动加固基础上复测两条矩阵主用例
  （`test_i5_fault_matrix_injects_every_hop_in_isolated_rehearsals` 与
  `test_i5_fault_matrix_validates_trace_boundary_for_every_hop`）3 轮，均 `2 passed`：
  pytest 耗时 `5.52s` / `5.56s` / `3.70s`，墙钟 `5.65s` / `5.70s` / `3.85s`，
  最大 RSS `34,212 KiB`（约 33.4 MiB）；未再出现端口抢占或断言退化，全部检查与
  trace 边界 / trace 契约 / tracekit 闭环断言保持不变。

## 3. 第十二轮长稳回归扩轮次与资源峰值

- `tests/e2e/test_rec_stability.py` 的任务闭环叠加断线半写恢复回放长稳由 128 轮扩展到
  **136 轮**（272 个任务）：保持断线半写 `invalid_recording`、原子替换恢复与
  `ForbiddenModel` 确定性回放断言。
- `tests/cli/test_http_api.py` 的 `POST /api/redispatch` 长稳循环与 G-INT 排练链路循环由
  112 轮扩展到 **120 轮**：交替覆盖默认根角色 `pm` 与显式 `to: dev`，校验任务全部
  `succeeded`、指标收口与监督者 `normal`；默认 serve 未启用 tracekit 时 G-INT 用例按
  既有约定显式 skip trace 断言。
- 单用例资源观测（`/usr/bin/time -v`，Linux x86_64，CPython 3.13.5）：

| 用例 | 轮次 | pytest 耗时 | 墙钟耗时 | 最大常驻内存（RSS） | 结果 |
| --- | ---: | ---: | ---: | ---: | --- |
| `test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable` | 136 | 0.38s | 0.55s | 51,336 KiB（约 50.1 MiB） | 通过 |
| `test_F_COMM_004_redispatch_long_run_repeated_cycles_stay_consistent` | 120 | 0.48s | 0.66s | 48,500 KiB（约 47.4 MiB） | 通过 |
| `test_F_COMM_004_gint_rehearsal_long_run_stability_and_trace_recovery` | 120 | 0.32s | 0.48s | 38,588 KiB（约 37.7 MiB） | tracekit 关闭时 skip |
| 上述两条 HTTP 用例同进程顺序运行 | 120 | 0.54s | 0.69s | 38,624 KiB（约 37.7 MiB） | 1 passed, 1 skipped |

本轮单用例观测最高峰值 `51,336 KiB`（约 50.1 MiB），与 P90–P96 的约 `48–51 MiB`
区间持平，扩轮后仍保持亚秒级调用耗时，无持续内存增长迹象；绝对墙钟受宿主并行负载
影响，不作为 CI 硬门槛。

## 4. 文档计数与验收索引同步

- 核对 README、CHANGELOG、USER-GUIDE、ROADMAP、PLATFORMS 与 cross-platform 当前计数
  均为 `846 passed, 6 skipped`（852 条收集），本轮未发现计数漂移；历史阶段验收记录保留
  各自当时计数，不改写历史。
- `README.md` 验收索引追加本记录入口并追加 P97 验收记录分节；`docs/ROADMAP.md` 末尾
  追加 P97 分节；不修改既有章节编号或历史记录。

## 5. 最终验证结果（2026-12-20）

- `PYTHONPATH=src .venv/bin/python -m pytest -q`：`846 passed, 6 skipped in 114.36s (0:01:54)`
- `ruff check .`：通过
- `ruff format --check .`：通过
- `mypy`：通过
- `python tools/check_docs.py --verify-count`：通过（852 collected，`846 passed, 6 skipped`）
- `python tools/check_trace.py`：通过
- `python tools/check_health.py`：通过
- `git diff --check`：通过

## 6. 边界

本轮扩展现有长稳循环轮次、调优八跳矩阵子排练并发度并核对全量基线与资源峰值，不改变
产品代码、任务状态机、调度、HTTP 路由语义、错误码、录制格式、依赖或版本号；不跳过
或弱化真实安装旅程、trace 边界、trace 契约、tracekit 闭环、安全边界或并发断言，也不
宣称真实八项目或 15 项目全量真实联调完成。
