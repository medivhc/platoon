# P105 · 第十四轮长稳回归、全量基线核对与最慢用例优化（`p103-par-soak`）

- 分支：`p103-par-soak`（rebase 到 `origin/main@aa92aa6`，原基于 `acec520`，独立 worktree，不直接修改 `main`；原 P104 记录按 main 最大编号顺延为 P105）
- 日期：2026-12-21
- 类型：长稳回归轮次扩展、全量 pytest 基线核对、最慢用例优化与资源峰值记录
- 相关测试：`tests/e2e/test_rec_stability.py`、`tests/cli/test_http_api.py`、`tests/release/test_install_release.py`、`tests/acceptance/test_full_journey.py`

## 1. 全量 pytest 基线核对

`origin/main@aa92aa6`（已合入 P104 任务优先级 +15 用例）当前收集 **883 条**用例，文档（README、CHANGELOG、USER-GUIDE、
ROADMAP）声明的当前基线均为 `877 passed, 6 skipped`，历史验收记录保留各自当时计数。
优化当轮在 `origin/main@ad86cb5`（868 条收集，`862 passed, 6 skipped`）基线的采样保留为历史记录。

rebase 修复后基线采样（Linux x86_64，`PYTHONPATH=src`，`uv run --no-sync -p 3.12`）：

```bash
export PATH=/home/appen/.local/bin:$PATH
uv sync --extra test
PYTHONPATH=src uv run --no-sync -p 3.12 python -m pytest tests/ -q --durations=10
# 877 passed, 6 skipped in 102.12s (0:01:42)
```

rebase 修复后全量最慢 10 项（`--durations=10` 采样，call/setup 为 pytest 报告口径）：

| 排名 | 耗时 s | 用例 | 说明 |
| ---: | ---: | --- | --- |
| 1 | 4.43 | `tests/acceptance/test_full_journey.py::test_install_create_org_submit_approve_and_replay` | 真实安装旅程，保留完整安装、smoke 与回放语义。 |
| 2 | 3.52 | `tests/acceptance/test_i5_fault_matrix.py::test_i5_fault_matrix_injects_every_hop_in_isolated_rehearsals` | 八跳并行矩阵 + tracekit 两跳复跑，保留全部检查与 trace 契约断言。 |
| 3 | 3.37 | `tests/acceptance/test_members_e2e.py::test_members_e2e_covers_invitation_acceptance_audit_and_paging` | 成员邀请、验收、审计与分页链路。 |
| 4 | 2.21 | `tests/acceptance/test_i5_multifault_rehearsal.py::test_i5_multifault_rehearsal_three_hops_advance_monotonically` | 三跳多故障级联排练。 |
| 5 | 2.18 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_p91_boundary_probes` | P91 边界探针组合。 |
| 6 | 2.00 setup | `tests/acceptance/test_user_journey_pack.py::test_user_installs_then_launches_turns_and_cancels` | 用户旅程包安装与启动 fixture setup。 |
| 7 | 1.70 | `tests/acceptance/test_i5_trace_boundary.py::test_i5_rehearsal_exposes_trace_boundary_evidence` | trace 边界证据排练。 |
| 8 | 1.68 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_surfaces_p92_tracekit_probe_failure` | tracekit 探针失败面。 |
| 9 | 1.68 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_surfaces_p91_boundary_probe_failures` | P91 边界探针失败面。 |
| 10 | 1.68 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_fwdstack_boundary_probe` | 真实 fwdstack 边界探针。 |

## 2. 最慢用例优化

优化当轮（rebase 前 `ad86cb5` / `862 passed, 6 skipped` 基线）最慢用例为真实安装旅程 `test_install_create_org_submit_approve_and_replay`
（`5.47s`）与 `test_install_script_reuses_an_existing_venv_without_reinstalling`（`2.28s`），
二者耗时都集中在 `install.sh` 的安装阶段。拆解发现两处重复网络/构建成本：

1. `scripts/bootstrap_pip.sh` 已优先用 `uv pip install pip` 引导出较新 pip（本轮为
   `26.3.1`），`install.sh` 随后仍无条件执行 `pip install --upgrade pip` 再次联网访问
   PyPI（约 `0.62s`）。
2. 项目安装固定走 `python -m pip install .`，隔离构建环境每次重新解析/下载构建依赖
   （约 `1.4s`）；同机已有 `uv` 时 `uv pip` 可直接复用缓存完成同一份真实 wheel 构建与
   安装。

优化（`install.sh`）：

- 仅在 pip 主版本 `< 24` 或版本无法识别时执行升级；pip 已较新时跳过冗余联网升级并
  明确输出当前版本。
- 新增 `_pip_install`：有 `uv` 时优先 `uv pip install --python "$VENV_PY" --quiet ...`，
  `uv` 不可用或安装失败时原样回退 `python -m pip install --quiet --disable-pip-version-check ...`；
  wheel / `--dev` 可编辑安装 / 源码安装三条路径均保留完整构建与安装语义。

优化前后（同一宿主机，独占聚焦运行）：

| 用例 | 优化前 | 优化后 |
| --- | ---: | ---: |
| `test_install_create_org_submit_approve_and_replay` | 5.47s | 1.68s |
| `test_install_script_reuses_an_existing_venv_without_reinstalling` | 2.28s | 1.33s |
| `tests/release/test_install_release.py` + 完整旅程同批聚焦运行 | — | 23 passed in 4.49s |

优化后 I5 八跳故障矩阵（`5.08s`）成为全量最慢用例，继续保留 P95 端口与启动加固、
P97 并发度调优及全部逐跳/trace 契约断言，不跳过或弱化任何检查。

## 3. 第十四轮长稳回归扩轮次与资源峰值

以下轮次扩展示意与单用例资源观测来自优化当轮采样；rebase 到 `origin/main@aa92aa6` 未改动
本轮代码与测试常量，修复后全量回归结果见第 5 节。

- `tests/e2e/test_rec_stability.py` 的任务闭环叠加断线半写恢复回放长稳由 144 轮扩展到
  **152 轮**（304 个任务）：保持断线半写 `invalid_recording`、原子替换恢复与
  `ForbiddenModel` 确定性回放断言。
- `tests/cli/test_http_api.py` 的 `POST /api/redispatch` 长稳循环与 G-INT 排练链路循环由
  128 轮扩展到 **136 轮**：交替覆盖默认根角色 `pm` 与显式 `to: dev`，校验任务全部
  `succeeded`、指标收口与监督者 `normal`；默认 serve 未启用 tracekit 时 G-INT 用例按
  既有约定显式 skip trace 断言。
- 单用例资源观测（`/usr/bin/time -v`，Linux x86_64，独占运行；pytest 耗时为
  `--durations` 的 call 时间，括号内为该进程总耗时）：

| 用例 | 轮次 | pytest 耗时 | 墙钟耗时 | 最大常驻内存（RSS） | 结果 |
| --- | ---: | ---: | ---: | ---: | --- |
| `test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable` | 152 | 0.32s（总 0.43s） | 0.58s | 52,616 KiB（约 51.4 MiB） | 通过 |
| `test_F_COMM_004_redispatch_long_run_repeated_cycles_stay_consistent` | 136 | 0.12s（总 0.26s） | 0.45s | 38,780 KiB（约 37.9 MiB） | 通过 |
| `test_F_COMM_004_gint_rehearsal_long_run_stability_and_trace_recovery` | 136 | 0.12s（总 0.25s） | 0.38s | 38,812 KiB（约 37.9 MiB） | tracekit 关闭时 skip |
| 上述两条 HTTP 用例同进程顺序运行 | 136 | 0.12s + 0.12s（总 0.46s） | 0.58s | 38,840 KiB（约 37.9 MiB） | 1 passed, 1 skipped |

本轮单用例观测最高峰值 `52,616 KiB`（约 51.4 MiB），与 P90–P98 的约 `48–52 MiB`
区间持平，扩轮后仍保持亚秒/秒级调用耗时，无持续内存增长迹象；绝对墙钟受宿主并行
负载影响，不作为 CI 硬门槛。

## 4. 文档计数与验收索引同步

- 核对 README、CHANGELOG、USER-GUIDE、ROADMAP 当前计数均为 `877 passed, 6 skipped`
  （883 条收集；main 合入 P104 任务优先级新增 15 条，本分支仅保留既有测试集合与轮次调整，
  未改变收集数），未发现计数漂移；历史阶段验收记录保留各自当时计数，不改写历史。
- `README.md` 验收索引追加本记录入口并追加 P105 验收记录分节；`docs/ROADMAP.md` 末尾
  追加 P105 分节（main 最大编号 P104 顺延 +1）；验收记录编号与链接同步顺延为 P105，
  不修改既有章节编号或历史记录。

## 5. 最终验证结果（2026-12-21）

- `PYTHONPATH=src uv run --no-sync -p 3.12 python -m pytest tests/ -q`：
  `877 passed, 6 skipped in 102.12s (0:01:42)`
- `python tools/check_docs.py --verify-count`：通过（883 collected，`877 passed, 6 skipped`）
- `python tools/check_trace.py`：通过（89 个功能点，MVP 覆盖 `51/51`）
- `python tools/check_health.py`：通过（46 个模块，最大 `httpapi.py` 962 行）
- `bash -n install.sh`：通过
- `git diff --check`：通过
- 本环境未安装 `ruff` 与 `mypy`，未执行这两项检查，不伪造结果。

## 6. 边界

本轮扩展现有长稳循环轮次、核对全量基线与资源峰值，并优化安装阶段的冗余 pip 升级与
重复联网安装成本；不改变任务状态机、调度、HTTP 路由语义、错误码、录制格式、依赖或
版本号；不跳过或弱化真实安装旅程、smoke、trace 边界、trace 契约、tracekit 闭环、
安全边界或并发断言，也不宣称真实八项目或 15 项目全量真实联调完成。
