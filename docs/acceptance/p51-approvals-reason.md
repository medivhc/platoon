# P51 审批列表原因摘要（并行产品迭代）

- 分支：`p51-approvals-reason`
- 基线：`origin/main@dd07662`（含 P50 发布定稿与 P50 新用户走查；分支额外带一条测试计数同步提交）
- 日期：2026-12-13
- 环境：Linux x86_64 / Python 3.12（uv 管理）
- 结论：**通过**。`Org.approvals()` 与交互式 `approvals` 现在直接给出审批原因摘要，
  不再需要逐条执行 `task <id>` 或 `supervisor` 才能判断阻塞点；全量测试 `530 passed, 4 skipped`。

## 1. 问题

`approvals()` 原本只返回任务快照。任务进入 `awaiting_human` 后，快照里有 `rejections`
计数，但没有最近一次打回原因；用户看到审批列表后仍要再执行 `task <id>` 或
`supervisor` 才能知道“为什么被卡住”。GA v3 候选清单也把这一点列为 P28 剩余缺口。

## 2. 改动

`src/platoon/org.py` 的 `Org.approvals()` 在返回每个等待任务时增加 `reason`：

| 场景 | `reason` 内容 |
| --- | --- |
| 因连续打回进入审批 | `连续打回 <n> 次（上限 <max>），最近一次：<最近打回原因>` |
| 有失败原因 | 直接使用 `failure_reason` |
| 其他 | `等待人工接管` |

`reason` 只出现在审批列表返回值中，不写回任务快照，也不改变录制/回放格式。
交互式 `approvals` 与 `approvals --json` 会原样输出该字段。

示例（连续打回 3 次、上限 2、最近一次原因“还是不行”）：

```json
{
  "id": "t2",
  "state": "awaiting_human",
  "rejections": 3,
  "reason": "连续打回 3 次（上限 2），最近一次：还是不行"
}
```

## 3. 测试与文档

- `tests/e2e/test_sup.py::test_F_SUP_003_e_org_lists_the_tasks_waiting_for_approval_with_reason`
  断言审批列表只包含等待任务、仍返回独立快照，并校验 `reason` 的次数与最近原因。
- `tests/cli/test_cli.py::test_approvals_command_emits_waiting_tasks` 校验 CLI 原样输出
  `reason`。
- 同步更新 `FEATURES.md`（F-SUP-003）、`docs/specs/mvp-scenarios.md`（F-SUP-003-e）与
  `docs/USER-GUIDE.md` 的 `approvals()` / 交互式 shell 说明。

## 4. 验证

```bash
pytest tests/e2e/test_sup.py::test_F_SUP_003_e_org_lists_the_tasks_waiting_for_approval_with_reason \
       tests/cli/test_cli.py::test_approvals_command_emits_waiting_tasks -q
# 2 passed

PLATOON_PENDING=xfail pytest tests/ -q
# 530 passed, 4 skipped

ruff check . && ruff format --check . && mypy
# 全绿

python tools/check_trace.py
# 功能点 83 个，其中 MVP 49 个；已有测试覆盖的 MVP：49/49

python tools/check_docs.py --verify-count
# 文档一致性通过：14 个子命令，测试计数 530 passed / 4 skipped

python tools/check_cli_examples.py
# CLI 示例检查通过：14 个子命令，24 条子命令示例，5 条顶层示例

python tools/check_version.py
# version: 1.1.0
```

## 5. 边界

- 只改审批查询的输出，不改变任务状态机、打回上限、录制或回放行为。
- `reason` 是查询时生成的摘要，不落盘；历史录制仍按原格式回放。
- 若后续出现非“连续打回”的审批来源，可在 `_approval_reason_locked` 中扩展分支，
  不影响现有字段。
