# P86 · 长稳/回放扩展、P85 新接口覆盖与全量基线耗时分布（`p86-par-stability`）

- 分支：`p86-par-stability`（基于 `origin/main@b4ca640`，不直接修改 `main`）
- 日期：2026-12-19
- 类型：并行线长稳/回放回归、P85 新接口覆盖、全量基线耗时采样（不改产品行为）
- 相关测试：`tests/e2e/test_rec_stability.py`、`tests/cli/test_http_api.py`、
  `tests/release/test_install_release.py`、`tests/support/cli.py`

## 1. 合并后的测试支撑整理与真实基线

`origin/main@b4ca640` 同时合入了两条 P85 分支（`p85-par-stability` 与
`p85-install-venv`），二者都在各自基线修复过 `tests/support/cli.py`，合并后出现：

- `process_env`、`cli_env`、`run_cli` 三个函数各重复定义两次，`ruff check .` 报 3 个
  `F811`。
- 两条分支各自新增测试后文档仍沿用单分支的 `820 passed, 5 skipped`；支撑整理后实际
  收集 826 条用例，其中 5 条跳过，真实基线为 `821 passed, 5 skipped`。

本轮将 `tests/support/cli.py` 收敛为单一来源：保留一份 `process_env` / `cli_env` /
`run_cli`（复用 `src_env` / `env_with_pythonpath`，`run_cli` 支持 `cwd`、`input_text`、
`timeout`、`env_extra`），并保持 `free_port` 与 `project_version(root=...)` 行为不变。
测试断言语义与产品代码均未修改。

## 2. 长稳/回放回归扩轮次

`tests/e2e/test_rec_stability.py` 的
`test_F_REC_002_w_long_run_repeated_task_cycles_stay_consistent_and_replayable` 从
P85 的 40 轮扩展到 **48 轮**完整「下发 → 委派 → 验收 → 交付」闭环：

- 48 个根任务各生成一个 dev 子任务，共 96 个任务；断言根任务 ID 唯一且等于 48、全部
  子任务成功、子任务 assignee 为 `dev`、总任务数等于 `48 × 2`，监督者保持 `normal`。
- 导出组织录制后模拟生产端断连留下半份 JSON 文件，校验回放报 `invalid_recording`；
  重连后以临时文件 + 原子 `replace` 恢复完整录制，同一路径使用禁止调用模型的
  `ForbiddenModel` 回放，96 个任务的快照与原始组织完全一致。
- 既有并发回放隔离、回放/对比并发、截断拒绝与重连恢复用例继续通过。

`tests/cli/test_http_api.py` 的长稳重派用例 `POST /api/redispatch` 从 24 轮扩展到
**32 轮**：启动真实 `platoon serve` 子进程，交替使用省略 `to`（交给根角色 `pm`）与
显式 `to: dev`，校验 32 个任务 ID 互不重复、目标上下文完整、全部 `succeeded` 且
assignee / artifact 对应、`/metrics` 总数 32 / `non_terminal == 0`、监督者 `normal`。

## 3. 覆盖 P85 新接口（安装前置探测与 venv fail-fast）

`tests/release/test_install_release.py` 新增
`test_install_script_venv_preflight_long_run_fail_fast_is_consistent`，针对 P85 的
`install.sh` 新行为做 12 轮重复回归，轮换覆盖三条公开失败路径：

1. 缺少 `venv` 模块：探测阶段直接退出，不调用 `python -m venv`；
2. `venv` 前置探测通过但 `python -m venv` 命令失败；
3. 缺少 `ensurepip`：先输出「没有 ensurepip / `--without-pip` / `bootstrap_pip.sh`」提示，
   随后创建 venv 失败时仍按统一错误提示中止。

每轮均断言退出码非 0、目标 venv 目录未创建（无半成品）、stderr 含
「无法创建 Python 虚拟环境」与「修复后重试 ./install.sh」、不出现 `Traceback` 或
「请检查网络」误导提示。三条已有 P85 回归（缺 venv、命令失败、复用检查）继续通过。

## 4. 全量 pytest 基线耗时分布（恢复支撑后、新增用例前）

基线命令与结果（Linux x86_64，CPython 3.13.18，`PYTHONPATH=src`）：

```bash
python -m pytest -q --durations=25 --junitxml=/tmp/p86-baseline.xml
# 821 passed, 5 skipped in 166.21s (0:02:46)
```

JUnit 记录的 826 条用例自身耗时合计 164.75s，按顶层测试目录分布：

| 目录 | passed | skipped | 耗时 s | 占比 |
| --- | ---: | ---: | ---: | ---: |
| `tests/acceptance` | 39 | 3 | 60.15 | 36.5% |
| `tests/release` | 73 | 0 | 35.67 | 21.7% |
| `tests/cli` | 258 | 0 | 30.27 | 18.4% |
| `tests/contract` | 64 | 0 | 22.22 | 13.5% |
| `tests/e2e` | 204 | 0 | 13.83 | 8.4% |
| `tests/bench` | 40 | 0 | 1.16 | 0.7% |
| `tests/harness_selftest` | 51 | 1 | 1.09 | 0.7% |
| `tests/unit` | 55 | 0 | 0.26 | 0.2% |
| `tests/tools` | 15 | 0 | 0.06 | 0.0% |
| `tests/platform` | 22 | 1 | 0.03 | 0.0% |
| **合计** | **821** | **5** | **164.75** | **100%** |

（占比四舍五入到 0.1%，分项合计可能为 100.1%。）

最慢的单条用例（pytest `--durations` 观测值）：

| 耗时 s | 用例 | 说明 |
| ---: | --- | --- |
| 29.69 | `tests/release/test_install_release.py::test_install_script_reuses_an_existing_venv_without_reinstalling` | 既有 venv 复用安装脚本 |
| 25.65 | `tests/acceptance/test_full_journey.py::test_install_create_org_submit_approve_and_replay` | 安装 → 建组织 → 审批 → 回放全旅程 |
| 23.76 | `tests/acceptance/test_user_journey_pack.py::test_user_installs_then_launches_turns_and_cancels` | 首次安装与产品旅程 setup（含 venv 安装） |
| 3.08 | `tests/acceptance/test_members_e2e.py::test_members_e2e_covers_invitation_acceptance_audit_and_paging` | 成员邀请/审计/分页 e2e |
| 1.41 | `tests/release/test_release_metadata.py::test_release_e2e_script_writes_an_acceptance_report` | 发布 e2e 报告 |
| 1.29 | `tests/cli/test_p45_members_ux.py::test_invitation_page_explains_expired_and_revoked` | 邀请页面 UX |
| 1.28 | `tests/acceptance/test_e2e_release.py::test_e2e_release_covers_replay_boundaries` | 发布回放边界 e2e |
| 1.20 | `tests/release/test_release_rehearsal.py::test_timeout_kills_the_whole_process_group` | 发布演练超时清理 |
| 1.08 | `tests/cli/test_cli.py::test_run_announces_when_a_task_needs_human_approval` | CLI 运行审批提示 |
| 1.07 | `tests/cli/test_cli_usage_examples.py::test_member_examples_execute_in_sequence` | CLI 成员示例顺序执行 |

分布特征：安装/首次旅程相关的 3 条用例合计约 79.1s，占用例总耗时约 48%，仍是全量
套件的主要开销来源；其余套件中 CLI（18.4%）、契约（13.5%）、e2e（8.4%）为中等开销，
单元、基准阈值、平台与工具检查合计不足 2 秒。`5 skipped` 为 3 条 Windows 专用脚本
用例、1 条无 PowerShell 的语法解析用例与 1 条 `platoon.api` 已存在的 harness 自检。

## 5. 最终验证结果（2026-12-19）

- `PYTHONPATH=src python -m pytest -q`：`822 passed, 5 skipped`（新增 1 条安装器长稳用例，
  共收集 827 条）
- `ruff check .`：通过
- `ruff format --check .`：通过
- `mypy`：通过（63 source files）
- `python tools/check_trace.py`：功能点 89 个，MVP 覆盖 `51/51`
- `python tools/check_docs.py --verify-count`：通过（827 collected 与文档计数一致）
- `python tools/check_health.py`：通过

## 6. 结论与边界

长稳回放闭环扩展到 48 轮（96 个任务）并保持断线截断/重连恢复确定性回放；重派入口
扩展至 32 轮真实 HTTP 长稳循环；P85 新增的 venv/ensurepip 前置探测与 fail-fast 行为在
12 轮多路径重复回归下保持稳定且无半成品目录残留；全量基线耗时分布已量化为后续优化
与超时预算提供依据。本轮只修改测试与文档，不改变任务状态机、调度、HTTP 路由语义、
安装策略、错误码、录制格式、依赖或版本号。
