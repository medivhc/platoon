# W-53 验收清单：CLI 功能点与命令契约

本清单验收 issue #23（W-53 CLI：先补功能点再实现）在分支 `w53-cli` 上的交付。

- 分支：`w53-cli`
- 基线：`origin/main@bed81a9`
- 验收日期：2026-12-12
- 环境：Linux x86_64、Python 3.13.7、20 核；`pyyaml 6.x`
- 结论：CLI 的对外行为已写入 `FEATURES.md` 第 15 节（F-CLI-001 ～ F-CLI-009），并补齐
  `docs/specs/cli-scenarios.md` 与自动化用例；实现保持 `platoon.api` 的薄封装，只补了
  `platoon validate --json` 这一输出格式，不引入新的组织行为。

## 1. 功能点清单

| ID | 功能点 | 实现 | 自动化用例 |
| --- | --- | --- | --- |
| F-CLI-001 | 校验组织声明（含 `--json`） | `platoon validate` | `tests/cli/test_cli.py`、`test_cli_features.py::test_validate_json_outputs_the_same_summary` |
| F-CLI-002 | 启动组织与交互式 shell | `platoon run` | `test_run_reads_commands_from_stdin`、`test_shell_stop_exits_cleanly`、`test_run_rejects_non_scripted_roles_without_a_provider` |
| F-CLI-003 | 下发目标并等待结果 | `run --submit/--wait/--wait-state` | `test_run_submits_a_task_and_queries_the_result`、`test_run_wait_timeout_exits_3_and_still_exports` |
| F-CLI-004 | 查询组织、任务与监督状态 | shell 查询命令 | `test_shell_queries_emit_machine_readable_state` |
| F-CLI-005 | 人工接管、取消与发布 | shell 人工操作命令 | `test_shell_human_actions_delegate_to_the_api`、`test_shell_reports_a_rejected_action_without_exiting` |
| F-CLI-006 | 导出与读取录制 | `--export`、`export`、`recording` | `test_run_interrupt_exports_recording_and_exits_130`、`test_shell_exports_and_reads_a_recording` |
| F-CLI-007 | 确定性回放 | `platoon replay` | `test_replay_command_reproduces_an_exported_run` 等 4 个用例 |
| F-CLI-008 | 回放对比 | `platoon compare` | `test_compare_command_reports_no_differences` 等 3 个用例 |
| F-CLI-009 | 稳定输出与退出码 | 错误码/退出码 | `test_missing_recording_is_a_local_io_error`、`test_invalid_script_is_a_local_error` 等 |

## 2. 本次变更

| 文件 | 变更 |
| --- | --- |
| `FEATURES.md` | 新增第 15 节“命令行（CLI）”，定义 F-CLI-001 ～ F-CLI-009 |
| `docs/specs/cli-scenarios.md` | 为 9 个 CLI 功能点补 Given / When / Then 场景 |
| `src/platoon/cli.py` | `validate` 增加 `--json`，输出与人类可读摘要一致 |
| `tests/cli/test_cli.py` | 给既有 CLI 用例补 `F-CLI-*` 功能点标记 |
| `tests/cli/test_cli_features.py` | 新增 shell 查询/人工操作/导出读取、超时、退出码与 `validate --json` 用例 |
| `README.md`、`docs/USER-GUIDE.md` | 同步功能点数量、CLI 契约与预期测试输出 |
| `docs/RELEASE.md`、`docs/coordinator/*` | 同步 `MVP 44/44` 与 W-53 处理记录 |
| `docs/acceptance/p3-cli.md`、`docs/specs/mvp-scenarios.md` | 指向 W-53 的功能点与场景 |
| `CHANGELOG.md` | 增加 Unreleased 条目 |

## 3. 质量门槛

| 门槛 | 命令 | 结果 |
| --- | --- | --- |
| 全量测试 | `PLATOON_PENDING=xfail pytest tests/ -q` | `175 passed, 1 skipped` |
| CLI 测试 | `pytest tests/cli -q` | `30 passed` |
| Lint | `ruff check .` | `All checks passed!` |
| 格式 | `ruff format --check .` | `141 files already formatted` |
| 类型 | `mypy` | `Success: no issues found in 36 source files` |
| 可追溯性 | `python tools/check_trace.py` | `功能点 78 个，其中 MVP 44 个；已有测试覆盖的 MVP：44/44` |
| 版本一致 | `python tools/check_version.py` | `version: 1.0.0` |
| 构建 | `python -m build` | sdist + wheel 成功 |
| 安装后 smoke（源码模式） | `python scripts/smoke_e2e.py --source --json` | `ok: true`，`init → turn → task → replay` 4/4 |
| Shell 语法 | `bash -n install.sh scripts/*.sh` | 通过 |

## 4. CLI 端到端证据

在一份 `pm` + `dev` 的 scripted 组织上执行：

```bash
platoon validate org.yaml --json
# 退出码 0；org=w53-demo；roles=[pm, dev]

platoon run org.yaml --script turns.yaml --record-dir recordings \
  --submit "交付登录功能" --acceptance "可以登录" --to pm \
  --wait 5 --export run.json --json
# 退出码 0；t1=succeeded；children=[t2]；result={"artifact": "release-1"}

platoon replay run.json --json
# 退出码 0；org=w53-demo；verified=true；model_calls=5；t1/t2=succeeded

platoon compare run.json --json
# 退出码 0；changed=false；differences=[]；human_actions={recorded:1, applied:1}
```

shell 内人工操作与查询：

```text
submit --to pm --acceptance 可以登录 交付登录功能   # 返回 task=t1，state=running
tasks / task t1                                     # 返回 t1 快照
cancel t1                                           # {"cancelled": "t1"}
publish org/eng hello                               # {"published": "org/eng"}
budget pm / usage pm                                # 返回预算与用量明细
export shell.json                                   # stderr: recording: .../shell.json
recording shell.json                                # 返回录制摘要，version=1
quit                                                # 退出码 0
```

## 5. 错误路径与退出码

| 情况 | 命令 | 期望 | 实际 |
| --- | --- | --- | --- |
| 等待超时 | `run ... --wait 0.05 --wait-state succeeded --export timeout.json` | 退出码 3，stderr `timeout:`，仍导出录制 | 通过 |
| 录制不存在 | `replay missing.json` | 退出码 1，`cli_error`，无 traceback | 通过 |
| 回合脚本非法 | `run ... --script bad-script.yaml` | 退出码 1，`cli_error`，指出非法回合 | 通过 |
| 组织声明非法 | `validate bad.yaml` | 退出码 2，`invalid_org_spec` | 通过 |
| 录制非法 | `replay broken.json` | 退出码 2，`invalid_recording` | 通过 |
| 回放分叉 | `replay tampered.json` | 退出码 2，`replay_diverged` | 通过 |
| 人工中断 | `run ... --export run.json` 后 `Ctrl-C` | 退出码 130，先导出录制 | 通过 |

退出码契约：`0` 成功、`1` 本地/IO 错误、`2` 契约错误、`3` 等待超时、`130` 人工中断。

## 6. 文档与流程收口

- [x] `FEATURES.md` 第 15 节新增 F-CLI-001 ～ F-CLI-009
- [x] `docs/specs/cli-scenarios.md` 覆盖 9 个功能点的行为场景
- [x] `README.md`、`docs/USER-GUIDE.md` 同步 `MVP 44` 与 `MVP 44/44`
- [x] `docs/RELEASE.md`、`docs/coordinator/README.md` 的发布检查同步 `MVP 44/44`
- [x] `docs/coordinator/06-playbook.md` P-40 记录 W-53 处理结果
- [x] `docs/coordinator/01-background.md`、`03-backlog.md` 更新 CLI 功能点状态
- [x] `docs/acceptance/p3-cli.md` 指向本清单
- [x] `CHANGELOG.md` 增加 Unreleased 条目
- [x] 新增用例全绿，既有用例无回归

## 7. 待负责人确认

issue #23 的完成标准包含“CLI 功能点经负责人确认”。本分支已按 `FEATURES.md` → 场景 → 用例的
顺序补齐，但功能点范围（9 个 [MVP]）仍需负责人在评审时确认；确认后即可合入 `main`。
