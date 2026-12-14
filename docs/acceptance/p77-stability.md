# P77 · GA 后稳定性：损坏录制元数据的拒绝边界

**分支**：`p77-iter`（基于 `origin/main@74fc8ab`）
**日期**：2026-12-14
**版本**：v1.2.1（不升级版本号）

## 背景

P71 已补齐限流、原子落盘、调度线程与邀请接受的并发/异常注入边界，P76 完成告警两级
阈值与审批 UX。录制回放侧仍有一条稳定性缺口：损坏的任务快照、预算元数据或模型回合
动作不会被 `load_recording` 拒绝，而是被静默忽略、在回放中途降级成
`replay_diverged`，或以未捕获的 Python 异常冒泡。P77 只收紧这条输入边界，不改变
合法录制与对外契约。

## 目标

- 先补失败用例，再写最少实现，保持严格 TDD。
- 任务快照的状态、打回次数、失败原因损坏时，在回放/对比开始前明确拒绝。
- 预算 `agents` / `total` 的形状或 `used` / `limit` 类型损坏时，在回放/对比开始前明确拒绝。
- 模型回合 `action` 缺失或未知时，在回放前明确拒绝。
- 错误仍使用既有 `invalid_recording`，并指出具体任务或预算路径。
- 全量测试、lint、格式、类型检查、trace、文档计数、模块健康度、版本与 CLI 示例检查全绿。
- 不直接修改或推送 `main`。

## 新增用例

| 用例 | 数量 | 覆盖 |
| --- | ---: | --- |
| `test_F_REC_002_s_replay_rejects_a_malformed_task_snapshot` | 6 | 未知状态、状态非字符串、打回次数非整数 / 布尔 / 负数、失败原因非字符串 |
| `test_F_REC_002_t_replay_rejects_malformed_budget_metadata` | 7 | `agents` / `total` 非对象、账本非对象、`used` 非整数、`limit` 负数、`total.used` 非整数、`total.limit` 为布尔 |
| `test_F_REC_002_p_replay_rejects_malformed_recording_elements` | +2 | 模型回合 `action` 未知、`action` 缺失 |

合计 15 条参数化用例。红灯阶段 15 条全部失败：任务/预算损坏被忽略后回放走到
`replay_diverged`，模型回合未知动作也未在加载阶段被识别；实现后全部转绿。

## 实现内容

`src/platoon/recorder.py` 的 `load_recording` 在返回录制前增加校验：

- `tasks` 为对象时，每条快照的 `state` 必须属于既有任务状态集合；`rejections` 必须是
  非负整数（显式排除 `bool`）；`failure_reason` 必须是字符串或 `null`。
- `budget` 为对象时，`agents` 必须是对象，账本必须是对象，账本与 `total` 的
  `used` / `limit` 在出现时必须是非负整数；`total` 可为 `null`。
- `model_calls[].turn` 为对象时，`action` 必须属于既有动作词表；`turn` 为 `null` 仍表示
  该次调用没有可执行回合。

错误信息包含 `tasks.<id>.<field>`、`budget.agents.<name>.<field>`、
`budget.total.<field>` 或 `model_calls[<n>].turn.action`，便于定位损坏位置。

## 兼容性

- 合法录制回放/对比结果不变。
- 缺少 `tasks` 或 `budget` 的旧录制仍可回放/对比。
- 任务快照缺少 `rejections` / `failure_reason` 时沿用原有默认值（0 / null）。
- 未知的额外元数据仍被忽略。
- 录制版本、录制字段、任务状态机、HTTP 路由、错误码、错误信封与 CLI 外部行为均未改变。

## 验证

- `PYTHONPATH=src /home/appen/.pyenv/shims/python3.13 -m pytest -q`：`795 passed, 4 skipped`
- `ruff check .`：通过
- `ruff format --check .`：315 files already formatted
- `mypy`：59 source files，无问题
- `python tools/check_trace.py`：MVP 覆盖 `51/51`
- `python tools/check_docs.py --verify-count`：17 个子命令，计数 `795 passed / 4 skipped`
- `python tools/check_health.py`：43 个模块，最大 `org.py` 855 行
- `python tools/check_cli_examples.py`：17 个子命令，32 条子命令示例，8 条顶层示例
- `python tools/check_version.py`：1.2.1，三个版本来源一致

## 非目标

- 不新增录制字段、不升级录制版本、不改变既有合法录制的回放结果。
- 不新增 HTTP 路由、错误码或 CLI 参数；不改变任务状态机与错误信封。
- 不做性能优化或压测阈值调整。
- 不升级版本号、不创建 tag、不直接修改或推送 `main`。
