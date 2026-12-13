# P65 · API 全流程产品验收

**分支**：`p65-acceptance`
**基线**：`origin/main@34ef417`（v1.2.0 之后）
**日期**：2026-12-14
**范围**：Python API（`launch` / `submit` / `takeover` / `replay` / `compare`）、HTTP API
（`create_server` / `serve`）、成员与审批旅程，辅以 CLI 行为对照。

## 1. 方法与证据

从“第一次接入 Platoon 的产品开发者”视角，按真实使用顺序走三类旅程：

1. 单组织：创建 → 下发 → 委派/交付 → 验收 → 导出 → 回放 → 对比 → 错误路径。
2. 多成员：邀请/接受 → 权限矩阵 → 成员下发 → 审计 → 审批 → 人工接管。
3. HTTP：`/health` → `/usage` → `/members` → `POST /tasks` → `/approvals` →
   `takeover` → 错误信封/方法分派。

走查脚本与原始输出保存在 `/tmp/p65-walk/`（`walk1.py`、`walk2.py`、`walk3.py`、
`verify_fix.py` 及对应 `.log`）。走查不依赖内部实现，只通过公开 API/HTTP 调用。

环境：Python 3.12.16，`PYTHONPATH=src`，全量基线 `674 passed, 4 skipped`。

## 2. 问题清单

### P0

无。未发现数据丢失、越权、默认配置下不可恢复的阻塞。

### P1（已修复）

| ID | 问题 | 复现 | 影响 | 修复 |
| --- | --- | --- | --- | --- |
| P65-01 | 失败的人类操作被写入录制 | 对非 `awaiting_human` 任务 `takeover`、重复 `cancel`、未知任务 `takeover` 后导出录制，`human_actions` 仍包含这些失败调用 | 回放会重放一个从未生效的输入，触发调度器 panic；录制不再是“实际发生的事” | `Org._takeover` / `Org._cancel` 先校验任务状态，再写 `human_actions` |
| P65-02 | 回放/对比忽略 `scheduler.panics` | 回放含失败操作的旧录制，`scheduler.panics` 非空，但 `replay` 仍可能返回 | 用户在“已验证”的假象下接受分叉结果 | `Replayer._verify` 与 `compare` 在比较状态前检查 `scheduler.panics`，报 `replay_diverged` |
| P65-03 | 多成员组织的任务停在 `delivered` | 带 `members` 的组织用 `POST /tasks`（默认 owner）或 `submit(actor="carol")` 下发；PM 成功交付后状态为 `delivered`，但 HTTP/API 没有“人类验收”入口 | 成员发起的任务永远无法进入终态，与 FAQ“人类发起的任务直接完成”矛盾 | 交付时把“发起方不在 agent 角色集合中”也视为人类发起，成功交付直接 `succeeded` |
| P65-04 | 人工交付审批子任务后父任务停在 `running` | PM 委派给 dev，dev 连续交付被 PM 打回至 `awaiting_human`；人工 `takeover deliver` 子任务后子任务 `succeeded`，但 PM 收不到事件，根任务一直 `running` | 多级任务在人工审批后出现死胡同，只能整单取消 | 人工交付子任务后通知发起方 agent；发起方对已完成子任务的 `accept` 作为幂等确认，继续推进父任务 |

#### P65-01 / P65-02 证据

修复前，`/tmp/p65-walk/artifacts/cancel/run.json` 的 `human_actions` 包含失败的
`cancel`、`takeover`；回放时 `scheduler.panics` 有 3 条，但回放仍报告成功。
修复后：

```text
recorded: [["submit", {...}], ["cancel", {"task": "t1"}]]
replay panics: []
replay state: cancelled
```

旧污染录制现在明确失败：

```text
/tmp/p65-walk/artifacts/cancel/run.json -> replay_diverged
/tmp/p65-walk/artifacts/approval/approval.json -> replay_diverged
```

#### P65-03 证据

修复后，成员 `carol` 下发的任务：

```json
{"state": "succeeded", "issuer": "carol", "assignee": "pm", "result": {"artifact": "member-1"}}
```

HTTP 默认 owner 提交：

```text
POST /tasks 202 {"task": "t1", "state": "succeeded", "issuer": "alice", ...}
GET  /tasks/t1 200 {"state": "succeeded", ...}
```

回放同一录制，任务仍为 `succeeded`，`scheduler.panics` 为空。

#### P65-04 证据

修复后，人工 `takeover deliver` 审批中的 `t2`：

```text
before: root=running, t2=awaiting_human
after:  root=succeeded (artifact=done), t2=succeeded (artifact=human)
supervisor events: task_degraded（无 scheduler_panic）
```

### P2（记录与后续收敛）

| ID | 问题 | 现状 | 建议 |
| --- | --- | --- | --- |
| P65-05 | Python 与 HTTP 的 takeover payload 校验不一致 | HTTP 拒绝空 `continue` / 缺失 `deliver` payload（`invalid_request`）；Python `Org.takeover` 仍接受空字符串并继续，`deliver(None)` 会包装成 `{"value": null}` | 已在 P69 修复：`Org.takeover` 复用同一套规则，`continue` 拒绝缺失、空串或非字符串，`deliver` 拒绝缺失 payload；`cancel` 仍忽略可选 payload |
| P65-06 | `stop()` 后调用 `submit()` 抛 `InternalError` | `org.stop()` 后 `org.submit(...)` 报 `InternalError: 调度器未运行`，不是稳定 `PlatoonError` | 已在 P69 修复：`submit` / `cancel` / `takeover` / `publish` 在停止后返回 `invalid_state`（原因“组织已停止”），不再抛调度器内部错误 |
| P65-07 | 公开 Python API 示例缺少模型协议 | 用户指南示例使用未定义的 `my_scripted_model`；`next_turn(role, observation)` 契约只在 `tests/e2e/harness` 中实现 | 在 `platoon.api` 导出最小 `ScriptedModel`（或文档给出完整实现），并在用户指南说明回合必须是 dict / `None`、`wait` 的写法 |
| P65-08 | `export_recording` 路径错误未包装 | 目标是目录时报 `IsADirectoryError`；空路径报 `ValueError`；`record_dir` 是文件时报 `FileExistsError` | 在导出/启动入口把 OS 错误转成 `PlatoonError`（如 `invalid_recording_path`），并给出可操作提示 |
| P65-09 | `load_recording` 返回普通 dict | 类型别名 `Recording` 容易让用户以为是对象，示例里需要 `recording["human_actions"]` | 文档明确返回 `dict`；如未来需要对象接口，再单独设计兼容层 |

## 3. 修复实现

- `src/platoon/org.py`
  - `_takeover` / `_cancel`：先做终态与 `awaiting_human` 校验，再 `_record_human_action`。
  - `_takeover` 的 `deliver`：人工交付子任务后通知发起方 agent。
- `src/platoon/replay.py`
  - 新增 `_reject_scheduler_panics`；`_verify` 在状态/消息/人类操作比较前检查 panic。
- `src/platoon/compare.py`
  - 候选运行结束后同样检查 panic，避免 `changed=false` 的假阳性。
- `src/platoon/actions.py`
  - `_issuer_is_human`：`human` 或“不在 agent 角色集合中的成员名”都按人类发起处理。
  - `_accept`：对已由人工交付为 `succeeded` 的子任务做幂等确认。
  - `_deliver` / `_fail` 复用同一判定，避免成员任务被当成 agent 任务通知。
- `src/platoon/agent.py`
  - 把 agent 角色集合传入 `ActionContext`，并在崩溃失败路径复用人类发起判定。

## 4. 回归测试

新增 4 条：

- `tests/e2e/test_rec.py::test_F_REC_002_t_failed_human_actions_are_not_recorded`
- `tests/e2e/test_rec.py::test_F_REC_002_u_replay_rejects_a_recording_that_panics`
- `tests/e2e/test_members.py::test_F_MEMBER_001_d_member_tasks_complete_without_an_agent_acceptance`
- `tests/e2e/test_sup.py::test_F_SUP_003_f_human_delivery_unblocks_the_parent_task`

调整 2 条既有断言，使其符合“成员是人类发起方”的文档语义：

- `tests/e2e/test_rec.py::test_F_REC_002_s_replay_preserves_the_submitting_member`
- `tests/acceptance/test_user_journey_pack.py::test_member_submit_task_and_owner_audit_journey`

## 5. 验证结果

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 全量测试 | `python -m pytest -q` | `678 passed, 4 skipped` |
| 验收套件 | `python -m pytest tests/acceptance -q` | `34 passed, 3 skipped` |
| 修复后走查 | `python /tmp/p65-walk/verify_fix.py` | 4 组场景全部符合预期 |
| 旧污染录制 | `replay(cancel/approval)` | 均报 `replay_diverged` |
| 文档计数 | `python tools/check_docs.py --verify-count` | 通过，`678 passed / 4 skipped` |
| 可追溯性 | `python tools/check_trace.py` | MVP 覆盖 `50/50` |
| 版本一致性 | `python tools/check_version.py` | 通过（1.2.0） |
| CLI 示例 | `python tools/check_cli_examples.py` | 通过（15 子命令 / 27 + 6 示例） |
| 静态检查 | `ruff check .` / `ruff format --check .` / `mypy` | 全部通过 |

## 6. 结论

成员与审批旅程的主要死胡同已消除：成员任务能进入终态，人工交付审批子任务能唤醒父任务，
回放/对比不再把调度器异常报告为成功。P65-05 / P65-06 已在 P69 收敛；剩余 P2 均为接口
一致性与文档可用性问题，不阻塞验收，建议在后续小版本按表中建议逐项处理。
