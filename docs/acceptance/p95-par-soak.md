# P95 · 第十轮长稳回归、并行负载加固与基线核对（`p95-par-soak`）

- 分支：`p95-par-soak`（基于 `origin/main@d8c0a60`，独立 worktree，不直接修改 `main`）
- 日期：2026-12-20
- 类型：并行线长稳回归扩轮次、全量基线核对、I5 故障矩阵并行负载偶发失败加固与文档索引同步
- 相关测试：`tests/e2e/test_rec_stability.py`、`tests/cli/test_http_api.py`、
  `tests/acceptance/test_i5_trace_boundary.py`、`tests/acceptance/test_i5_fault_matrix.py`、
  `scripts/i5_netlink_rehearsal.py`、`scripts/i5_fault_matrix.py`

## 1. 全量 pytest 基线核对

`origin/main@d8c0a60` 当前收集 **852 条**用例，文档（README、CHANGELOG、USER-GUIDE、
ROADMAP、PLATFORMS、cross-platform）声明的当前基线均为 `846 passed, 6 skipped`，
历史验收记录保留各自当时计数。

基线耗时采样（Linux x86_64，CPython 3.13.5，`PYTHONPATH=src`）：

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q --durations=30 --junitxml=/tmp/p95-baseline.xml
# 首次采样：2 failed, 844 passed, 6 skipped in 214.76s (0:03:34)
```

首次采样中 2 条失败均为 I5 八跳故障矩阵相关用例（`test_i5_fault_matrix_injects_every_hop_in_isolated_rehearsals`
与 `test_i5_fault_matrix_validates_trace_boundary_for_every_hop`），失败明细一致：

```text
排练失败 / I5 网络全家桶链路排练未完成: OSError: [Errno 98] Address already in use
```

失败分别落在 `fwdstack` 与 `cake-control` 合同替身的启动阶段，属于并行负载下的临时端口
抢占，而不是 trace 边界断言失败；其余 7 跳均通过且 trace 边界 `7/7` 通过。本轮先完成
下述并行负载加固，再以加固后的全量运行作为最终基线。

JUnit 记录的 852 条用例自身耗时合计约 `208.68s`。目录分布：`tests/acceptance` 86.81s
（41.6%）、`tests/cli` 45.43s（21.8%）、`tests/release` 31.74s（15.2%）、
`tests/contract` 22.24s（10.7%）、`tests/e2e` 15.38s（7.4%），其余套件合计约 7.1s。
前 3 条真实安装旅程合计约 `63.08s`，占全部用例耗时约 `30.2%`。

## 2. 最慢 10 个用例与并行负载偶发失败加固

基线最慢 10 个用例（合计约 `82.74s`，占全部用例耗时约 `39.7%`）：

| 排名 | 基线耗时 s | 用例 | 本轮处理 |
| ---: | ---: | --- | --- |
| 1 | 22.40 | `tests/release/test_install_release.py::test_install_script_reuses_an_existing_venv_without_reinstalling` | 真实安装与现有 venv 复用回归主导；保留完整语义，后续可共享预构建 wheel / pip 缓存。 |
| 2 | 21.94 | `tests/acceptance/test_full_journey.py::test_install_create_org_submit_approve_and_replay` | 真实安装旅程，保留端到端语义；受网络安装成本波动主导。 |
| 3 | 18.74 | `tests/acceptance/test_user_journey_pack.py::test_user_installs_then_launches_turns_and_cancels` | 真实 venv 安装与网络引导主导；保留完整安装语义，不做跳过或弱化断言。 |
| 4 | 4.05 | `tests/acceptance/test_members_e2e.py::test_members_e2e_covers_invitation_acceptance_audit_and_paging` | 已按需轮询过期页；`expires_at` 秒级截断使 1s TTL 为稳定下界，保留不变。 |
| 5 | 3.47 | `tests/acceptance/test_i5_fault_matrix.py::test_i5_fault_matrix_injects_every_hop_in_isolated_rehearsals` | 八跳子排练并行受端口抢占偶发失败；本轮加固空闲端口绑定重试与子进程启动校验。 |
| 6 | 3.44 | `tests/acceptance/test_i5_trace_boundary.py::test_i5_fault_matrix_validates_trace_boundary_for_every_hop` | 同一并行矩阵路径偶发 `Address already in use`；本轮在排练层修复并保留全部 trace 边界断言。 |
| 7 | 2.20 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_surfaces_p91_boundary_probe_failures` | P91 边界探针失败面验证，保留稳定失败断言。 |
| 8 | 2.19 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_p92_tracekit_probe` | 真实 tracekit CLI 闭环探针，保留隔离聚合与查询断言。 |
| 9 | 2.19 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_surfaces_p92_tracekit_probe_failure` | tracekit 失败面验证，保留稳定失败断言。 |
| 10 | 2.02 | `tests/release/test_release_metadata.py::test_release_e2e_script_writes_an_acceptance_report` | 发布元数据与 e2e 报告写入验证，保留完整报告契约断言。 |

### 并行负载偶发失败根因与加固

根因是 `scripts/i5_netlink_rehearsal.py` 的空闲端口选择与绑定之间存在 TOCTOU 窗口：
`_free_port()` 绑定 `127.0.0.1:0` 后立即关闭 socket，随后才由 `HopDouble` 或
`platoon serve` 子进程真正 bind；故障矩阵最多 4 个并行子排练，每个子排练需要
platoon + 8 个替身共 9 个端口，宿主并行负载下临时端口可能在窗口内被其他子排练、
矩阵并发或宿主进程抢占，触发 `EADDRINUSE`。同时旧实现会在替身启动前就写入
`i5-registry.json`，且 platoon 启动健康检查只看 `/healthz`，极端情况下可能命中同端口的
其他服务而误判启动成功。

本轮在不改变链路语义、trace 边界断言和报告字段的前提下加固：

- `HopDouble.start()` 在 `EADDRINUSE` 时重新选择空闲端口并重试，最多 5 次，同时更新
  `base_url`；`i5-registry.json` 改到所有替身启动完成后写入，确保注册表端口为最终端口。
- `PlatoonServer.start()` 要求日志中确实出现本次子进程当前端口的 `listening` 记录且
  `/healthz` 返回 200；子进程提前退出或启动超时时换新端口重试，最多 5 次，并保留日志尾部
  诊断信息。
- `_tail_events()` 对临时连接失败做有限重试；健康检查、trace 尾部、重派与任务轮询的
  单次请求超时与等待期限按负载留出余量（如 platoon 启动 45s、替身健康等待 30s、
  重派任务收口 30s、重派请求 15s），不改变任何状态判断或断言条件。
- `scripts/i5_fault_matrix.py` 子排练超时与矩阵验收用例 subprocess 超时同步放宽
  （矩阵子排练 240s；`test_i5_trace_boundary.py` 300s / 240s / 120s；
  `test_i5_fault_matrix.py` 300s / 120s / 240s），避免真实安装或宿主高负载时误杀。

加固复测：

- `tests/acceptance/test_i5_trace_boundary.py` + `tests/acceptance/test_i5_fault_matrix.py`
  + `tests/acceptance/test_i5_netlink_rehearsal.py`：`20 passed in 23.27s`。
- 3 路并发重复执行 `test_i5_trace_boundary.py` + `test_i5_fault_matrix.py`：
  3 路均为 `6 passed`（分别 `7.41s` / `7.73s` / `8.26s`），未再出现端口抢占。
- 串行单次矩阵与 trace 边界用例：`6 passed in 7.76s`，墙钟 `7.88s`，最大 RSS
  `33,540 KiB`（约 32.8 MiB）。

本轮不改变产品代码、任务状态机、HTTP 路由语义、错误码、录制格式、依赖或版本号，也不
跳过或弱化任何断言。

## 3. 第十轮长稳回归扩轮次与资源峰值

- `tests/e2e/test_rec_stability.py` 的任务闭环叠加断线半写恢复回放长稳由 112 轮扩展到
  **120 轮**（240 个任务）：保持断线半写 `invalid_recording`、原子替换恢复与
  `ForbiddenModel` 确定性回放断言。
- `tests/cli/test_http_api.py` 的 `POST /api/redispatch` 长稳循环与 G-INT 排练链路循环由
  96 轮扩展到 **104 轮**：交替覆盖默认根角色 `pm` 与显式 `to: dev`，校验任务全部
  `succeeded`、指标收口与监督者 `normal`；默认 serve 未启用 tracekit 时 G-INT 用例按
  既有约定显式 skip trace 断言。
- 单用例资源观测（`/usr/bin/time -v`，Linux x86_64，CPython 3.13.5）：

| 用例 | 轮次 | pytest 耗时 | 墙钟耗时 | 最大常驻内存（RSS） | 结果 |
| --- | ---: | ---: | ---: | ---: | --- |
| `test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable` | 120 | 0.19s | 1.25s | 49,500 KiB（约 48.3 MiB） | 通过 |
| `test_F_COMM_004_redispatch_long_run_repeated_cycles_stay_consistent` | 104 | 0.22s | 0.70s | 38,644 KiB（约 37.7 MiB） | 通过 |
| `test_F_COMM_004_gint_rehearsal_long_run_stability_and_trace_recovery` | 104 | 0.24s | 1.17s | 38,668 KiB（约 37.8 MiB） | tracekit 关闭时 skip |
| 上述两条 HTTP 用例同进程顺序运行 | 104 | 0.61s | 0.85s | 38,944 KiB（约 38.0 MiB） | 1 passed, 1 skipped |

本轮单用例观测最高峰值 `49,500 KiB`（约 48.3 MiB），与 P90–P94 的约 `48 MiB` 区间
持平，扩轮后仍保持亚秒级调用耗时，无持续内存增长迹象；绝对墙钟受宿主并行负载影响，
不作为 CI 硬门槛。

## 4. 文档计数与验收索引同步

- 核对 README、CHANGELOG、USER-GUIDE、ROADMAP、PLATFORMS 与 cross-platform 当前计数
  均为 `846 passed, 6 skipped`（852 条收集），本轮未发现计数漂移；历史阶段验收记录保留
  各自当时计数，不改写历史。
- `README.md` 验收索引追加本记录入口；`docs/ROADMAP.md` 末尾追加 P95 分节；
  不修改既有章节编号或历史记录。

## 5. 最终验证结果（2026-12-20）

- `PYTHONPATH=src .venv/bin/python -m pytest -q`：`846 passed, 6 skipped in 174.22s (0:02:54)`
- `ruff check .`：通过
- `ruff format --check .`：通过
- `mypy`：通过
- `python tools/check_docs.py --verify-count`：通过（852 collected，`846 passed, 6 skipped`）
- `python tools/check_trace.py`：通过
- `python tools/check_health.py`：通过
- `git diff --check`：通过

## 6. 边界

本轮扩展现有长稳循环轮次并加固 I5 演练子进程在并行负载下的端口绑定与启动等待，不改变
产品代码、任务状态机、调度、HTTP 路由语义、错误码、录制格式、依赖或版本号；不弱化
trace 边界、安全边界或真实安装旅程断言，也不宣称真实八项目或 15 项目全量真实联调完成。
