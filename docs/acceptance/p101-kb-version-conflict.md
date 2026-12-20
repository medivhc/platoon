# P101 · 共享知识并发写入冲突检测（`p101-kb-conflict`）

- 分支：`p101-next`（基于 `origin/main@b911059`，独立 worktree，不直接修改 `main`）
- 日期：2026-12-20
- 类型：能力补齐（FEATURES.md `F-STATE-003`，此前标记为 `[后续]` 且无实现、无测试）
- 相关代码：`src/platoon/kb.py`、`src/platoon/actions.py`、`src/platoon/errors.py`
- 相关测试：`tests/e2e/test_comm_state_budget.py`（F-STATE-003 共 5 条）

## 1. 为什么选这个缺口

`docs/ROADMAP.md` 末尾与 `FEATURES.md` 的未完成项里，`F-STATE-003 并发写入冲突检测`
是唯一“接口语义已写清、但实现与测试都为空”的共享知识能力：`write_kb` 只有
“owner 覆盖”这一条路径，读-改-写会把别人在这期间提交的更新静默覆盖掉。
`tools/check_trace.py --all` 在改动前把 `F-STATE-003` 列为“尚无测试的功能点”，
改动后从该列表消失。

## 2. 改动

### 2.1 契约

- `write_kb` 新增可选参数 `base_version`（正整数），表示“我基于哪个版本修改”。
- 与条目当前 `version` 一致 → 写入成功，`version` 加一，返回新的 `{value, version, owner}`。
- 与当前 `version` 不一致 → 拒绝写入，`ok=False`、`error="kb_version_conflict"`，
  并在 `action_result.detail` 给出 `{"key", "current_version"}`；值与版本都不变。
- 不声明 `base_version` → 保持历史行为（owner 直接覆盖，版本加一）。
- `base_version` 不是正整数（字符串 / 0 / 布尔） → `ok=False`、`error="invalid_request"`，不写入。
- 新增对外错误码 `kb_version_conflict`（分类 `knowledge`，CLI 退出码 `2`，不经过 HTTP 渠道），
  同步登记进错误码目录、`platoon errors --json`、用户指南 6.6 表格与两份契约快照。

### 2.2 实现要点

- 冲突判定与版本递增在同一次调度线程内的 `KnowledgeBase.write()` 里完成，
  因此不需要额外锁：检查 owner → 检查基准版本 → 递增是原子的。
- `ActionExecutor._write_kb` 只做参数解析与错误信封构造，冲突时的 `current_version`
  由同一次读取给出，调用方无需再猜一个可用版本。

## 3. 验证

```bash
# 新增的 5 条 F-STATE-003 用例
python -m pytest tests/e2e/test_comm_state_budget.py -q -k STATE_003
# 5 passed

# 共享知识 / 预算整组回归
python -m pytest tests/e2e/test_comm_state_budget.py -q
# 15 passed

# 错误码目录、用户指南与两份契约快照
python -m pytest tests/cli/test_cli_error_catalog.py tests/contract -q
# 75 passed

# 全量
python -m pytest tests/ -q
# 854 passed, 6 skipped（860 条收集）

# 可追溯性：F-STATE-003 不再出现在“尚无测试的功能点”里
python tools/check_trace.py --all
```

真实断言自查：把 `KnowledgeBase.write()` 里的基准版本比较改成恒不触发后，
`test_F_STATE_003_b_stale_base_version_is_rejected_and_reports_current` 立即失败
（`assert True is False`），说明用例确实在验证真实分支，而不是断言一个恒真结果。

## 4. 边界

- 本轮只做“声明基准版本 + 冲突拒绝”，不做自动重试、不做跨进程乐观锁、
  不引入新的持久化格式；共享知识仍只存在于运行中的组织内存里。
- 不修改 `main`，不创建 tag，不改版本号；`FEATURES.md` 中 `F-STATE-003` 的范围标记
  保持 `[后续]`，本次只是把它的接口语义补齐到可实现、可测试的程度。

## 5. 基线噪声说明

本轮全量运行期间宿主机负载均值在 24–54 之间波动（20 核，同时有 12 个外部进程各占满一个
核心）。`tests/bench/test_bench_thresholds.py::test_hot_path_median_stays_within_budget
[pipeline-recorder-export[messages=200]]` 的 25ms 阈值在这种负载下会偶发超线。
在干净的 `origin/main@b911059` worktree 上同样能复现该失败，因此与本轮改动无关；
用同一命令对两个 worktree 各跑 10 次：`origin/main` 9 passed / 1 failed，本分支 10 passed / 0 failed。
负载回落到 25 左右后全量运行稳定为 `854 passed, 6 skipped`。
