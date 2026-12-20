# P103 · 第十四轮长稳回归、全量基线核对与资源峰值记录（`p100-par-soak`）

- 分支：`p100-par-soak`（rebase 到 `origin/main@d7152b5`，独立 worktree，不直接修改 `main`）
- 日期：2026-12-20
- 类型：全量 pytest 基线核对、长稳/重派循环轮次核对、单用例资源峰值复核与文档索引同步
- 相关测试：`tests/e2e/test_rec_stability.py`、`tests/cli/test_http_api.py`

## 1. 全量 pytest 基线核对

`origin/main@d7152b5`（P101 合并后）收集 **860 条**用例，文档（README、CHANGELOG、
USER-GUIDE、ROADMAP）声明的当前基线均为 `854 passed, 6 skipped`，历史验收记录保留
各自当时计数。

基线采样（Linux x86_64，CPython 3.12，`PYTHONPATH=src`，`uv sync --extra test` 后
`uv run --no-sync` 独占运行）：

```bash
export PATH=/home/appen/.local/bin:$PATH
uv sync --extra test
PYTHONPATH=src uv run --no-sync -p 3.12 python -m pytest tests/ -q
# 854 passed, 6 skipped in 196.69s (0:03:16)
```

另一次 `/usr/bin/time -v` 全量采样：墙钟 `2:48.01`，最大常驻内存 `67,424 KiB`，退出码 1，
`1 failed, 853 passed, 6 skipped in 167.77s`；唯一失败项为
`tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_surfaces_p91_boundary_probe_failures`，
失败断言是报告正文缺少 `真实 agent-fleet 边界探针` 字样（第 11 行检查明细仍为
`version=agent-fleet 0.9.0-test` 且 `agent_fleet_probe=real_binary`）。该用例单独运行
连续 8 次全部通过、整文件 `14 passed`、4 路并发各 2 条用例全部通过；同分支随后三次全量
运行均为 `854 passed, 6 skipped`（exit 0）。据此判定为宿主高并发负载下的偶发观测，
本轮不做代码改动掩盖它，也不把该次采样计为全绿基线。绝对墙钟受宿主并行负载影响
（本轮四次全量采样在 124.25s–196.69s 之间波动），不作为 CI 硬门槛。

基线最慢 10 个用例（同一次全量运行 `--durations=30` 采样）：

| 排名 | 基线耗时 s | 用例 | 说明 |
| ---: | ---: | --- | --- |
| 1 | 19.03 | `tests/acceptance/test_full_journey.py::test_install_create_org_submit_approve_and_replay` | 真实安装旅程，保留完整安装与回放语义；安装阶段由 pip 引导下载占主导。 |
| 2 | 15.45 | `tests/acceptance/test_user_journey_pack.py::test_user_installs_then_launches_turns_and_cancels`（setup） | 模块级共享安装夹具，真实 `install.sh`；安装成本记在首个用例的 setup 上。 |
| 3 | 5.38 | `tests/release/test_install_release.py::test_install_script_reuses_an_existing_venv_without_reinstalling` | 真实 venv 复用与 pip 引导回归，保留完整语义；耗时随 get-pip 下载与宿主网络波动。 |
| 4 | 4.91 | `tests/acceptance/test_i5_fault_matrix.py::test_i5_fault_matrix_injects_every_hop_in_isolated_rehearsals` | 八跳并行矩阵 + tracekit 两跳复跑，保留全部检查与 trace 契约断言。 |
| 5 | 4.49 | `tests/unit/test_load_boundaries.py::test_write_json_atomic_concurrent_writers_never_expose_partial_json` | 原子写并发边界，真实多进程竞争。 |
| 6 | 2.31 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_p92_tracekit_probe` | 真实 tracekit CLI 探针排练。 |
| 7 | 2.25 | `tests/acceptance/test_i5_trace_boundary.py::test_i5_rehearsal_exposes_trace_boundary_evidence` | 故障 trace 边界证据校验。 |
| 8 | 2.18 | `tests/e2e/test_integration_crosscheck.py::test_F_I2_c_trace_index_sources_and_tracekit_queryable`（setup） | I2 标准接口交叉核对夹具。 |
| 9 | 2.06 | `tests/acceptance/test_members_e2e.py::test_members_e2e_covers_invitation_acceptance_audit_and_paging` | 成员邀请 / 接受 / 审计 / 分页 e2e。 |
| 10 | 2.01 | `tests/cli/test_cli_usage_examples.py::test_member_examples_execute_in_sequence` | 文档示例逐条真实执行。 |

最慢 3 条仍为真实安装旅程 / venv 复用用例，耗时由真实 venv、pip 引导与依赖安装成本
主导；本轮不跳过或弱化任何安装步骤与断言，也不以削弱覆盖换取墙钟时间。I5 排练与矩阵
用例继续沿用 P95 的替身换端口重试、注册表延后写入、platoon listening 日志与健康双校验、
超时余量及 P97 并发度调优。安装链路的可压缩空间仍在 `bootstrap_pip.sh` 的 get-pip
下载，属于真实安装语义，保留不动。

## 2. 长稳循环轮次核对与资源峰值

本轮为 rebase 修复轮，不修改任何轮次常量：`origin/main` 上 P99-par 的 152/136 轮改动
已被 `48f7521` revert，当前基线保持如下常量，本轮逐条核对未发生漂移。

- `tests/e2e/test_rec_stability.py::test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable`：
  `cycles = 144`（288 个任务），保持断线半写 `invalid_recording`、原子替换恢复与
  `ForbiddenModel` 确定性回放断言。
- `tests/cli/test_http_api.py`：`REDISPATCH_SOAK_CYCLES = 128`，`POST /api/redispatch`
  长稳循环与 G-INT 排练链路循环共用该常量，交替覆盖默认根角色 `pm` 与显式 `to: dev`，
  校验任务全部 `succeeded`、指标收口与监督者 `normal`；默认 serve 未启用 tracekit 时
  G-INT 用例按既有约定显式 skip trace 断言。

单用例资源观测（`/usr/bin/time -v`，Linux x86_64，CPython 3.12，单用例独占进程；pytest
耗时为该次 `-q` 运行的 reported 时间，含解释器启动与 uv 包装开销）：

| 用例 | 轮次 | pytest 耗时 | 墙钟耗时 | 最大常驻内存（RSS） | 结果 |
| --- | ---: | ---: | ---: | ---: | --- |
| `test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable` | 144 | 8.18s | 8.72s | 51,020 KiB（约 49.8 MiB） | 通过 |
| `test_F_COMM_004_redispatch_long_run_repeated_cycles_stay_consistent` | 128 | 10.84s | 11.11s | 38,540 KiB（约 37.6 MiB） | 通过 |

`-k long_run` 整组（同进程顺序运行，`--durations=0`）：

```bash
PYTHONPATH=src uv run --no-sync -p 3.12 python -m pytest tests/ -q -k long_run --durations=0
# 3 passed, 1 skipped, 856 deselected in 15.04s
# 0.67s call  tests/release/test_install_release.py::test_install_script_venv_preflight_long_run_fail_fast_is_consistent
# 0.39s call  tests/e2e/test_rec_stability.py::test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable
# 0.22s call  tests/cli/test_http_api.py::test_F_COMM_004_redispatch_long_run_repeated_cycles_stay_consistent
# 0.18s call  tests/cli/test_http_api.py::test_F_COMM_004_gint_rehearsal_long_run_stability_and_trace_recovery
```

同进程内长稳用例的 call 耗时仍在 `0.18–0.39s` 量级，说明其时间主要由固定夹具启动成本
构成；单用例独占进程的 8–11s 主要是解释器启动、`uv run` 包装与 288/128 轮任务构建的一次性
开销，不是随轮次线性膨胀。本轮单用例观测最高峰值 `51,020 KiB`（约 49.8 MiB），出现在
144 轮长稳回放（进程内构建 288 个任务与完整录制索引）；重派长稳峰值 `38,540 KiB`，与
P90–P98 的 `37–38 MiB` 区间持平。绝对墙钟受宿主并行负载影响，不作为 CI 硬门槛。

## 3. 文档计数与验收索引同步

- 核对 README、CHANGELOG、USER-GUIDE、ROADMAP 当前计数均为 `854 passed, 6 skipped`，
  `python tools/check_docs.py` 输出
  `文档一致性通过：17 个子命令，测试计数 854 passed / 6 skipped`，本轮未发现计数漂移；
  历史阶段验收记录保留各自当时计数，不改写历史。
- `README.md` 验收索引在 P98 条目之后追加本记录入口，并追加 P103 验收记录分节；
  `docs/ROADMAP.md` 末尾追加 P103 分节。`origin/main` 已有 P101 / P102 分节与编号，
  本轮按 main 最大编号 +1 顺延为 **P103**，不改动任何既有章节编号。

## 4. 最终验证结果（2026-12-20）

- `PYTHONPATH=src uv run --no-sync -p 3.12 python -m pytest tests/ -q`（三次独立全量）：
  `854 passed, 6 skipped in 196.69s (0:03:16)` / `in 130.80s (0:02:10)` /
  `in 124.25s (0:02:04)`，均 exit 0
- `PYTHONPATH=src uv run --no-sync -p 3.12 python -m pytest tests/ -q -k long_run --durations=0`：
  `3 passed, 1 skipped, 856 deselected in 15.04s`
- `python tools/check_docs.py`：通过（17 个子命令，`854 passed / 6 skipped`）
- `git diff --check`：通过

## 5. 边界

本分支只含文档改动（`git diff --stat origin/main` 仅 README、ROADMAP 与本文），不改变
产品代码、任务状态机、调度、HTTP 路由语义、错误码、录制格式、依赖或版本号；不跳过或
弱化真实安装旅程、trace 边界、trace 契约、tracekit 闭环、安全边界或并发断言，也不宣称
真实八项目或 15 项目全量真实联调完成。
