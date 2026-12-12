# 阶段二验收清单：完成产品闭环

本清单验收阶段二（issue #39）的成果：CLI 回放、录制回放端到端、运行期错误恢复与文档收口。
阶段二已合入 `main`；`w16-replay-err`（基线 `main@a8ac696`）补强发布/停止回放与损坏录制校验。
后续阶段三的回放对比见 [`stage3-replay-compare.md`](stage3-replay-compare.md)。

> 2026-12-12 已在 `main@a2ec974` 复验通过，当前证据见第 7 节；第 1 节保留阶段二合入时的历史快照。
> P14 在 `main@330e812` 上补强录制读取错误恢复（版本/必需列表/元素字段/修复后回放），
> 证据见 [`p14-p3-loop.md`](p14-p3-loop.md)。P17 之后又在 `main@fff73af` 上补了已安装 CLI
> 的真实用户旅程验收，见第 8 节。
>
> 验收环境：Linux x86_64、Python 3.13.7、20 核；`pyyaml 6.x`。
> 所有命令在仓库根目录执行；未安装时用 `PYTHONPATH=src python -m platoon`。

## 1. 门槛结果（阶段二合入时快照）

| 门槛 | 命令 | 结果 |
| --- | --- | --- |
| 测试 | `pytest -q` | `117 passed, 1 skipped` |
| 测试（CI 模式） | `PLATOON_PENDING=xfail pytest -q` | `117 passed, 1 skipped`，无 xfailed |
| Lint | `ruff check .` | `All checks passed!` |
| 格式 | `ruff format --check .` | `84 files already formatted` |
| 类型 | `mypy` | `Success: no issues found in 31 source files` |
| 可追溯性 | `python tools/check_trace.py` | `MVP 32/32` |

## 2. CLI 产品闭环

用 `examples` 中的最小组织与脚本回合执行：

```bash
platoon run org.yaml --script script.yaml --record-dir recordings \
  --submit "交付登录功能" --acceptance "可以登录" --to pm \
  --wait 5 --export run.json --json
# 退出码 0，任务 t1 succeeded，stderr 输出 recording: run.json

platoon replay run.json --json
# 退出码 0；verified: true；model_calls: 5；t1/t2 均为 succeeded
```

实际输出摘要：

```json
{
  "recording": "run.json",
  "org": "cli-demo",
  "verified": true,
  "model_calls": 5,
  "tasks": {
    "t1": {"id": "t1", "state": "succeeded", "result": {"artifact": "release-1"}},
    "t2": {"id": "t2", "state": "succeeded", "result": {"artifact": "login.py"}}
  }
}
```

回放使用 `_ReplayGuard` 作为传入模型；若回放误调用模型会立即失败。e2e 用例同时断言传入的
`ScriptedModel.calls == []`。

## 3. 功能验收项

| # | 验收项 | 命令 / 用例 | 期望 | 实际 |
| --- | --- | --- | --- | --- |
| 1 | CLI 回放入口 | `platoon --help` | 列出 `replay` | 通过 |
| 2 | 运行→导出→回放 | `tests/cli/test_cli.py::test_replay_command_reproduces_an_exported_run` | 退出码 0，`verified: true`，最终状态一致 | 通过 |
| 3 | 损坏录制 | `tests/cli/test_cli.py::test_replay_command_reports_an_invalid_recording` | 退出码 2，`invalid_recording` | 通过 |
| 4 | 启动前参数校验 | `test_run_validates_submit_arguments_before_launch` | 不创建录制目录 | 通过 |
| 5 | 人工中断 | `test_run_interrupt_exports_recording_and_exits_130` | 导出录制、停止组织、退出码 130 | 通过 |
| 6 | 取消位置回放 | `tests/e2e/test_rec.py::test_F_REC_002_c_replay_reproduces_a_cancelled_run` | 状态与 `after_seq` 均一致 | 通过 |
| 7 | 人工接管位置回放 | `test_F_REC_002_d_replay_reproduces_a_human_takeover` | 状态与 `after_seq` 均一致 | 通过 |
| 8 | 缺少组织声明 | `test_F_REC_002_e_replay_rejects_a_recording_without_an_org` | `invalid_recording` | 通过 |
| 9 | 回放分叉定位 | `test_F_REC_002_f_replay_reports_the_first_divergence` | `replay_diverged`，原因含 `task_events` | 通过 |
| 10 | 运行期模型故障 | `test_F_AGENT_001_c_runtime_model_failure_fails_the_task_and_keeps_the_org_alive` | 任务 `model_unavailable` 失败、pm 收通知、组织仍可用 | 通过 |
| 11 | 回放不调用模型 | `test_F_REC_002_b_replay_never_calls_the_model` | 传入模型 `calls == []` | 通过 |
| 12 | 发布位置回放 | `test_F_REC_002_h_replay_reproduces_a_publish` | 消息投递与 `after_seq` 均一致 | 通过 |
| 13 | 停止位置回放 | `test_F_REC_002_i_replay_reproduces_a_human_stop` | 任务取消、agent 退出与 `after_seq` 均一致 | 通过 |
| 14 | 损坏的人类操作 | `test_F_REC_002_j_replay_rejects_a_malformed_human_action` | `invalid_recording`，指出字段 | 通过 |
| 15 | 未知任务状态 | `test_F_REC_002_k_replay_rejects_an_unknown_task_state` | `invalid_recording`，指出状态 | 通过 |
| 16 | 操作越过录制终点 | `test_F_REC_002_l_replay_reports_a_human_action_beyond_the_recording` | 立即 `replay_diverged`，指出 `after_seq` | 通过 |
| 17 | CLI 分叉录制 | `tests/cli/test_cli.py::test_replay_command_reports_a_diverged_recording` | 退出码 2，`replay_diverged`，指出 `task_events` | 通过 |
| 18 | CLI 损坏人类操作 | `tests/cli/test_cli.py::test_replay_command_reports_a_malformed_human_action` | 退出码 2，`invalid_recording`，无 traceback | 通过 |

## 4. 实现要点

- `src/platoon/org.py`：真实运行与回放共用输入序号；调度 tick 在 `after_seq` 边界注入人类操作。
- `src/platoon/replay.py`：同步回放，结束后校验模型调用消耗、任务状态事件序列和人类操作位置；
  不一致抛 `replay_diverged`。
- `src/platoon/recorder.py`：读取录制时校验版本、列表、元素字段、人类操作的必需字段与动作词表，
  以及任务状态词表；非法录制抛 `invalid_recording`，不进入回放。
- `src/platoon/agent.py`：运行期 `complete()` 异常使当前任务以 `model_unavailable` 失败，调度继续。
- `src/platoon/cli.py`：新增 `replay` 子命令；`run` 在启动前校验参数；`Ctrl-C` 导出录制并返回 130。

## 5. 不在阶段二范围

- 回放中的工作区/工具外部副作用重放（Q-08 仍开放）；工作区回放仍只承诺纯组织行为。
- V2 的回放对比（F-REC-003）、真实云模型适配器、Zenoh 通信层。

## 6. 结论

阶段二的用户闭环已可复现：一条命令运行并导出录制，另一条命令无需模型即可确定性回放并校验；
回放覆盖提交、取消、人工接管、发布与停止位置，损坏/分叉录制有明确错误；运行期模型故障不再拖垮组织。

## 7. main 复验（P3-阶段二派工，2026-12-12）

派工要求从最新 `main` 新建 `p3-phase2` 完成 issue #39。审计确认阶段二已由 PR #40
（`p3-product-loop`）合入，并由 `w16-replay-err` 补强发布/停止回放与录制校验；本分支不重复
实现已有代码，只按验收标准逐项复验并补齐当前证据。

- 分支：`p3-phase2`，基线：`main@a2ec974`
- 结论：issue #39 的 P3-A ～ P3-D 均已在 `main` 落地，无代码缺口，无需重复实现

| 工作包 | 复验证据 | 结果 |
| --- | --- | --- |
| P3-A CLI 回放闭环 | `platoon replay --help` 列出 `--task` / `--json`；CLI 用例覆盖 run→export→replay 与 `--task` 过滤；`./scripts/demo.sh` 运行后立即回放，`verified: true`、`model_calls: 10` | 通过 |
| P3-B 回放保真与一致性 | `tests/e2e/test_rec.py` 的 12 个 `F-REC-002` 用例覆盖提交、取消、接管、发布、停止、分叉定位与损坏录制 | 通过 |
| P3-C 运行期错误恢复 | `tests/e2e/test_agent.py` 覆盖运行期模型故障后任务 `model_unavailable`、通知发起方、组织继续可用；CLI 用例覆盖启动前参数校验与 Ctrl-C 退出 130 | 通过 |
| P3-D 文档与验收收口 | `FEATURES.md` 的 `F-REC-002`、`docs/specs/stage2-scenarios.md`、`docs/USER-GUIDE.md`、`docs/DESIGN.md`、`README.md` 均已随阶段二更新 | 通过 |

当前 `main@a2ec974` 上的门槛结果：

| 门槛 | 命令 | 结果 |
| --- | --- | --- |
| 测试（Python 3.11 / 3.12 / 3.13） | `PLATOON_PENDING=xfail pytest tests/ -q` | `130 passed, 1 skipped` |
| P3 相关用例 | `pytest tests/e2e/test_rec.py tests/e2e/test_agent.py tests/cli/test_cli.py -q` | `51 passed` |
| Lint | `ruff check .` | `All checks passed!` |
| 格式 | `ruff format --check .` | `95 files already formatted` |
| 类型 | `mypy` | `Success: no issues found in 32 source files` |
| 可追溯性 | `python tools/check_trace.py` | `MVP 32/32` |
| 构建 | `uv build` | sdist + wheel 成功 |

## 8. 剩余项复验：已安装 CLI 的闭环与错误恢复（2026-12-12）

p17 合入后，issue #39 的实现与功能点用例均已在 `main` 上；本轮补的是“用户拿到安装包后”的
端到端验收，避免只用源码树或内部 API 证明闭环。

- 分支：`p3-loop-e2e`
- 基线：`main@fff73af`（含 p16 / p17）
- 新增用例：`tests/acceptance/test_user_journey_pack.py`
- 结论：无需修改 `src/`；新增 4 条已安装 CLI 旅程全部通过，CLI 回放、录制回放与错误恢复路径
  已由真实子进程覆盖。

| # | 验收项 | 用例 | 期望 | 实际 |
| --- | --- | --- | --- | --- |
| 1 | CLI 运行 → 导出 → 回放 | `test_cli_run_export_replay_journey` | 退出码 0；`verified: true`；任务状态一致；`--task` 可过滤 | 通过 |
| 2 | 回放分叉 | `test_cli_replay_reports_diverged_and_invalid_then_recovers` | 退出码 2，`replay_diverged`，指出 `task_events` | 通过 |
| 3 | 损坏录制与修复 | 同上 | 先 `invalid_recording`，修复同一文件后回放成功 | 通过 |
| 4 | Ctrl-C 导出 | `test_cli_interrupt_exports_recording_and_exits_130` | 先导出录制，退出码 130 | 通过 |
| 5 | 启动前参数校验 | `test_cli_submit_without_to_fails_before_launch` | 退出码 2，提示 `--to`，不创建录制目录 | 通过 |
| 6 | 运行期模型故障（功能点层） | `tests/e2e/test_agent.py::test_F_AGENT_001_c_runtime_model_failure_fails_the_task_and_keeps_the_org_alive` | 任务 `model_unavailable`，组织继续可用 | 通过 |
| 7 | 取消/接管/发布/停止位置回放（功能点层） | `tests/e2e/test_rec.py` 的 `F-REC-002_c/d/h/i` 等 | 人类操作按 `after_seq` 注入，状态一致 | 通过 |

当前复验门槛（`p3-loop-e2e`，基线 `main@fff73af`）：

| 门槛 | 命令 | 结果 |
| --- | --- | --- |
| 全量测试（Python 3.11 / 3.12 / 3.13） | `PLATOON_PENDING=xfail uv run --extra dev -p <版本> pytest tests/ -q` | `223 passed, 1 skipped` |
| P3 相关用例 | `pytest tests/acceptance/test_user_journey_pack.py tests/e2e/test_rec.py tests/e2e/test_agent.py tests/cli -q` | `90 passed` |
| Lint | `ruff check .` | `All checks passed!` |
| 格式 | `ruff format --check .` | `150 files already formatted` |
| 类型 | `mypy` | `Success: no issues found in 38 source files` |
| 可追溯性 | `python tools/check_trace.py` | `MVP 44/44` |
| 构建 | `uv build` | sdist + wheel 成功 |

## 9. P22 补测：CLI 回放旅程与错误恢复（2026-12-12）

派工要求核对 `p3-phase2` / `p3-loop-e2e` / `p14-p3-loop` 已合入 `main` 后的剩余缺口，并补齐
CLI 回放端到端与错误恢复用例。审计结论：三个分支的内容都已在 `main`，无需改 `src/`；缺口集中在
“已安装 CLI 的人类操作回放”和“CLI 层的语义损坏恢复”证据不足。

- 分支：`p22-p3phase2`
- 基线：`main@98d5c11`（含 `p3-phase2` 的 `2101b73`、`p3-loop-e2e` 的 `1cf0580`，以及
  `p14-p3-loop` 的等价提交 `9117321`）
- 本次变更：只新增测试与验收文档，不修改实现和行为契约

| # | 新增验收项 | 用例 | 期望 | 实际 |
| --- | --- | --- | --- | --- |
| 1 | 已安装 CLI：发布 + 停止位置回放 | `tests/acceptance/test_user_journey_pack.py::test_cli_replay_publish_and_stop_journey` | 录制含 `submit/publish/stop`，回放 `verified: true`，任务为 `cancelled` | 通过 |
| 2 | 已安装 CLI：人工接管位置回放 | `test_cli_replay_takeover_journey` | 接管后打回 3 次仍成功，回放 `verified: true` 且打回次数一致 | 通过 |
| 3 | CLI：版本缺失后修复同一文件 | `tests/cli/test_cli.py::test_replay_command_recovers_after_a_schema_error_is_repaired` | 先 `invalid_recording`，修复后 `verified: true` | 通过 |
| 4 | CLI：模型调用元素损坏 | `test_replay_command_reports_a_malformed_model_call` | 退出码 2，`invalid_recording` 指出 `model_calls[0]`，无 traceback | 通过 |
| 5 | CLI：人类操作越过录制终点 | `test_replay_command_reports_a_human_action_beyond_the_recording` | 退出码 2，`replay_diverged` 指出 `after_seq=999` | 通过 |
| 6 | CLI：未知 `--task` | `test_replay_command_reports_an_unknown_task_selection` | 退出码 2，`unknown_task`，无 traceback | 通过 |

当前门槛（`p22-p3phase2`，基线 `main@98d5c11`，Python 3.13.5）：

| 门槛 | 命令 | 结果 |
| --- | --- | --- |
| 全量测试 | `.venv/bin/python -m pytest -q` | `249 passed, 4 skipped` |
| P3 相关用例 | `pytest tests/acceptance/test_user_journey_pack.py tests/e2e/test_rec.py tests/e2e/test_agent.py tests/cli -q` | `96 passed` |
| Lint | `ruff check .` | `All checks passed!` |
| 格式 | `ruff format --check .` | `159 files already formatted` |
| 类型 | `mypy` | `Success: no issues found in 39 source files` |
| 可追溯性 | `python tools/check_trace.py` | `MVP 44/44` |
| 版本一致 | `python tools/check_version.py` | `version: 1.0.0` |

### 9.1 未补的缺口

| 缺口 | 原因 | 后续 |
| --- | --- | --- |
| 工作区/工具外部副作用重放 | Q-08 仍开放；阶段二只承诺纯组织行为 | 保留为设计缺口，不在 P3 范围 |
| 真实云模型运行期故障 | 仓库不绑定云模型，CI 无真实密钥 | 由 `ScriptedModel` 模拟；真实适配归 W-50 |
| 文件不可读（EACCES）的 CLI 回放错误 | 当前验收环境为 root/容器，权限拒绝不可稳定构造 | 已覆盖文件不存在 `cli_error`；权限场景保留手工检查 |
| Windows Ctrl-Break 下的回放中断 | 本轮在 Linux 执行，无法触发 Windows `SIGBREAK` | 由 W-40 平台用例与 Windows CI 矩阵覆盖，P3 不重复 |
