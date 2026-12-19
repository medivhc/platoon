# P92 · 第七轮长稳回归、基线核对与慢用例持续优化（`p92-par-soak`）

- 分支：`p92-par-soak`（基于 `origin/main@de13c4b`，独立 worktree，不直接修改 `main`）
- 日期：2026-12-19
- 类型：并行线长稳回归扩轮次、全量基线核对、慢用例持续优化与文档计数同步
- 相关测试：`tests/e2e/test_rec_stability.py`、`tests/cli/test_http_api.py`、
  `tests/acceptance/test_i5_netlink_rehearsal.py`、`tests/acceptance/test_gint_rehearsal.py`

## 1. 全量 pytest 基线核对

`origin/main@de13c4b` 已合入 P91-next（I5 真实 tun-cake / agent-runtime / agent-fleet
边界探针），当前收集 **844 条**用例，基线为 `838 passed, 6 skipped`。本轮核对 README、
CHANGELOG、USER-GUIDE、ROADMAP 与 PLATFORMS 当前计数均为 `838 passed, 6 skipped`；
同时发现 `docs/cross-platform.md` 后续基线仍停留在 P90 的 `836 passed, 6 skipped`
（该页不在 `check_docs.py` 自动计数覆盖范围），本轮已同步为 `838 passed, 6 skipped`，
历史阶段验收记录保留各自当时计数。

基线耗时采样（Linux x86_64，CPython 3.13.5，`PYTHONPATH=src`）：

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q --durations=25 --junitxml=/tmp/p92-baseline.xml
# 838 passed, 6 skipped in 222.65s (0:03:42)
```

JUnit 记录的 844 条用例自身耗时合计约 `221.67s`。目录分布：`tests/acceptance` 116.94s
（52.8%）、`tests/release` 49.23s（22.2%）、`tests/contract` 22.23s（10.0%）、
`tests/cli` 21.55s（9.7%）、`tests/e2e` 10.28s（4.6%），其余套件合计不足 1.0s。
前 3 条真实安装旅程合计约 `141.47s`，占全部用例耗时约 `63.8%`，仍是全量耗时主导项；
本轮网络安装耗时较上轮上升，属于外部下载波动而非代码回归。

## 2. 最慢 10 个用例与持续优化动作

基线最慢 10 个用例（合计约 `152.59s`，占全部用例耗时约 `68.8%`）：

| 排名 | 基线耗时 s | 用例 | 本轮处理 |
| ---: | ---: | --- | --- |
| 1 | 50.06 | `tests/acceptance/test_full_journey.py::test_install_create_org_submit_approve_and_replay` | 真实安装旅程，保留端到端语义；受网络安装成本波动主导。 |
| 2 | 46.67 | `tests/acceptance/test_user_journey_pack.py::test_user_installs_then_launches_turns_and_cancels` | 真实 venv 安装与网络引导主导；保留完整安装语义，后续建议共享预构建 wheel / pip 缓存。 |
| 3 | 44.74 | `tests/release/test_install_release.py::test_install_script_reuses_an_existing_venv_without_reinstalling` | 首次安装与复用同测，保留受损 ensurepip 回归语义；`get-pip.py` 下载安装为固定成本。 |
| 4 | 2.16 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_p91_boundary_probes` | tun-cake / agent-runtime / agent-fleet 探针健康轮询由 `0.05s` 收紧到 `0.01s`，保留 15/15 与契约差异断言。 |
| 5 | 1.68 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_explicit_tun_cake_checker` | 显式真实检查器路径，保留边界断言。 |
| 6 | 1.67 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_contract_doubles_cover_full_chain` | 全链合同替身验收，保留 9/9 报告断言。 |
| 7 | 1.66 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_surfaces_service_probe_failure` | 服务探针失败面验证，保留稳定失败断言。 |
| 8 | 1.62 | `tests/acceptance/test_members_e2e.py::test_members_e2e_covers_invitation_acceptance_audit_and_paging` | 已按需轮询过期页；`expires_at` 秒级截断使 1s TTL 为稳定下界，保留不变。 |
| 9 | 1.17 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_surfaces_p91_boundary_probe_failures` | 探针失败面健康轮询收紧到 `0.01s`，保留失败面与差异断言。 |
| 10 | 1.16 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_real_service_boundary_probes` | real certwarden / cake-control 探针健康轮询保持 `0.01s`，保留 15/15 边界。 |

本轮持续优化：`scripts/i5_netlink_rehearsal.py` 剩余的 tun-cake / agent-runtime /
agent-fleet 探针启动健康轮询由 `0.05s` 收紧到 `0.01s`；`scripts/gint_rehearsal.py`
的 nexus-ui 故障/修复看板刷新等待由 `0.1s` 收紧到 `0.02s`。全部验收断言、真实探针
边界与真实安装旅程语义保持不变。

## 3. 第七轮长稳回归扩轮次与资源峰值

- `tests/e2e/test_rec_stability.py` 的 88 轮长稳/回放闭环扩展到 **96 轮**（192 个任务）：
  保持断线半写 `invalid_recording`、原子替换恢复与 `ForbiddenModel` 确定性回放断言。
- `tests/cli/test_http_api.py` 的 `POST /api/redispatch` 长稳循环与 G-INT 排练链路循环由
  72 轮扩展到 **80 轮**：交替覆盖默认根角色 `pm` 与显式 `to: dev`，校验任务全部
  `succeeded`、指标收口与监督者 `normal`；默认 serve 未启用 tracekit 时 G-INT 用例按
  既有约定显式 skip trace 断言。
- 单用例资源观测（`/usr/bin/time -v`，Linux x86_64，CPython 3.13.5）：

| 用例 | 轮次 | pytest 耗时 | 墙钟耗时 | 最大常驻内存（RSS） | 结果 |
| --- | ---: | ---: | ---: | ---: | --- |
| `test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable` | 96 | 0.45s | 0.73s | 47,704 KiB（约 46.6 MiB） | 通过 |
| `test_F_COMM_004_redispatch_long_run_repeated_cycles_stay_consistent` | 80 | 0.87s | 1.08s | 48,652 KiB（约 47.5 MiB） | 通过 |
| `test_F_COMM_004_gint_rehearsal_long_run_stability_and_trace_recovery` | 80 | 0.33s | 0.48s | 38,824 KiB（约 37.9 MiB） | tracekit 关闭时 skip |
| 上述两条 HTTP 用例同进程顺序运行 | 80 | 0.44s | 0.58s | 39,024 KiB（约 38.1 MiB） | 1 passed, 1 skipped |

本轮单用例观测最高峰值 `48,652 KiB`（约 47.5 MiB），与 P90/P91 的 `48,360 KiB` /
`48,780 KiB` 基本持平；扩轮后仍保持亚秒级，无持续内存增长迹象（单样本耗时随宿主
负载存在波动，不作为 CI 硬门槛）。

## 4. 文档计数与验收索引同步

- `docs/ROADMAP.md` 顶部追加 P92 第七轮长稳、全量基线核对与慢用例优化摘要，当前基线
  保持 `838 passed, 6 skipped`，并追加 P92 章节。
- `README.md` 验收索引追加本记录入口。
- `README.md` / `CHANGELOG.md` / `docs/USER-GUIDE.md` / `docs/ROADMAP.md` /
  `docs/PLATFORMS.md` / `docs/cross-platform.md` 当前计数统一为 `838 passed, 6 skipped`
  （844 条收集）；历史阶段验收记录保留各自当时计数，不改写历史。

## 5. 最终验证结果（2026-12-19）

- `PYTHONPATH=src .venv/bin/python -m pytest -q`：`838 passed, 6 skipped in 226.56s (0:03:46)`
- `ruff check .`：通过
- `ruff format --check .`：通过
- `mypy`：通过
- `python tools/check_docs.py --verify-count`：通过（844 collected）
- `python tools/check_trace.py`：通过
- `python tools/check_health.py`：通过

## 6. 边界

本轮扩展既有长稳循环轮次、收紧探针与看板本地轮询等待并同步文档，不改变任务状态机、
调度、HTTP 路由语义、错误码、录制格式、依赖或版本号；最慢 3 条真实安装旅程仍保留完整
安装语义，后续可继续通过预构建 wheel / pip 缓存降低网络安装成本，而不以跳过或弱化断言
换取速度。
