# P94 · 第九轮长稳回归、基线核对与慢用例持续优化（`p94-par-soak`）

- 分支：`p94-par-soak`（基于 `origin/main@b32ab14`，独立 worktree，不直接修改 `main`）
- 日期：2026-12-20
- 类型：并行线长稳回归扩轮次、全量基线核对、慢用例持续优化与文档计数同步
- 相关测试：`tests/e2e/test_rec_stability.py`、`tests/cli/test_http_api.py`、
  `tests/acceptance/test_i5_fault_matrix.py`、`scripts/i5_fault_matrix.py`

## 1. 全量 pytest 基线核对

`origin/main@b32ab14` 已合入 P93-next（I5 八跳故障注入矩阵），当前收集 **849 条**用例，
基线为 `843 passed, 6 skipped`。本轮核对 README、CHANGELOG、USER-GUIDE、ROADMAP 与
PLATFORMS 当前计数均为 `843 passed, 6 skipped`；同时发现 `docs/cross-platform.md`
后续基线仍停留在 P93 长稳的 `840 passed, 6 skipped`（该页不在 `check_docs.py` 自动计数
覆盖范围），本轮已同步为 `843 passed, 6 skipped`，历史阶段验收记录保留各自当时计数。

基线耗时采样（Linux x86_64，CPython 3.13.5，`PYTHONPATH=src`）：

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q --durations=25 --junitxml=/tmp/p94-baseline.xml
# 843 passed, 6 skipped in 187.71s (0:03:07)
```

JUnit 记录的 849 条用例自身耗时合计约 `185.18s`。目录分布：`tests/acceptance` 91.06s
（49.2%）、`tests/cli` 31.15s（16.8%）、`tests/release` 27.96s（15.1%）、
`tests/contract` 21.95s（11.9%）、`tests/e2e` 10.55s（5.7%），其余套件合计约 2.5s。
前 3 条真实安装旅程合计约 `71.63s`，占全部用例耗时约 `38.7%`；P93 新增的八跳故障
注入矩阵单用例约 `13.93s`（占约 7.5%），是本轮除安装旅程外最大的可优化项。

## 2. 最慢 10 个用例与持续优化动作

基线最慢 10 个用例（合计约 `97.56s`，占全部用例耗时约 `52.7%`）：

| 排名 | 基线耗时 s | 用例 | 本轮处理 |
| ---: | ---: | --- | --- |
| 1 | 24.79 | `tests/acceptance/test_user_journey_pack.py::test_user_installs_then_launches_turns_and_cancels` | 真实 venv 安装与网络引导主导；保留完整安装语义，后续建议共享预构建 wheel / pip 缓存。 |
| 2 | 24.21 | `tests/acceptance/test_full_journey.py::test_install_create_org_submit_approve_and_replay` | 真实安装旅程，保留端到端语义；受网络安装成本波动主导。 |
| 3 | 22.63 | `tests/release/test_install_release.py::test_install_script_reuses_an_existing_venv_without_reinstalling` | 首次安装与复用同测，保留受损 ensurepip 回归语义；`get-pip.py` 下载安装为固定成本。 |
| 4 | 13.93 | `tests/acceptance/test_i5_fault_matrix.py::test_i5_fault_matrix_injects_every_hop_in_isolated_rehearsals` | 八跳独立临时环境子排练改为 `ThreadPoolExecutor` 最多 4 并发，保持报告行序与 components 选择确定性；实测降至 `3.42s`（墙钟 3.79s）。 |
| 5 | 2.69 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_surfaces_service_probe_failure` | 服务探针失败面验证，健康轮询保持 `0.01s`，保留稳定失败断言。 |
| 6 | 2.19 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_p91_boundary_probes` | tun-cake / agent-runtime / agent-fleet 探针，保留 15/15 与契约差异断言。 |
| 7 | 2.18 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_fwdstack_boundary_probe` | fwdstack 版本/平台/配置/生命周期探针，保留真实/替身边界。 |
| 8 | 1.69 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_real_service_boundary_probes` | real certwarden / cake-control 探针，保留 15/15 边界。 |
| 9 | 1.68 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_surfaces_fwdstack_probe_failure` | fwdstack 失败面验证，保留稳定失败断言。 |
| 10 | 1.58 | `tests/acceptance/test_members_e2e.py::test_members_e2e_covers_invitation_acceptance_audit_and_paging` | 已按需轮询过期页；`expires_at` 秒级截断使 1s TTL 为稳定下界，保留不变。 |

本轮核心优化：`scripts/i5_fault_matrix.py` 为每个故障跳使用独立临时目录、随机端口与
子报告文件，天然可隔离并行；本轮用 `ThreadPoolExecutor(max_workers=min(4, len(selected)))`
并行执行子排练，并通过 `executor.map` 保持 `selected` 行序与首个非空 `components` 的
确定性选择，报告文本、失败明细、JSON 摘要字段与退出码均保持不变。故障矩阵测试文件
3 条用例复测 `3 passed`（主用例 3.42s / 墙钟 3.79s / 33,896 KiB），较基线 13.93s 缩短
约 75%。

## 3. 第九轮长稳回归扩轮次与资源峰值

- `tests/e2e/test_rec_stability.py` 的 104 轮长稳/回放闭环扩展到 **112 轮**（224 个任务）：
  保持断线半写 `invalid_recording`、原子替换恢复与 `ForbiddenModel` 确定性回放断言。
- `tests/cli/test_http_api.py` 的 `POST /api/redispatch` 长稳循环与 G-INT 排练链路循环由
  88 轮扩展到 **96 轮**：交替覆盖默认根角色 `pm` 与显式 `to: dev`，校验任务全部
  `succeeded`、指标收口与监督者 `normal`；默认 serve 未启用 tracekit 时 G-INT 用例按
  既有约定显式 skip trace 断言。
- 单用例资源观测（`/usr/bin/time -v`，Linux x86_64，CPython 3.13.5）：

| 用例 | 轮次 | pytest 耗时 | 墙钟耗时 | 最大常驻内存（RSS） | 结果 |
| --- | ---: | ---: | ---: | ---: | --- |
| `test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable` | 112 | 0.25s | 0.39s | 49,600 KiB（约 48.4 MiB） | 通过 |
| `test_F_COMM_004_redispatch_long_run_repeated_cycles_stay_consistent` | 96 | 0.35s | 0.48s | 49,592 KiB（约 48.4 MiB） | 通过 |
| `test_F_COMM_004_gint_rehearsal_long_run_stability_and_trace_recovery` | 96 | 0.22s | 0.34s | 38,684 KiB（约 37.8 MiB） | tracekit 关闭时 skip |
| 上述两条 HTTP 用例同进程顺序运行 | 96 | 0.39s | 0.50s | 39,056 KiB（约 38.1 MiB） | 1 passed, 1 skipped |

本轮单用例观测最高峰值 `49,600 KiB`（约 48.4 MiB），较 P90–P93 的约 `48 MiB` 区间略升
（约 1% 以内），扩轮后仍保持亚秒级，无持续内存增长迹象（单样本耗时随宿主负载波动，
不作为 CI 硬门槛）。

## 4. 文档计数与验收索引同步

- `docs/ROADMAP.md` 顶部追加 P94 第九轮长稳、全量基线核对与慢用例优化摘要，当前基线
  保持 `843 passed, 6 skipped`，并追加 P94 章节。
- `README.md` 验收索引追加本记录入口。
- `README.md` / `CHANGELOG.md` / `docs/USER-GUIDE.md` / `docs/ROADMAP.md` /
  `docs/PLATFORMS.md` / `docs/cross-platform.md` 当前计数统一为 `843 passed, 6 skipped`
  （849 条收集）；历史阶段验收记录保留各自当时计数，不改写历史。

## 5. 最终验证结果（2026-12-20）

- `PYTHONPATH=src .venv/bin/python -m pytest -q`：`843 passed, 6 skipped in 174.65s (0:02:54)`
- `ruff check .`：通过
- `ruff format --check .`：通过
- `mypy`：通过
- `python tools/check_docs.py --verify-count`：通过（849 collected）
- `python tools/check_trace.py`：通过
- `python tools/check_health.py`：通过

## 6. 边界

本轮扩展既有长稳循环轮次、将相互隔离的故障矩阵子排练并行化并同步文档，不改变产品
代码、任务状态机、调度、HTTP 路由语义、错误码、录制格式、依赖或版本号；最慢 3 条
真实安装旅程仍保留完整安装语义，后续可继续通过预构建 wheel / pip 缓存降低网络安装
成本，而不以跳过或弱化断言换取速度。
