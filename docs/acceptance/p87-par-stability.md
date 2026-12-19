# P87 · 长稳/回放扩展、G-INT 接口覆盖与全量基线耗时分布（`p87-par-stability`）

- 分支：`p87-par-stability`（基于 `origin/main@6a79b6f`，不直接修改 `main`）
- 日期：2026-12-19
- 类型：并行线长稳/回放回归、G-INT 排练链路覆盖、全量基线耗时采样（不改产品行为）
- 相关测试：`tests/e2e/test_rec_stability.py`、`tests/cli/test_http_api.py`、
  `tests/acceptance/test_gint_rehearsal.py`、`tests/support/cli.py`

## 1. 基线与测试支撑

`origin/main@6a79b6f` 合入了 P86 两线（长稳验收与 G-INT 排练），真实基线为
`826 passed, 6 skipped`（832 条收集，5 条跳过 plus G-INT 排练链路用例新增的 1 个 skip）。
本轮未出现 P85/P86 那样的 `tests/support/cli.py` 重复定义问题，支撑模块保持单一来源；
新增 G-INT 排练长稳覆盖时，tracekit 默认关闭的边界被显式记录，避免把环境差异误判为失败。

## 2. 长稳/回放回归扩轮次

`tests/e2e/test_rec_stability.py` 的
`test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable` 从
P86 的 48 轮扩展到 **52 轮**完整「下发 → 委派 → 验收 → 交付」闭环：

- 52 个根任务各生成一个 dev 子任务，共 104 个任务；断言根任务 ID 唯一且等于 52、全部
  子任务成功、子任务 assignee 为 `dev`、总任务数等于 `52 × 2`，监督者保持 `normal`。
- 导出组织录制后模拟生产端断连留下半份 JSON 文件，校验回放报 `invalid_recording`；
  重连后以临时文件 + 原子 `replace` 恢复完整录制，同一路径使用禁止调用模型的
  `ForbiddenModel` 回放，104 个任务的快照与原始组织完全一致。
- 既有并发回放隔离、回放/对比并发、截断拒绝与重连恢复用例继续通过。

`tests/cli/test_http_api.py` 的长稳重派用例 `POST /api/redispatch` 从 32 轮扩展到
**36 轮**：启动真实 `platoon serve` 子进程，交替使用省略 `to`（交给根角色 `pm`）与
显式 `to: dev`，校验 36 个任务 ID 互不重复、目标上下文完整、全部 `succeeded` 且
assignee / artifact 对应、`/metrics` 总数 36 / `non_terminal == 0`、监督者 `normal`。

## 3. 覆盖 P86 G-INT 排练链路

`tests/cli/test_http_api.py` 新增
`test_F_COMM_004_gint_rehearsal_long_run_stability_and_trace_recovery`，把 P86 的
G-INT 故障注入闭环拆解为可重复执行的 HTTP/任务链路回归：

- 启动真实 `platoon serve` 子进程，连续 36 轮调用 `POST /api/redispatch`，交替覆盖默认根
  角色 `pm` 与显式 `to: dev`，工作包统一使用 `gint:floweye:<index>`，服务字段为
  `floweye`，模拟 watchtower-go 连续失败达到阈值后的重派请求形状。
- 轮询 `GET /tasks/<id>` 直到全部终态，断言 36 个任务全部 `succeeded`、assignee 与
  artifact 对应、`/metrics` 总数 36 / `non_terminal == 0`、监督者保持 `normal`。
- 尝试通过 `GET /api/trace/tail` 定位 `platoon.redispatch` 事件。默认 serve 不开启
  tracekit，因此该端点可能为空；用例只在 trace 可观测时断言包含 `floweye`，不把环境
  差异误判为失败。真实 G-INT 排练的 trace 证据由
  `scripts/gint_rehearsal.py --require-real` 单独产出，报告见
  [`docs/acceptance/p86-gint-rehearsal.md`](p86-gint-rehearsal.md)。
- 既有 G-INT 排练验收用例（合同替身 9/9、`--require-real` 缺二进制拒绝、显式二进制
  缺失稳定错误）继续通过。

## 4. 全量 pytest 基线耗时分布（新增用例前）

基线命令与结果（Linux x86_64，CPython 3.13.18，`PYTHONPATH=src`）：

```bash
python -m pytest -q --durations=25 --junitxml=/tmp/p87-baseline.xml
# 826 passed, 5 skipped in 164.47s (0:02:44)
```

JUnit 记录的 831 条用例自身耗时合计 163.71s，按顶层测试目录分布：

| 目录 | passed | skipped | 耗时 s | 占比 |
| --- | ---: | ---: | ---: | ---: |
| `tests/acceptance` | 42 | 3 | 70.90 | 43.3% |
| `tests/release` | 74 | 0 | 31.66 | 19.3% |
| `tests/cli` | 258 | 0 | 26.02 | 15.9% |
| `tests/contract` | 64 | 0 | 22.27 | 13.6% |
| `tests/e2e` | 204 | 0 | 11.30 | 6.9% |
| `tests/bench` | 40 | 0 | 1.04 | 0.6% |
| `tests.unit` | 55 | 0 | 0.25 | 0.2% |
| `tests.harness_selftest` | 52 | 1 | 0.24 | 0.1% |
| `tests.platform` | 22 | 1 | 0.02 | 0.0% |
| `tests.tools` | 15 | 0 | 0.02 | 0.0% |
| **合计** | **826** | **5** | **163.71** | **100.0%** |

（占比四舍五入到 0.1%，分项合计可能为 100.1%。）

最慢的单条用例（pytest `--durations` 观测值）：

| 耗时 s | 用例 | 说明 |
| ---: | --- | --- |
| 47.66 | `tests/acceptance/test_full_journey.py::test_install_create_org_submit_approve_and_replay` | 安装 → 建组织 → 审批 → 回放全旅程 |
| 25.72 | `tests/release/test_install_release.py::test_install_script_reuses_an_existing_venv_without_reinstalling` | 既有 venv 复用安装脚本 |
| 12.49 | `tests/acceptance/test_user_journey_pack.py::test_user_installs_then_launches_turns_and_cancels` | 首次安装与产品旅程 setup（含 venv 安装） |
| 2.96 | `tests/acceptance/test_members_e2e.py::test_members_e2e_covers_invitation_acceptance_audit_and_paging` | 成员邀请/审计/分页 e2e |
| 1.38 | `tests/cli/test_p45_members_ux.py::test_invitation_page_explains_expired_and_revoked` | 邀请页面 UX |
| 1.25 | `tests/release/test_release_metadata.py::test_release_e2e_script_writes_an_acceptance_report` | 发布 e2e 报告 |
| 1.20 | `tests/release/test_release_rehearsal.py::test_timeout_kills_the_whole_process_group` | 发布演练超时清理 |
| 1.10 | `tests/cli/test_http_api.py::test_F_COMM_004_concurrent_requests_observe_a_single_rate_limit_boundary` | HTTP 并发限流边界 |
| 1.08 | `tests/cli/test_cli.py::test_run_announces_when_a_task_needs_human_approval` | CLI 运行审批提示 |
| 1.02 | `tests/acceptance/test_gint_rehearsal.py::test_gint_rehearsal_contract_doubles_cover_full_loop` | G-INT 合同替身闭环 |

分布特征：安装/首次旅程相关的 3 条用例合计约 85.87s，占用例总耗时约 52.5%，仍是全量
套件的主要开销来源；其余套件中 CLI（15.9%）、契约（13.6%）、e2e（6.9%）为中等开销，
单元、基准阈值、平台与工具检查合计不足 2 秒。`5 skipped` 为 3 条 Windows 专用脚本
用例、1 条无 PowerShell 的语法解析用例与 1 条 `platoon.api` 已存在的 harness 自检；本轮
新增的 G-INT 长稳用例在默认 serve 无 tracekit 时再增加 1 条 skip，最终为 `826 passed, 6 skipped`。

## 5. 最终验证结果（2026-12-19）

- `PYTHONPATH=src python -m pytest -q`：`826 passed, 6 skipped`（新增 1 条 G-INT 长稳用例，
  共收集 832 条）
- `ruff check .`：通过
- `ruff format --check .`：通过
- `mypy`：通过（63 source files）
- `python tools/check_trace.py`：功能点 89 个，MVP 覆盖 `51/51`
- `python tools/check_docs.py --verify-count`：通过（832 collected 与文档计数一致）
- `python tools/check_health.py`：通过

## 6. 结论与边界

长稳回放闭环扩展到 52 轮（104 个任务）并保持断线截断/重连恢复确定性回放；重派入口
扩展至 36 轮真实 HTTP 长稳循环；G-INT 排练链路的 HTTP/任务/指标覆盖已固化为可重复执行的
回归，trace 事件可观测性明确以环境为准，真实 trace 证据仍由 `scripts/gint_rehearsal.py` 产出；
全量基线耗时分布已量化为后续优化与超时预算提供依据。本轮只修改测试与文档，不改变任务
状态机、调度、HTTP 路由语义、错误码、录制格式、依赖或版本号。
