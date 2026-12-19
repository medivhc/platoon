# P88 · 第三轮长稳回归、全量基线核对与最慢用例建议（`p88-par-soak`）

- 分支：`p88-par-soak`（基于 `origin/main@235fdea`，不直接修改 `main`）
- 日期：2026-12-19
- 类型：并行线长稳回归扩轮次、全量基线核对与文档计数同步（不改产品行为）
- 相关测试：`tests/e2e/test_rec_stability.py`、`tests/cli/test_http_api.py`

## 1. 全量 pytest 基线核对

`origin/main@235fdea` 合入了 P87-i5 网络全家桶排练（`2d1f95c`），当前收集 **834 条**
用例，基线为 `828 passed, 6 skipped`（较 P87 第二轮 +2 条 I5 用例）。首次全量运行时
暴露出一处文档漂移：`docs/ROADMAP.md` 顶部当前基线仍写 `826 passed, 6 skipped`，导致
`tests/tools/test_check_docs.py::test_repository_docs_pass_static_checks` 失败；其余
`827 passed, 6 skipped` 全部通过。本轮将 ROADMAP、PLATFORMS 与跨平台看板的当前计数同步为
`828 passed, 6 skipped`（834 条收集）后复跑全量通过。

基线耗时采样（Linux x86_64，CPython 3.13.18，`PYTHONPATH=src`）：

```bash
python -m pytest -q --durations=20 --junitxml=/tmp/p88-baseline.xml
```

首轮（含 1 条文档计数失败）`220.25s`，JUnit 记录的 834 条用例自身耗时合计 `218.49s`；
同步文档后的最终全量耗时见第 5 节。目录分布：`tests/acceptance` 103.46s（47.4%）、
`tests/release` 52.81s（24.2%）、`tests/cli` 27.22s（12.5%）、`tests/contract` 22.22s
（10.2%）、`tests/e2e` 11.13s（5.1%），其余套件合计不足 2s。

## 2. 最慢 10 个用例与加速/拆分建议

Top-10 合计 `149.21s`，占全部用例耗时 `68.3%`；前 3 条安装/首次旅程用例合计
`139.63s`（63.9%）。

| 排名 | 耗时 s | 用例 | 加速或拆分建议 |
| ---: | ---: | --- | --- |
| 1 | 47.41 | `tests/release/test_install_release.py::test_install_script_reuses_an_existing_venv_without_reinstalling` | 把首次 venv 创建与“复用既有 venv 不重装”断言拆成两条；用 session 级预构建 venv/wheel 缓存或复制目录模板替代每轮真实 pip 安装，复用检查只校验脚本分支与目录未被重写。 |
| 2 | 46.32 | `tests/acceptance/test_user_journey_pack.py::test_user_installs_then_launches_turns_and_cancels` | 当前耗时集中在 setup 的首次安装；把安装产物做成模块级 fixture（一次构建、多用例复用），并把“安装”与“启动→回合→取消”拆成两条用例，保留一条独立安装冒烟即可。 |
| 3 | 45.90 | `tests/acceptance/test_full_journey.py::test_install_create_org_submit_approve_and_replay` | 单条串起安装、建组织、审批、回放四阶段；按阶段拆成 2~3 条用例，共享 session 级已安装环境，避免每条重复执行 `install.sh`，回放阶段继续使用禁止模型。 |
| 4 | 2.83 | `tests/acceptance/test_members_e2e.py::test_members_e2e_covers_invitation_acceptance_audit_and_paging` | 保持端到端覆盖但拆分脚本启动与各阶段断言；让 HTTP 服务在模块内复用，分页/审计可用参数化减少重复启动与轮询。 |
| 5 | 1.39 | `tests/cli/test_p45_members_ux.py::test_invitation_page_explains_expired_and_revoked` | 把公共 CLI/服务启动下沉到模块级 fixture；过期/撤销两种页面场景参数化，仅保留必要的邀请状态构造。 |
| 6 | 1.20 | `tests/release/test_release_rehearsal.py::test_timeout_kills_the_whole_process_group` | 保留真实进程组清理断言，但将演练超时参数压到最小可观测值；其余固定等待改用事件/轮询确认子进程已启动，不做无谓 sleep。 |
| 7 | 1.08 | `tests/cli/test_cli.py::test_run_announces_when_a_task_needs_human_approval` | 与同文件其它 CLI 运行用例共享已安装/脚本夹具，避免每个用例独立付解释器与启动成本；审批提示断言可与取消路径合并为一条场景。 |
| 8 | 1.06 | `tests/release/test_release_metadata.py::test_release_e2e_script_writes_an_acceptance_report` | 报告内容断言与真实子进程执行拆分；使用临时桩 `platoon` 可执行文件校验报告结构，真实脚本执行留给单条端到端冒烟。 |
| 9 | 1.01 | `tests/e2e/test_integration_engine.py::test_F_AGENT_010_d_engine_trace_id_is_recorded_and_optional` | trace 开启/关闭两分支拆为两条短用例并共享 engine 夹具；关闭分支直接断言无 trace 文件产生，避免完整组织启动后再验证。 |
| 10 | 1.01 | `tests/e2e/test_sup.py::test_F_SUP_001_b_idle_agents_are_not_mistaken_for_lost` | 继续通过 `OrgSpec.with_supervision` 缩短声明时间；把“idle 不误判”与“超时仍触发失联”分开断言，避免同一用例等待多轮监督周期，必要时用可注入时钟推进。 |

通用原则：优先把前 3 条共享的“安装/建 venv”从用例内 setup 提升为模块或 session 级
只读模板；拆分只按业务阶段拆，不降低断言强度，也不把安装失败路径合并掉。

## 3. 第三轮长稳回归扩轮次与资源峰值

- `tests/e2e/test_rec_stability.py` 的 56 轮长稳/回放闭环扩展到 **64 轮**（128 个任务）：
  保持断线半写 `invalid_recording`、原子替换恢复与 `ForbiddenModel` 确定性回放断言。
- `tests/cli/test_http_api.py` 的 `POST /api/redispatch` 长稳循环与 G-INT 排练链路循环由
  40 轮扩展到 **48 轮**：交替覆盖默认根角色 `pm` 与显式 `to: dev`，校验任务全部
  `succeeded`、指标收口与监督者 `normal`；默认 serve 未启用 tracekit 时 G-INT 用例按
  既有约定显式 skip trace 断言。
- 单用例资源观测（`/usr/bin/time -v`，Linux x86_64，CPython 3.13.18）：

| 用例 | 轮次 | 墙钟耗时 | 最大常驻内存（RSS） | 结果 |
| --- | ---: | ---: | ---: | --- |
| `test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable` | 64 | 0.36s | 44,296 KiB（约 43.3 MiB） | 通过 |
| `test_F_COMM_004_redispatch_long_run_repeated_cycles_stay_consistent` | 48 | 0.44s | 48,492 KiB（约 47.4 MiB） | 通过 |
| `test_F_COMM_004_gint_rehearsal_long_run_stability_and_trace_recovery` | 48 | 0.34s | 39,124 KiB（约 38.2 MiB） | tracekit 关闭时 skip |
| 上述两条 HTTP 用例同进程顺序运行 | 48 | 0.40s | 38,800 KiB（约 37.9 MiB） | 1 passed, 1 skipped |

单用例峰值最高约 47.4 MiB，较 P87 第二轮的 47.3 MiB 基本持平；耗时保持亚秒级，未出现
轮次线性放大或内存泄漏迹象。

## 4. 文档计数与验收索引同步

- `docs/ROADMAP.md` 顶部当前基线由 `826 passed, 6 skipped` 更新为 `828 passed, 6 skipped`，
  并追加 P88 章节（含基线核对、Top-10 建议、第三轮长稳结果）。
- `docs/PLATFORMS.md` 与 `docs/cross-platform.md` 当前基线计数同步为 `828 passed, 6 skipped`。
- `README.md` 验收索引追加本记录入口。
- `README.md` / `CHANGELOG.md` / `docs/USER-GUIDE.md` 已为 `828 passed, 6 skipped`，保持不变；
  历史阶段验收记录保留各自当时计数，不改写历史。

## 5. 最终验证结果（2026-12-19）

- `PYTHONPATH=src python -m pytest -q`：`828 passed, 6 skipped in 210.87s (0:03:30)`
- `ruff check .`：通过
- `ruff format --check .`：通过
- `mypy`：通过（63 source files）
- `python tools/check_trace.py`：功能点 89 个，MVP 覆盖 `51/51`
- `python tools/check_docs.py --verify-count`：通过（834 collected）
- `python tools/check_health.py`：通过

## 6. 边界

本轮只扩展既有长稳循环轮次、补充分析建议并同步文档，不改变任务状态机、调度、HTTP
路由语义、错误码、录制格式、依赖或版本号；最慢用例建议为后续优化输入，本轮不重构
安装流程或测试夹具，也不把绝对耗时作为 CI 硬门槛。
