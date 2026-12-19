# P93 · 第八轮长稳回归、基线核对与慢用例持续优化（`p93-par-soak`）

- 分支：`p93-par-soak`（基于 `origin/main@66b2de4`，独立 worktree，不直接修改 `main`）
- 日期：2026-12-20
- 类型：并行线长稳回归扩轮次、全量基线核对、慢用例持续优化与文档计数同步
- 相关测试：`tests/e2e/test_rec_stability.py`、`tests/cli/test_http_api.py`、
  `tests/cli/test_cli_remote_approval.py`、`tests/contract/test_http_api_contract.py`、
  `tests/support/http.py`

## 1. 全量 pytest 基线核对

`origin/main@66b2de4` 已合入 P92-next（I5 真实 tracekit CLI 闭环探针），当前收集
**846 条**用例，基线为 `840 passed, 6 skipped`。本轮核对 README、CHANGELOG、
USER-GUIDE、ROADMAP 与 PLATFORMS 当前计数均为 `840 passed, 6 skipped`；同时发现
`docs/cross-platform.md` 后续基线仍停留在 P91 的 `838 passed, 6 skipped`（该页不在
`check_docs.py` 自动计数覆盖范围），本轮已同步为 `840 passed, 6 skipped`，历史阶段
验收记录保留各自当时计数。

基线耗时采样（Linux x86_64，CPython 3.13.5，`PYTHONPATH=src`）：

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q --durations=25 --junitxml=/tmp/p93-baseline.xml
# 840 passed, 6 skipped in 184.47s (0:03:04)
```

JUnit 记录的 846 条用例自身耗时合计约 `182.82s`。目录分布：`tests/acceptance` 95.44s
（52.2%）、`tests/release` 32.47s（17.8%）、`tests/contract` 22.14s（12.1%）、
`tests/cli` 20.95s（11.5%）、`tests/e2e` 10.31s（5.6%），其余套件合计不足 1.6s。
前 3 条真实安装旅程合计约 `101.24s`，占全部用例耗时约 `55.4%`，仍是全量耗时主导项；
本轮网络安装耗时较上轮回落，仍存在外部下载波动。

## 2. 最慢 10 个用例与持续优化动作

基线最慢 10 个用例（合计约 `112.30s`，占全部用例耗时约 `61.4%`）：

| 排名 | 基线耗时 s | 用例 | 本轮处理 |
| ---: | ---: | --- | --- |
| 1 | 45.97 | `tests/acceptance/test_full_journey.py::test_install_create_org_submit_approve_and_replay` | 真实安装旅程，保留端到端语义；受网络安装成本波动主导。 |
| 2 | 27.96 | `tests/acceptance/test_user_journey_pack.py::test_user_installs_then_launches_turns_and_cancels` | 真实 venv 安装与网络引导主导；保留完整安装语义，后续建议共享预构建 wheel / pip 缓存。 |
| 3 | 27.31 | `tests/release/test_install_release.py::test_install_script_reuses_an_existing_venv_without_reinstalling` | 首次安装与复用同测，保留受损 ensurepip 回归语义；`get-pip.py` 下载安装为固定成本。 |
| 4 | 2.17 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_contract_doubles_cover_full_chain` | 全链合同替身验收，保留 9/9 与探针未运行边界断言。 |
| 5 | 1.68 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_p91_boundary_probes` | tun-cake / agent-runtime / agent-fleet 探针，健康轮询保持 `0.01s`，保留 15/15 断言。 |
| 6 | 1.67 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_surfaces_service_probe_failure` | 服务探针失败面验证，保留稳定失败断言。 |
| 7 | 1.67 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_surfaces_p91_boundary_probe_failures` | P91 探针失败面验证，保留失败与差异断言。 |
| 8 | 1.49 | `tests/acceptance/test_members_e2e.py::test_members_e2e_covers_invitation_acceptance_audit_and_paging` | 已按需轮询过期页；`expires_at` 秒级截断使 1s TTL 为稳定下界，保留不变。 |
| 9 | 1.19 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_explicit_tun_cake_checker` | 显式真实检查器路径，保留边界断言。 |
| 10 | 1.18 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_fwdstack_boundary_probe` | fwdstack 版本/平台/配置/生命周期探针，保留真实/替身边界。 |

本轮持续优化：`tests/support/http.py::wait_for_approval` 默认轮询间隔由 `0.05s` 收紧到
`0.01s`；`tests/cli/test_cli_remote_approval.py` 的审批等待与根任务终态轮询由 `0.05s`
收紧到 `0.01s`；`tests/cli/test_http_api.py` 的任务终态、取消、重派与长稳收口轮询由
`0.05s` 收紧到 `0.01s`。仅调整测试等待粒度，保留全部状态、错误码、指标与 trace 断言；
相关模块局部复测 80 passed, 1 skipped（含 soak 两用例与审批/HTTP/契约用例）。

## 3. 第八轮长稳回归扩轮次与资源峰值

- `tests/e2e/test_rec_stability.py` 的 96 轮长稳/回放闭环扩展到 **104 轮**（208 个任务）：
  保持断线半写 `invalid_recording`、原子替换恢复与 `ForbiddenModel` 确定性回放断言。
- `tests/cli/test_http_api.py` 的 `POST /api/redispatch` 长稳循环与 G-INT 排练链路循环由
  80 轮扩展到 **88 轮**：交替覆盖默认根角色 `pm` 与显式 `to: dev`，校验任务全部
  `succeeded`、指标收口与监督者 `normal`；默认 serve 未启用 tracekit 时 G-INT 用例按
  既有约定显式 skip trace 断言。
- 单用例资源观测（`/usr/bin/time -v`，Linux x86_64，CPython 3.13.5）：

| 用例 | 轮次 | pytest 耗时 | 墙钟耗时 | 最大常驻内存（RSS） | 结果 |
| --- | ---: | ---: | ---: | ---: | --- |
| `test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable` | 104 | 0.18s | 0.31s | 48,960 KiB（约 47.8 MiB） | 通过 |
| `test_F_COMM_004_redispatch_long_run_repeated_cycles_stay_consistent` | 88 | 0.25s | 0.35s | 48,692 KiB（约 47.6 MiB） | 通过 |
| `test_F_COMM_004_gint_rehearsal_long_run_stability_and_trace_recovery` | 88 | 0.34s | 0.45s | 38,924 KiB（约 38.0 MiB） | tracekit 关闭时 skip |
| 上述两条 HTTP 用例同进程顺序运行 | 88 | 0.39s | 0.49s | 38,928 KiB（约 38.0 MiB） | 1 passed, 1 skipped |

本轮单用例观测最高峰值 `48,960 KiB`（约 47.8 MiB），与 P90–P92 的约 `48 MiB` 区间持平；
扩轮并收紧测试轮询后仍保持亚秒级，无持续内存增长迹象（单样本耗时随宿主负载波动，
不作为 CI 硬门槛）。

## 4. 文档计数与验收索引同步

- `docs/ROADMAP.md` 顶部追加 P93 第八轮长稳、全量基线核对与慢用例优化摘要，当前基线
  保持 `840 passed, 6 skipped`，并追加 P93 章节。
- `README.md` 验收索引追加本记录入口。
- `README.md` / `CHANGELOG.md` / `docs/USER-GUIDE.md` / `docs/ROADMAP.md` /
  `docs/PLATFORMS.md` / `docs/cross-platform.md` 当前计数统一为 `840 passed, 6 skipped`
  （846 条收集）；历史阶段验收记录保留各自当时计数，不改写历史。

## 5. 最终验证结果（2026-12-20）

- `PYTHONPATH=src .venv/bin/python -m pytest -q`：`840 passed, 6 skipped in 172.80s (0:02:52)`
- `ruff check .`：通过
- `ruff format --check .`：通过
- `mypy`：通过
- `python tools/check_docs.py --verify-count`：通过（846 collected）
- `python tools/check_trace.py`：通过
- `python tools/check_health.py`：通过

## 6. 边界

本轮扩展既有长稳循环轮次、收紧测试侧轮询等待并同步文档，不改变产品代码、任务状态机、
调度、HTTP 路由语义、错误码、录制格式、依赖或版本号；最慢 3 条真实安装旅程仍保留完整
安装语义，后续可继续通过预构建 wheel / pip 缓存降低网络安装成本，而不以跳过或弱化断言
换取速度。
