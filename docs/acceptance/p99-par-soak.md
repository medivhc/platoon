# P99 · 第十四轮长稳回归、全量基线核对与资源峰值记录（`p99-par-soak`）

- 分支：`p99-par-soak`（基于 `origin/p99-par-soak@00a1d50`，独立 worktree，不直接修改 `main`）
- 日期：2026-12-20
- 类型：长稳回归轮次扩展、全量 pytest 基线核对、最慢用例复核与文档索引同步
- 相关测试：`tests/e2e/test_rec_stability.py`、`tests/cli/test_http_api.py`

## 1. 全量 pytest 基线核对

`origin/main@e00bf5d` 当前收集 **852 条**用例，文档（README、CHANGELOG、USER-GUIDE、
ROADMAP、PLATFORMS、cross-platform）声明的当前基线均为 `846 passed, 6 skipped`，
历史验收记录保留各自当时计数。

基线采样（Linux x86_64，CPython 3.13.5，`PYTHONPATH=src`，独占运行）：

```bash
HTTPS_PROXY=http://10.144.144.3:7897 NO_PROXY=127.0.0.1,localhost \
  PYTHONPATH=src .venv/bin/python -m pytest -q --durations=30 --junitxml=/tmp/p99-baseline.xml
# 846 passed, 6 skipped in 162.48s (0:02:42)
```

计数与本轮扩轮后的长稳用例结果稳定；绝对墙钟受宿主并行负载影响（P98 同基线采样
246.58s，本轮 162.48s），不作为 CI 硬门槛。

基线最慢 10 个用例（同一次全量运行 `--durations=30` 采样）：

| 排名 | 基线耗时 s | 用例 | 说明 |
| ---: | ---: | --- | --- |
| 1 | 23.95 | `tests/release/test_install_release.py::test_install_script_reuses_an_existing_venv_without_reinstalling` | 真实 venv 复用与 pip 引导回归，保留完整语义；受 get-pip 下载与 pip 安装网络成本主导。 |
| 2 | 23.29 | `tests/acceptance/test_user_journey_pack.py::test_user_installs_then_launches_turns_and_cancels`（setup） | 模块级共享安装夹具，真实 `install.sh`；安装成本记在首个用例的 setup 上。 |
| 3 | 23.20 | `tests/acceptance/test_full_journey.py::test_install_create_org_submit_approve_and_replay` | 真实安装旅程，保留完整安装与回放语义；安装阶段仍由 pip 引导下载占主导。 |
| 4 | 3.56 | `tests/acceptance/test_i5_fault_matrix.py::test_i5_fault_matrix_injects_every_hop_in_isolated_rehearsals` | 八跳并行矩阵 + tracekit 两跳复跑，保留全部检查与 trace 契约断言。 |
| 5 | 2.27 | `tests/acceptance/test_i5_trace_boundary.py::test_i5_fault_matrix_validates_trace_boundary_for_every_hop` | 同一八跳并行矩阵路径的 trace 边界校验。 |
| 6 | 2.22 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_explicit_tun_cake_checker` | 真实 tun/cake 检查器排练。 |
| 7 | 2.19 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_surfaces_fwdstack_probe_failure` | fwdstack 探针失败面验证。 |
| 8 | 1.69 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_real_service_boundary_probes` | 真实服务边界探针。 |
| 9 | 1.69 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_surfaces_service_probe_failure` | 服务探针失败面验证。 |
| 10 | 1.56 | `tests/acceptance/test_members_e2e.py::test_members_e2e_covers_invitation_acceptance_audit_and_paging` | 成员邀请/审计/分页整链。 |

最慢 3 条仍为真实安装旅程 / venv 复用用例，耗时由真实 venv、pip 引导与依赖安装成本
主导（本轮该三条合计约 70.4s，占全量墙钟约 43%）；本轮不跳过或弱化任何安装步骤与
断言，也不以削弱覆盖换取墙钟时间。I5 排练与矩阵用例继续沿用 P95 的替身换端口重试、
注册表延后写入、platoon listening 日志与健康双校验、超时余量及 P97 并发度调优；基线
未再出现端口抢占偶发失败。最慢用例本轮无新增优化点，安装链路的可压缩空间仍在
`bootstrap_pip.sh` 的 get-pip 下载，属于真实安装语义，保留不动。

## 2. 第十四轮长稳回归扩轮次与资源峰值

- `tests/e2e/test_rec_stability.py` 的任务闭环叠加断线半写恢复回放长稳由 144 轮扩展到
  **152 轮**（304 个任务）：保持断线半写 `invalid_recording`、原子替换恢复与
  `ForbiddenModel` 确定性回放断言。
- `tests/cli/test_http_api.py` 的 `POST /api/redispatch` 长稳循环与 G-INT 排练链路循环由
  128 轮扩展到 **136 轮**：交替覆盖默认根角色 `pm` 与显式 `to: dev`，校验任务全部
  `succeeded`、指标收口与监督者 `normal`；默认 serve 未启用 tracekit 时 G-INT 用例按
  既有约定显式 skip trace 断言。
- 单用例资源观测（`/usr/bin/time -v`，Linux x86_64，CPython 3.13.5；pytest 耗时为
  `--durations` 的 call 时间，括号内为该进程总耗时）：

| 用例 | 轮次 | pytest 耗时 | 墙钟耗时 | 最大常驻内存（RSS） | 结果 |
| --- | ---: | ---: | ---: | ---: | --- |
| `test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable` | 152 | 0.19s（总 0.59s） | 0.74s | 61,320 KiB（约 59.9 MiB） | 通过 |
| `test_F_COMM_004_redispatch_long_run_repeated_cycles_stay_consistent` | 136 | 0.11s（总 0.70s） | 0.83s | 49,572 KiB（约 48.4 MiB） | 通过 |
| `test_F_COMM_004_gint_rehearsal_long_run_stability_and_trace_recovery` | 136 | 0.12s（总 0.30s） | 0.41s | 38,880 KiB（约 38.0 MiB） | tracekit 关闭时 skip |
| 上述两条 HTTP 用例同进程顺序运行 | 136 | 0.11s + 0.12s（总 0.44s） | 0.55s | 38,656 KiB（约 37.8 MiB） | 1 passed, 1 skipped |

本轮单用例观测最高峰值 `61,320 KiB`（约 59.9 MiB），出现在 152 轮长稳回放单进程运行
（该用例需在进程内构建 304 个任务与完整录制索引）；HTTP 侧重派与 G-INT 峰值仍在
`38–50 MiB` 区间，与 P90–P98 持平。扩轮后仍保持亚秒级调用耗时，无持续内存增长迹象；
绝对墙钟受宿主并行负载影响，不作为 CI 硬门槛。

## 3. 文档计数与验收索引同步

- 核对 README、CHANGELOG、USER-GUIDE、ROADMAP、PLATFORMS 与 cross-platform 当前计数
  均为 `846 passed, 6 skipped`（852 条收集），本轮未发现计数漂移；历史阶段验收记录保留
  各自当时计数，不改写历史。
- `README.md` 验收索引追加本记录入口并追加 P99 验收记录分节；`docs/ROADMAP.md` 末尾
  追加 P99 分节；不修改既有章节编号或历史记录。

## 4. 最终验证结果（2026-12-20）

- `PYTHONPATH=src .venv/bin/python -m pytest -q --durations=30 --junitxml=/tmp/p99-baseline.xml`：
  `846 passed, 6 skipped in 162.48s (0:02:42)`
- 文档改动落定后的收尾全量 `PYTHONPATH=src .venv/bin/python -m pytest -q`：
  `846 passed, 6 skipped in 186.52s (0:03:06)`（同一基线两次采样 162–187s，计数与用例结果一致）
- `PYTHONPATH=src .venv/bin/python -m pytest -q -k long_run --durations=0`：`3 passed, 1 skipped`
- `ruff check .`：通过
- `ruff format --check .`：通过
- `mypy`：通过
- `python tools/check_docs.py --verify-count`：通过（852 collected，`846 passed, 6 skipped`）
- `git diff --check`：通过

## 5. 边界

本轮扩展现有长稳循环轮次、核对全量基线与资源峰值，不改变产品代码、任务状态机、
调度、HTTP 路由语义、错误码、录制格式、依赖或版本号；不跳过或弱化真实安装旅程、
trace 边界、trace 契约、tracekit 闭环、安全边界或并发断言，也不宣称真实八项目或
15 项目全量真实联调完成。
