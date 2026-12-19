# P85 · 长稳/回放扩展与全量基线耗时分布验收记录（`p85-par-stability`）

- 分支：`p85-par-stability`（基于 `origin/main@aebb40d`，不直接修改 `main`）
- 日期：2026-12-19
- 类型：并行线长稳/回放回归、P84 新接口覆盖、全量基线耗时采样（不改产品行为）
- 相关测试：`tests/e2e/test_rec_stability.py`、`tests/cli/test_http_api.py`、`tests/support/cli.py`

## 1. 合并基线修复

`origin/main@aebb40d`（P84 I3/I4 重派入口 squash merge）再次丢失了
`tests/support/cli.py` 中的 `process_env` / `cli_env` / `run_cli` 定义，而
`tests/support/__init__.py` 与多个测试模块仍从 `tests.support` 导入这些名字，导致
全量收集阶段出现 20 个 `ImportError` collection error，无法直接运行基线。本轮按
已有公开契约恢复这三个辅助函数（`process_env` / `cli_env` 复用 `src_env`，`run_cli`
支持 `cwd`、`timeout`、`input_text` 与 `env_extra`），并让 `project_version(root=...)`
真正读取传入 `root` 下的 `pyproject.toml`。测试断言语义未修改，产品代码未修改。

## 2. 长稳/回放回归扩轮次

`tests/e2e/test_rec_stability.py` 的
`test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable` 从
24 轮扩展到 **40 轮**完整「下发 → 委派 → 验收 → 交付」闭环：

- 40 个根任务各生成一个 dev 子任务，共 80 个任务；断言任务 ID 唯一、全部子任务成功、
  子任务 assignee 为 `dev`、总任务数等于 `40 × 2`，监督者保持 `normal`。
- 导出组织录制后模拟生产端断连留下半份 JSON 文件，校验回放报 `invalid_recording`；
  重连后以临时文件 + 原子 `replace` 恢复完整录制，同一路径使用禁止调用模型的
  `ForbiddenModel` 回放，80 个任务的快照与原始组织完全一致。
- 既有并发回放隔离、回放/对比并发、截断拒绝与重连恢复用例继续通过。

## 3. 覆盖 P84 新接口 `POST /api/redispatch`

`tests/cli/test_http_api.py` 新增
`test_F_COMM_004_redispatch_long_run_repeated_cycles_stay_consistent`：
启动真实 `platoon serve` 子进程，生成 24 轮重派请求，交替覆盖省略 `to` 交给根角色
`pm` 与显式 `to: dev` 两种路径：

- 每轮均返回 `202`，校验 `ok` / `redispatched`、规范化后的 `work_package` / `reason` /
  `service` / `detail` / `to`、任务 ID 与快照一致；24 个任务 ID 互不重复。
- 每轮生成的任务目标包含工作包、原因、服务与详情上下文；轮询 `GET /tasks/<id>` 直到
  全部终态，断言 24 个任务全部 `succeeded`、assignee 与目标角色一致、交付 artifact 符合
  对应角色脚本。
- 最终 `GET /metrics` 断言任务总数 24、`non_terminal == 0`、终态成功 24，监督者保持
  `normal`，验证重派在长稳循环下可稳定收口。

## 4. 全量 pytest 基线耗时分布（修复支撑后、新增用例前）

基线命令与结果（Linux x86_64，CPython 3.13.18，`PYTHONPATH=src`）：

```bash
python -m pytest -q --durations=25 --junitxml=/tmp/p85-baseline.xml
# 818 passed, 5 skipped in 171.76s (0:02:51)
```

JUnit 记录的 823 条用例自身耗时合计 170.39s，按顶层测试目录分布：

| 目录 | passed | skipped | 耗时 s | 占比 |
| --- | ---: | ---: | ---: | ---: |
| `tests/acceptance` | 39 | 3 | 75.30 | 44.2% |
| `tests/release` | 71 | 0 | 35.90 | 21.1% |
| `tests/cli` | 257 | 0 | 24.14 | 14.2% |
| `tests/contract` | 64 | 0 | 22.19 | 13.0% |
| `tests/e2e` | 204 | 0 | 11.27 | 6.6% |
| `tests/bench` | 40 | 0 | 1.05 | 0.6% |
| `tests/unit` | 55 | 0 | 0.29 | 0.2% |
| `tests/harness_selftest` | 51 | 1 | 0.20 | 0.1% |
| `tests/tools` | 15 | 0 | 0.03 | 0.0% |
| `tests/platform` | 22 | 1 | 0.02 | 0.0% |
| **合计** | **818** | **5** | **170.39** | **100%** |

最慢的单条用例（8 条，括号内为 pytest `--durations` 观测值）：

| 耗时 s | 用例 | 说明 |
| ---: | --- | --- |
| 39.39 | `tests/acceptance/test_user_journey_pack.py::test_user_installs_then_launches_turns_and_cancels` | 安装 venv 与首次产品旅程（setup 含安装） |
| 30.79 | `tests/release/test_install_release.py::test_install_script_reuses_an_existing_venv_without_reinstalling` | 既有 venv 复用安装脚本 |
| 26.73 | `tests/acceptance/test_full_journey.py::test_install_create_org_submit_approve_and_replay` | 安装 → 建组织 → 审批 → 回放全旅程 |
| 2.81 | `tests/acceptance/test_members_e2e.py::test_members_e2e_covers_invitation_acceptance_audit_and_paging` | 成员邀请/审计/分页 e2e |
| 1.27 | `tests/cli/test_p45_members_ux.py::test_invitation_page_explains_expired_and_revoked` | 邀请页面 UX |
| 1.20 | `tests/release/test_release_rehearsal.py::test_timeout_kills_the_whole_process_group` | 发布演练超时清理 |
| 1.14 | `tests/release/test_release_metadata.py::test_release_e2e_script_writes_an_acceptance_report` | 发布 e2e 报告 |
| 1.09 | `tests/cli/test_cli.py::test_run_announces_when_a_task_needs_human_approval` | CLI 运行审批提示 |

分布特征：安装/首次旅程相关的 3 条用例合计约 97s，占总耗时约 57%，是全量套件的
主要耗时来源；其余套件中 CLI（14.2%）、契约（13.0%）、e2e（6.6%）为中等开销，单元、
基准阈值、平台与工具检查合计不足 2秒。`5 skipped` 为 3 条 Windows 专用脚本用例、
1 条无 PowerShell 的语法解析用例与 1 条 `platoon.api` 已存在的 harness 自检。

## 5. 最终验证结果（2026-12-19）

- `PYTHONPATH=src python -m pytest -q`：`819 passed, 5 skipped`（新增 1 条重派长稳用例）
- `ruff check .`：通过
- `ruff format --check .`：通过
- `mypy`：通过（63 source files）
- `python tools/check_trace.py`：功能点 89 个，MVP 覆盖 `51/51`
- `python tools/check_docs.py --verify-count`：通过（824 collected 与文档计数一致）
- `python tools/check_health.py`：通过

## 6. 结论与边界

长稳回放闭环扩展到 40 轮并保持断线截断/重连恢复确定性回放；P84 的
`POST /api/redispatch` 在 24 轮真实 HTTP 重派长稳循环中全部生成并收口任务；全量基线
耗时分布已量化为后续优化与超时预算提供依据。本轮只修改测试与文档，不改变任务状态机、
调度、HTTP 路由语义、错误码、录制格式、依赖或版本号。
