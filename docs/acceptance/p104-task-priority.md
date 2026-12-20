# P104 验收记录：任务优先级（F-BUDGET-003）

日期：2026-12-21
分支：`p103-next`（基于 `origin/main@ad86cb5`）
功能点：`F-BUDGET-003` 任务优先级 [后续]

## 1. 能力说明

任务新增两个可选调度字段：

- `priority`：整数，默认 `0`，数值越大越先执行（如 `9 > 1`）。
- `deadline`：ISO 8601 时间字符串或 `null`，默认 `null`；快照保留调用方原始字符串，排序时解析为
  UTC 时间戳比较，能正确处理时区偏移（如 `2026-12-21T09:00:00+08:00` 早于
  `2026-12-21T02:00:00Z`）。

同一 agent 同时排队收到多个任务时，按以下顺序调度：

1. `priority` 降序；
2. 同级按 `deadline` 升序，无截止时间视为最晚；
3. 仍相同按创建/入队顺序 FIFO。

任务快照始终暴露 `priority` 与 `deadline`（含默认值 `0` / `null`）。`org.submit()`、agent 回合的
`delegate` 动作、HTTP `POST /tasks` / `POST /webhook`、CLI `platoon run --submit` 的 `--priority` /
`--deadline` 以及交互 shell 的 `submit` 都接受这两个可选字段并把它们一路传到任务与调度器。
命令队列保持既有 FIFO；正在执行中的任务不会被抢占。

录制与回放保持兼容：`human_actions` 的 `submit` payload 只在 `priority != 0` 时写 `priority`、
只在 `deadline is not None` 时写 `deadline`；回放会注入这些可选字段并保留执行顺序。旧录制缺少
任务快照中的 `priority` / `deadline` 时按默认值 `0` / `null` 归一化比较，不因新增字段分叉。

## 2. 校验规则

| 入口 / 场景 | 非法输入 | 结果 |
| --- | --- | --- |
| Python `org.submit()` | `priority` 为 bool、float、str 等非整数；`deadline` 为非字符串、空串或不可解析 ISO 8601 时间 | 抛 `PlatoonError(code="invalid_request")`，不创建任务，不写 `human_actions` / 消息 |
| `delegate` 回合 | 同上 | 返回 `action_result(ok=False, error="invalid_request")`，不创建子任务、不写 `human_actions`，后续回合继续执行 |
| HTTP `POST /tasks` / `POST /webhook` | `priority` 为 bool、float、str；`deadline` 为数字、空串或不可解析时间 | `400 invalid_request`，不创建任务 |
| CLI `platoon run --submit` | `--priority high`（非整数）；`--deadline not-a-date`（非 ISO 8601） | 启动组织前失败，退出码 `2`，不创建录制目录或工作副本 |
| CLI 交互 shell `submit` | 同上 | 输出 `invalid_request` / 参数错误，不创建任务 |
| 录制 `load_recording` | 任务快照的 `priority` 非整数（含 bool）或 `deadline` 非法；`submit` payload 可选新字段类型非法 | `invalid_recording` 并指出位置；字段缺失视为旧录制，继续兼容 |

非法输入错误信息不包含伪造成 `ok` 的成功结果；e2e 中三次委派（两次非法、一次有效）只创建一条
有效子任务，`action_result` 依次为 `[False, False, True]`。

## 3. 用例清单

### 调度器单测：`tests/unit/test_scheduler_priority.py`（2 条）

| 用例 | 验证的行为 |
| --- | --- |
| `test_priority_events_run_highest_first_and_keep_fifo_for_ties` | 高优先级先执行，同级不同事件按入队 FIFO |
| `test_same_priority_events_prefer_earlier_deadline_then_fifo_and_missing_deadline_last` | 同级先按截止时间升序、同截止时间 FIFO、无截止时间排最后，高优先级无截止仍优先于低优先级 |

### 端到端：`tests/e2e/test_task_priority.py`（8 条）

| 用例 | 验证的行为 |
| --- | --- |
| `test_F_BUDGET_003_a_higher_priority_runs_before_lower_priority` | 同一轮委派的子任务按高优先级先执行，即使低优先级截止时间更早；快照字段值正确 |
| `test_F_BUDGET_003_b_same_priority_prefers_the_earlier_deadline` | 同级按真实时间比较不同时区截止时间并保留原始 deadline 字符串 |
| `test_F_BUDGET_003_c_missing_deadline_runs_last_and_full_ties_keep_fifo` | 无截止时间排最后，同截止时间保持 FIFO，子任务创建顺序仍按原顺序 |
| `test_F_BUDGET_003_d_submit_exposes_priority_and_deadline_with_defaults` | 显式提交字段生效；默认提交 `priority == 0`、`deadline is None` |
| `test_F_BUDGET_003_e_invalid_priority_or_deadline_is_a_contract_error` | Python 非法提交抛 `invalid_request` 且不创建任务；非法 delegate 返回错误结果且只创建有效子任务 |
| `test_F_BUDGET_003_f_replay_preserves_priority_deadline_and_order` | 录制 submit payload 保留字段；回放保留根/子任务字段与高优先级先执行顺序 |
| `test_F_BUDGET_003_g_old_recording_without_schedule_fields_still_replays` | 剔除新字段的旧录制可按默认值回放，任务快照为 `0 / null`，`compare` 无差异 |
| `test_F_BUDGET_003_h_malformed_schedule_metadata_in_recording_is_rejected` | 录制任务快照 / submit payload 的新字段类型漂移按 `invalid_recording` 拒绝 |

### CLI / HTTP 入口：`tests/cli/test_task_priority.py`（5 条）

| 用例 | 验证的行为 |
| --- | --- |
| `test_F_BUDGET_003_cli_run_passes_priority_and_deadline` | `platoon run --submit ... --priority 5 --deadline ...` 透传到输出快照、任务录制与 `human_actions` payload |
| `test_F_BUDGET_003_cli_run_rejects_bad_priority_or_deadline_before_launch` | 非法 CLI 参数在启动前失败，错误提示真实且不留下录制目录 |
| `test_F_BUDGET_003_shell_submit_passes_priority_and_deadline` | 交互 shell `submit` 支持新选项并透传，保留原始带时区 deadline |
| `test_F_BUDGET_003_http_tasks_and_webhook_expose_and_validate_schedule` | HTTP `/tasks` 显式字段与 `/webhook` 默认字段均出现在快照；非法值返回 `400 invalid_request` |
| `test_F_BUDGET_003_http_rejects_direct_unsupported_schedule_types` | HTTP JSON 的 bool / 浮点优先级与数字 deadline 均被拒绝，不被 Python 真值悄悄转换 |

## 4. 真实执行结果

定向用例：

```bash
export PATH=/home/appen/.local/bin:$PATH
PYTHONPATH=src uv run --no-sync -p 3.12 python -m pytest \
  tests/unit/test_scheduler_priority.py tests/e2e/test_task_priority.py \
  tests/cli/test_task_priority.py -q
# 15 passed
```

全量测试：

```bash
export PATH=/home/appen/.local/bin:$PATH
uv sync --extra test
PYTHONPATH=src uv run --no-sync -p 3.12 python -m pytest tests/ -q
# 877 passed, 6 skipped in 105.84s (0:01:45) (0:02:18)
```

跳过项仍为既有环境噪声：Windows 专用脚本用例、缺少 pwsh 的 PowerShell 语法解析、tracekit 未启用时
redispatch 事件不可观测断言，以及 `platoon.api` 已存在的 harness 自检。文档计数检查：

```bash
uv run --no-sync -p 3.12 python tools/check_docs.py
# 文档一致性通过：17 个子命令，测试计数 877 passed / 6 skipped
```

`python tools/check_trace.py --all` 的“尚无测试的功能点”列表不再包含 `F-BUDGET-003`。

## 5. 反向自查

两轮都是故意破坏实现后观察目标用例是否真实失败，完成后恢复原实现并确认变绿：

1. 把 `Scheduler.post_event` 排序键里的截止时间固定为 `0.0`（忽略 deadline）后运行
   `tests/unit/test_scheduler_priority.py tests/e2e/test_task_priority.py`：
   `2 failed, 8 passed` —— 调度器 deadline 单测与 `test_F_BUDGET_003_b` 立即失败，确认断言打在
   真实截止时间排序分支上。
2. 把 `normalize_priority` 的类型检查放宽为只拒绝非 `int`（允许 bool）后运行非法输入 e2e 与
   HTTP 类型拒绝用例：`2 failed` —— bool 优先级被错误接受，确认拒绝逻辑真实生效而不是测试自证。

## 6. 未覆盖与明确不做

- 不抢占正在执行的任务；优先级与截止时间只影响同一 agent 排队等待接收的任务事件。
- 不做跨 agent 全局调度、预算优先级配额或防饥饿策略。
- `deadline` 仅用于排序，不实现超时取消、过期告警或自动改派。
- 不改变任务状态机、HTTP 路由集合、录制版本号、依赖或版本号；不创建 tag。
- 旧录制兼容只覆盖缺失新字段的默认归一化，不猜测或转换旧录制中不存在的调度语义；新录制的
  `human_actions` payload 仅在字段非默认时记录它们。
