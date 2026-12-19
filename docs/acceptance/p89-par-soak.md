# P89 · 第四轮长稳回归、基线核对与最慢用例持续加速（`p89-par-soak`）

- 分支：`p89-par-soak`（基于 `origin/main@f26fee4`，不直接修改 `main`）
- 日期：2026-12-19
- 类型：并行线长稳回归扩轮次、全量基线核对、最慢用例持续优化与文档计数同步
- 相关测试：`tests/e2e/test_rec_stability.py`、`tests/cli/test_http_api.py`、
  `tests/cli/test_cli.py`、`tests/cli/test_p45_members_ux.py`、`tests/e2e/test_sup.py`、
  `tests/release/test_release_rehearsal.py`、`tests/acceptance/test_members_e2e.py`

## 1. 全量 pytest 基线核对

`origin/main@f26fee4` 已合入 P88-next（I5 真实 tun-cake 检查器与指标契约，`2b06f57`），
当前收集 **837 条**用例，基线为 `831 passed, 6 skipped`。首次全量运行暴露文档漂移：
`docs/ROADMAP.md` 顶部当前基线仍写 `828 passed, 6 skipped`，导致
`tests/tools/test_check_docs.py::test_repository_docs_pass_static_checks` 失败；其余
`830 passed, 6 skipped` 通过。本轮已将 ROADMAP、PLATFORMS 与跨平台看板当前计数同步为
`831 passed, 6 skipped`（837 条收集）后复跑全量通过。

基线耗时采样（Linux x86_64，CPython 3.13.18，`PYTHONPATH=src`）：

```bash
python -m pytest -q --durations=20 --junitxml=/tmp/p89-baseline.xml
# 首轮（含 1 条文档计数失败）：1 failed, 830 passed, 6 skipped in 159.40s (0:02:39)
```

JUnit 记录的 837 条用例自身耗时合计 `157.68s`；同步文档后的最终全量耗时见第 5 节。
目录分布：`tests/acceptance` 68.51s（43.4%）、`tests/release` 31.26s（19.8%）、
`tests/cli` 23.11s（14.7%）、`tests/contract` 22.20s（14.1%）、`tests/e2e` 11.07s
（7.0%），其余套件合计不足 1.5s。

## 2. 最慢 10 个用例与持续优化动作

基线最慢 10 个用例（合计约 `91.03s`，占全部用例耗时约 `57.7%`）：

| 排名 | 基线耗时 s | 用例 | 本轮处理 |
| ---: | ---: | --- | --- |
| 1 | 30.83 | `tests/acceptance/test_full_journey.py::test_install_create_org_submit_approve_and_replay` | 安装/venv bootstrap 网络耗时主导；保留真实旅程语义，后续建议共享预构建 wheel/pip 缓存。 |
| 2 | 26.13 | `tests/release/test_install_release.py::test_install_script_reuses_an_existing_venv_without_reinstalling` | 首次安装与复用同测；保留受损 ensurepip 回归语义，资源开销仍在 `get-pip.py` 下载与安装。 |
| 3 | 24.16 | `tests/acceptance/test_user_journey_pack.py::test_user_installs_then_launches_turns_and_cancels` | 模块级已安装 venv 夹具复用；setup 耗时集中于首次安装网络引导。 |
| 4 | 2.94 | `tests/acceptance/test_members_e2e.py::test_members_e2e_covers_invitation_acceptance_audit_and_paging` | 将固定 `sleep 1.2s` 改为轮询邀请接受页直到过期，保留过期列表与 410 断言；实测降至约 `1.70s`。 |
| 5 | 2.22 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_contract_doubles_cover_full_chain` | 真实 `platoon serve` + 9 条链路合同替身，保留全链验收覆盖。 |
| 6 | 1.34 | `tests/cli/test_p45_members_ux.py::test_invitation_page_explains_expired_and_revoked` | 过期邀请 TTL 从 1s 改为 0.05s，固定 `sleep 1.1s` 改为轮询页面出现“已过期”；实测降至约 `0.18s`。 |
| 7 | 1.22 | `tests/acceptance/test_i5_netlink_rehearsal.py::test_i5_netlink_rehearsal_runs_explicit_tun_cake_checker` | 显式真实检查器路径，保留边界断言。 |
| 8 | 1.20 | `tests/release/test_release_rehearsal.py::test_timeout_kills_the_whole_process_group` | 孙进程晚写延迟 0.8s → 0.4s、超时后观察等待 1.0s → 0.6s；仍验证超时杀掉整个进程组；实测约 `0.80s`。 |
| 9 | 1.07 | `tests/cli/test_cli.py::test_run_announces_when_a_task_needs_human_approval` | 审批阻塞等待从 1s 压到 0.3s，保留超时退出码与审批提示断言；实测降至约 `0.37s`。 |
| 10 | 1.02 | `tests/acceptance/test_e2e_release.py::test_e2e_release_covers_replay_boundaries` | 脚本 14 项回放边界验收，保留全部报告断言。 |

额外同步优化：`tests/e2e/test_sup.py::test_F_SUP_001_b_idle_agents_are_not_mistaken_for_lost`
按声明心跳超时等比例缩小等待窗口（从 1.0s 降至约 0.15s），继续验证 idle 不误判失联。

## 3. 第四轮长稳回归扩轮次与资源峰值

- `tests/e2e/test_rec_stability.py` 的 64 轮长稳/回放闭环扩展到 **72 轮**（144 个任务）：
  保持断线半写 `invalid_recording`、原子替换恢复与 `ForbiddenModel` 确定性回放断言。
- `tests/cli/test_http_api.py` 的 `POST /api/redispatch` 长稳循环与 G-INT 排练链路循环由
  48 轮扩展到 **56 轮**：交替覆盖默认根角色 `pm` 与显式 `to: dev`，校验任务全部
  `succeeded`、指标收口与监督者 `normal`；默认 serve 未启用 tracekit 时 G-INT 用例按
  既有约定显式 skip trace 断言。
- 单用例资源观测（`/usr/bin/time -v`，Linux x86_64，CPython 3.13.18）：

| 用例 | 轮次 | 墙钟耗时 | 最大常驻内存（RSS） | 结果 |
| --- | ---: | ---: | ---: | --- |
| `test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable` | 72 | 0.28s | 44,960 KiB（约 43.9 MiB） | 通过 |
| `test_F_COMM_004_redispatch_long_run_repeated_cycles_stay_consistent` | 56 | 0.30s | 38,720 KiB（约 37.8 MiB） | 通过 |
| `test_F_COMM_004_gint_rehearsal_long_run_stability_and_trace_recovery` | 56 | 0.38s | 38,628 KiB（约 37.7 MiB） | tracekit 关闭时 skip |
| 上述两条 HTTP 用例同进程顺序运行 | 56 | 0.49s | 38,704 KiB（约 37.8 MiB） | 1 passed, 1 skipped |

本轮单用例观测最高峰值 `44,960 KiB`（约 43.9 MiB），与 P88 第三轮峰值基本持平；
扩轮后仍保持亚秒级，无内存增长迹象。

## 4. 文档计数与验收索引同步

- `docs/ROADMAP.md` 顶部当前基线由 `828 passed, 6 skipped` 更新为 `831 passed, 6 skipped`，
  并追加 P89 章节（第四轮长稳、基线核对与最慢用例持续优化）。
- `docs/PLATFORMS.md` 与 `docs/cross-platform.md` 当前基线计数同步为 `831 passed, 6 skipped`。
- `README.md` 验收索引追加本记录入口。
- `README.md` / `CHANGELOG.md` / `docs/USER-GUIDE.md` 已为 `831 passed, 6 skipped`，保持不变；
  历史阶段验收记录保留各自当时计数，不改写历史。

## 5. 最终验证结果（2026-12-19）

- `PYTHONPATH=src python -m pytest -q`：`831 passed, 6 skipped in 141.55s (0:02:21)`
- `ruff check .`：通过
- `ruff format --check .`：通过
- `mypy`：通过（63 source files）
- `python tools/check_trace.py`：功能点 89 个，MVP 覆盖 `51/51`
- `python tools/check_docs.py --verify-count`：通过（837 collected）
- `python tools/check_health.py`：通过

## 6. 边界

本轮扩展既有长稳循环轮次、优化测试等待方式并同步文档，不改变任务状态机、调度、HTTP
路由语义、错误码、录制格式、依赖或版本号；最慢 3 条真实安装旅程仍保留完整安装语义，
后续可继续通过预构建 wheel / pip 缓存降低网络安装成本，而不以跳过或弱化断言换取速度。
