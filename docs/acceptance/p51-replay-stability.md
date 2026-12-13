# P51 回放对比稳定性：等待到期的人类操作再判定静止

- 分支：`p51-replay-stability`
- 基线：`origin/main@dd07662`（P50 发布定稿已合入）
- 日期：2026-12-13
- 范围：修复 W-73 稳定性复测记录的 `compare()` 偶发竞态，并补一条确定性回归。

## 1. 问题

`src/platoon/compare.py::_drive_to_rest()` 只用“调度器空闲 20ms”判断候选运行是否
已经到达静止点。回放句柄启动后，首个 tick 可能先经历一个空闲窗口，此时录制中的
人类操作虽然 `after_seq` 已到期，却还没有被回放线程注入。旧实现会把“还没开始回放”
误判成“回放完成”，导致候选运行少执行边界动作、对比结果出现偶发差异。

W-73 复测记录：20 次全套运行中出现 1 次，单测 600 次未复现，属于负载相关的时序缺陷。

## 2. 修复

`_drive_to_rest()` 现在同时要求：

1. 调度器空闲；
2. 没有 `after_seq <= recorder.current_seq()` 且尚未注入的人类操作。

新增 `_replay_action_due()` 读取 `org.next_replay_action_seq()` 与
`org.recorder.current_seq()`。若下一条人类操作的 `after_seq` 超出当前录制序号
（候选运行提前失败时可能发生），则不会无限等待，仍在调度器稳定空闲后返回，
保持原有“不要求到达录制终点”的语义。

## 3. 回归

新增 `tests/unit/test_compare_drive.py`，用可控假调度器复现时序，不依赖真实线程竞争：

| 用例 | 断言 |
| --- | --- |
| `test_drive_to_rest_waits_for_a_due_replay_action` | `after_seq=0` 的人类操作延迟 100ms 才被消费时，静止判定必须等到它注入 |
| `test_drive_to_rest_returns_when_next_action_is_beyond_current_seq` | `after_seq=5 > current_seq=0` 时在 0.5s 内返回，不无限等待 |

修复前第一条用例稳定失败（`applied is False`），修复后通过。

## 4. 验证

```bash
pytest -q tests/unit/test_compare_drive.py tests/e2e/test_rec_compare.py
# 7 passed

./scripts/check.sh
# ruff / ruff format / mypy / pytest / trace / docs / CLI 示例 全绿
```
