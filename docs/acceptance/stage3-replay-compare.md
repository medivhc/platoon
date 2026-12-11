# 阶段三验收清单：回放对比（F-REC-003）

本清单验收阶段三（分支 `w17-replay-compare`，基线 `main@fd7d17a`）的成果：
同一份录制在不同配置/模型下重新运行，输出任务、预算与调用次数差异。
所有命令在仓库根目录执行；未安装时用 `PYTHONPATH=src python -m platoon`。

> 验收环境：Linux x86_64、Python 3.13.7；`pyyaml 6.x`。

## 1. 门槛结果

| 门槛 | 命令 | 结果 |
| --- | --- | --- |
| 测试 | `PLATOON_PENDING=xfail pytest tests/ -q` | `125 passed, 1 skipped` |
| Lint | `ruff check .` | `All checks passed!` |
| 格式 | `ruff format --check .` | `88 files already formatted` |
| 类型 | `mypy` | `Success: no issues found in 32 source files` |
| 可追溯性 | `python tools/check_trace.py` | `MVP 32/32` |

## 2. 功能验收项

| # | 验收项 | 用例 / 命令 | 期望 | 实际 |
| --- | --- | --- | --- | --- |
| 1 | 无变更对比无差异 | `tests/e2e/test_rec_compare.py::test_F_REC_003_a_compare_without_changes_reports_no_differences` | `changed=false`，差异为空 | 通过 |
| 2 | 降低预算改变任务结果 | `test_F_REC_003_b_compare_reports_a_budget_change` | 根任务 `budget_exhausted`，预算差异 | 通过 |
| 3 | 替换模型输出改变结果 | `test_F_REC_003_c_compare_uses_a_new_model_script` | 结果与失败原因差异 | 通过 |
| 4 | 旧录制无快照不误报 | `test_F_REC_003_e_compare_supports_recordings_without_snapshots` | `changed=false`，只比较终态 | 通过 |
| 5 | 损坏录制被拒绝 | `test_F_REC_003_d_compare_rejects_a_broken_recording` | `invalid_recording` | 通过 |
| 6 | CLI 无差异对比 | `tests/cli/test_cli.py::test_compare_command_reports_no_differences` | 退出码 0，`changed=false` | 通过 |
| 7 | CLI 配置变更对比 | `tests/cli/test_cli.py::test_compare_command_reports_a_budget_change` | 退出码 0，`changed=true` | 通过 |
| 8 | CLI 损坏录制 | `tests/cli/test_cli.py::test_compare_command_reports_an_invalid_recording` | 退出码 2，无 traceback | 通过 |

## 3. 实现要点

- `src/platoon/compare.py`：候选运行、基线还原、逐项差异。
- `src/platoon/org.py`：导出时附带任务快照与预算，作为后续比较基线。
- `src/platoon/api.py`：`compare()` 公开入口。
- `src/platoon/cli.py`：`compare` 子命令。

## 4. 不在阶段三范围

- 工作区/工具外部副作用的重新执行与对比（Q-08 仍开放）。
- 自动回归门禁判定（F-EVO-003）与模型分配（F-INTEL-004/005）。

## 5. 结论

阶段三的用户闭环已可复现：`platoon compare run.json` 在无配置变更时报告无差异；提供候选声明或
候选脚本后，输出任务状态、结果、失败原因、预算与模型调用次数差异。比较不修改原录制，
损坏录制在运行前以 `invalid_recording` 拒绝。该能力为后续回归门禁（F-EVO-003）和换模型验证
（F-INTEL-005）提供了可复用的数据面。
