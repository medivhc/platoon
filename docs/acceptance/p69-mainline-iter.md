# P69 验收：P68 发布闭环后的 CLI 端到端回归与 TODO 收敛

- 分支：`p69-mainline-iter`
- 基线：`origin/main@1f765b3`（P68 发布闭环已合入）
- 日期：2026-12-14
- 范围：安装后 CLI 完整旅程回归（安装 → 运行 → 错误路径）、P65 已知 P2 中的两项安全收敛

## 1. 背景与目标

P68 收口了审批 HTTP 与回放的边界，并补了 3 条边界用例，但这些回归停留在 HTTP / e2e 层；
用户实际拿到发布包后，是通过安装后的 `platoon` 命令走完整旅程。本轮在真实 venv 安装的
产品上补一轮 CLI 端到端回归，同时清理两个已记录、影响一致性的 P2：

1. **P65-05**：Python `Org.takeover` 与 HTTP 的 payload 规则不一致。
2. **P65-06**：`org.stop()` 后再调用 `submit()` 抛调度器内部 `InternalError`。

## 2. 新增端到端 CLI 旅程（3 条）

全部位于 `tests/acceptance/test_user_journey_pack.py`，复用模块级 `installed` 夹具：
先执行真实 `install.sh`，再用安装后的 `platoon` 子进程运行。

| 用例 | 路径 | 断言 |
| --- | --- | --- |
| `test_cli_replay_pending_approval_journey` | 安装 → `run` 交互式下发 → 等待子任务审批 → `export` → `quit` → `replay` | 录制停在 `awaiting_human`；回放 `verified=true`，子任务仍为 `awaiting_human`，打回次数一致 |
| `test_cli_replay_cancelled_approval_journey` | 安装 → `run` 下发 → 等待审批 → `takeover cancel` → 父任务失败 → 退出 → `replay` | 录制包含 `submit/takeover/stop`；回放复现子任务 `cancelled` 与父任务 `failed`，失败原因为“子任务被人工取消” |
| `test_cli_install_run_and_error_paths_journey` | 安装 → `validate` 成功/缺失/非法 → `run` 脚本非法与 `record-dir` 是文件 → `replay` 目录 → `approvals` 连接失败 → `takeover` 缺少 payload | 稳定错误码（`invalid_org_spec` / `cli_error`）与退出码（2/1），提示可执行，所有路径均无 traceback |

## 3. 已知 TODO 收敛（2 项）

### 3.1 P65-05：takeover payload 规则统一

`Org.takeover` 现在与 HTTP 渠道使用同一套规则：

- `continue` 必须是非空字符串；缺失、空串、非字符串返回 `invalid_request`。
- `deliver` 必须提供 payload；缺失返回 `invalid_request`。
- `cancel` 的 payload 可选且被忽略。

被拒绝的接管不会改变任务状态，也不会写入录制。HTTP 侧同步收紧空字符串判断，避免两个入口
再次分叉。

### 3.2 P65-06：停止后的写操作返回稳定错误

组织 `stop()` 后，`submit` / `cancel` / `takeover` / `publish` 返回
`invalid_state`（原因“组织已停止”），不再把 `InternalError: 调度器未运行` 抛给调用方。
查询类接口与 `export_recording` 仍然可用，保持“停止后历史可查、录制可导出”的既有语义。

## 4. 回归测试

新增 5 条用例：

- `tests/e2e/test_life.py::test_F_LIFE_003_c_human_actions_after_stop_return_a_stable_error`
- `tests/e2e/test_sup.py::test_F_SUP_003_h_python_takeover_validates_payloads_like_http`
- `tests/acceptance/test_user_journey_pack.py::test_cli_replay_pending_approval_journey`
- `tests/acceptance/test_user_journey_pack.py::test_cli_replay_cancelled_approval_journey`
- `tests/acceptance/test_user_journey_pack.py::test_cli_install_run_and_error_paths_journey`

其中前两条按 TDD 先确认失败（分别抛 `InternalError` 与未拒绝非法 payload），再实现至绿。

## 5. 验证结果

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 新增 e2e 回归 | `pytest tests/e2e/test_life.py tests/e2e/test_sup.py -q` | 通过 |
| 新增 CLI 旅程 | `pytest tests/acceptance/test_user_journey_pack.py -k "pending_approval_journey or cancelled_approval_journey or error_paths_journey" -q` | `3 passed` |
| 全量测试 | `pytest -q` | `731 passed, 4 skipped` |
| 静态检查 | `ruff check .` / `ruff format --check .` / `mypy` | 通过 |
| 可追溯性 | `python tools/check_trace.py` | 功能点 86，MVP `51/51` |
| 文档一致性 | `python tools/check_docs.py --verify-count` | `731 passed / 4 skipped`，17 个子命令 |

## 6. 结论

P68 之后的 CLI 完整旅程在真实安装产物上可重复回归；待审批与取消审批两条回放边界不再只靠
HTTP 层守护。P65-05 / P65-06 已收敛，剩余 P65-07 / P65-08 / P65-09 仍是接口与文档可用性
问题，可在后续迭代继续处理。
