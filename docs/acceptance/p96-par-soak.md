# P96 · 第十一轮长稳回归、全量基线核对与资源峰值记录（`p96-par-soak`）

- 分支：`p96-par-soak`（基于 `origin/main@d715d53`，独立 worktree，不直接修改 `main`）
- 日期：2026-12-20
- 类型：长稳回归轮次扩展、全量 pytest 基线核对、最慢用例复核与文档索引同步
- 相关测试：`tests/e2e/test_rec_stability.py`、`tests/cli/test_http_api.py`

## 1. 全量 pytest 基线核对

`origin/main@d715d53` 当前收集 **852 条**用例，文档（README、CHANGELOG、USER-GUIDE、
ROADMAP、PLATFORMS、cross-platform）声明的当前基线均为 `846 passed, 6 skipped`，
历史验收记录保留各自当时计数。

基线采样（Linux x86_64，CPython 3.13.5，`PYTHONPATH=src`，独占运行）：

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q --durations=30 --junitxml=/tmp/p96-baseline.xml
# 846 passed, 6 skipped in 111.44s (0:01:51)
```

基线最慢 10 个用例（同一次全量运行 `--durations=30` 采样）：

| 排名 | 基线耗时 s | 用例 | 说明 |
| ---: | ---: | --- | --- |
| 1 | 9.34 | `tests/acceptance/test_full_journey.py::test_install_create_org_submit_approve_and_replay` | 真实安装旅程，保留完整安装与回放语义。 |
| 2 | 6.50 | `tests/acceptance/test_user_journey_pack.py::test_user_installs_then_launches_turns_and_cancels` | 会话级共享安装夹具；保留真实 venv 安装。 |
| 3 | 5.39 | `tests/release/test_install_release.py::test_install_script_reuses_an_existing_venv_without_reinstalling` | 真实 venv 复用与 pip 引导回归，保留完整语义。 |
| 4 | 3.21 | `tests/acceptance/test_i5_trace_boundary.py::test_i5_fault_matrix_validates_trace_boundary_for_every_hop` | 八跳并行矩阵；P95 端口/启动加固保持有效。 |
| 5 | 2.64 | `tests/acceptance/test_i5_fault_matrix.py::test_i5_fault_matrix_injects_every_hop_in_isolated_rehearsals` | 八跳并行矩阵隔离排练，保留全部 72 项检查断言。 |
| 6 | 2.20 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_surfaces_p91_boundary_probe_failures` | P91 边界探针失败面验证。 |
| 7 | 1.70 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_surfaces_fwdstack_probe_failure` | fwdstack 探针失败面验证。 |
| 8 | 1.70 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_contract_doubles_cover_full_chain` | 合同替身全链覆盖。 |
| 9 | 1.56 | `tests/acceptance/test_members_e2e.py::test_members_e2e_covers_invitation_acceptance_audit_and_paging` | 真实 serve + CLI/HTTP 旅程，保留完整断言。 |
| 10 | 1.20 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_surfaces_service_probe_failure` | 服务探针失败面验证。 |

最慢 3 条仍为真实安装旅程 / venv 复用用例，耗时由真实 venv、pip 引导与依赖安装成本
主导；本轮不跳过或弱化任何安装步骤与断言，也不以削弱覆盖换取墙钟时间。I5 排练与
矩阵用例沿用 P95 的替身换端口重试、注册表延后写入、platoon listening 日志与健康双
校验及超时余量，本轮基线未再出现端口抢占偶发失败；其余用例未发现可安全移除的固定
等待或重复计算。

## 2. 第十一轮长稳回归扩轮次与资源峰值

- `tests/e2e/test_rec_stability.py` 的任务闭环叠加断线半写恢复回放长稳由 120 轮扩展到
  **128 轮**（256 个任务）：保持断线半写 `invalid_recording`、原子替换恢复与
  `ForbiddenModel` 确定性回放断言。
- `tests/cli/test_http_api.py` 的 `POST /api/redispatch` 长稳循环与 G-INT 排练链路循环由
  104 轮扩展到 **112 轮**：交替覆盖默认根角色 `pm` 与显式 `to: dev`，校验任务全部
  `succeeded`、指标收口与监督者 `normal`；默认 serve 未启用 tracekit 时 G-INT 用例按
  既有约定显式 skip trace 断言。
- 单用例资源观测（`/usr/bin/time -v`，Linux x86_64，CPython 3.13.5）：

| 用例 | 轮次 | pytest 耗时 | 墙钟耗时 | 最大常驻内存（RSS） | 结果 |
| --- | ---: | ---: | ---: | ---: | --- |
| `test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable` | 128 | 0.18s | 0.32s | 50,804 KiB（约 49.6 MiB） | 通过 |
| `test_F_COMM_004_redispatch_long_run_repeated_cycles_stay_consistent` | 112 | 0.29s | 0.40s | 48,568 KiB（约 47.4 MiB） | 通过 |
| `test_F_COMM_004_gint_rehearsal_long_run_stability_and_trace_recovery` | 112 | 0.21s | 0.32s | 38,568 KiB（约 37.7 MiB） | tracekit 关闭时 skip |
| 上述两条 HTTP 用例同进程顺序运行 | 112 | 0.40s | 0.51s | 38,840 KiB（约 37.9 MiB） | 1 passed, 1 skipped |

本轮单用例观测最高峰值 `50,804 KiB`（约 49.6 MiB），与 P90–P95 的约 `48–49.6 MiB`
区间持平，扩轮后仍保持亚秒级调用耗时，无持续内存增长迹象；绝对墙钟受宿主并行负载
影响，不作为 CI 硬门槛。

## 3. 文档计数与验收索引同步

- 核对 README、CHANGELOG、USER-GUIDE、ROADMAP、PLATFORMS 与 cross-platform 当前计数
  均为 `846 passed, 6 skipped`（852 条收集），本轮未发现计数漂移；历史阶段验收记录保留
  各自当时计数，不改写历史。
- `README.md` 验收索引追加本记录入口；`docs/ROADMAP.md` 末尾追加 P96 分节；
  不修改既有章节编号或历史记录。

## 4. 最终验证结果（2026-12-20）

- `PYTHONPATH=src .venv/bin/python -m pytest -q`：`846 passed, 6 skipped in 120.49s (0:02:00)`
- `ruff check .`：通过
- `ruff format --check .`：通过
- `mypy`：通过
- `python tools/check_docs.py --verify-count`：通过（852 collected，`846 passed, 6 skipped`）
- `python tools/check_trace.py`：通过
- `python tools/check_health.py`：通过
- `git diff --check`：通过

## 5. 边界

本轮扩展现有长稳循环轮次、核对全量基线与资源峰值，不改变产品代码、任务状态机、
调度、HTTP 路由语义、错误码、录制格式、依赖或版本号；不跳过或弱化真实安装旅程、
trace 边界、安全边界或并发断言，也不宣称真实八项目或 15 项目全量真实联调完成。
