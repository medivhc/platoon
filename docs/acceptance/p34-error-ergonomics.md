# P34 CLI 错误提示覆盖验收

- 分支：`p34-error-ergonomics`（基线 `origin/main@1850995`，含 P16 UX 与 W-82）
- 日期：2026-12-13
- 环境：Linux x86_64；Python 3.12.16；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过**。全部契约错误码都有 `提示：...` 修复建议；新增 34 条用例覆盖每个错误码的
  触发路径；`PLATOON_PENDING=xfail pytest tests/` 为 `385 passed, 4 skipped`。

## 1. 背景与目标

P16 为 CLI 建立了“稳定错误码 + 一行修复建议”的体验，但 `_ERROR_HINTS` 只覆盖了 11 个高频错误码，
成员/邀请、限流、工作区、委派、知识写入等路径仍然只打印错误码与原因。P34 的目标是：

1. 每个契约错误码都能得到可执行的下一步建议；
2. 每个错误码至少有一条集成用例，防止后续改动把提示或错误码弄丢；
3. 用户指南给出按错误码检索的排查表。

## 2. 改动

| 文件 | 改动 |
| --- | --- |
| `src/platoon/cli.py` | `_ERROR_HINTS` 从 11 条扩展到全部契约错误码；补充 14 个错误码的导入与建议 |
| `tests/cli/test_cli_error_hints.py` | 新增 34 条用例：真实子进程、交互式 shell、动作执行器与成员注册表层触发 |
| `docs/USER-GUIDE.md` | 新增 6.5 节“CLI 错误提示与排查”，按组织/任务/成员/HTTP 分类列出错误码、触发场景与建议 |
| `docs/USER-GUIDE.md` | 7.4 错误码表增加指向 6.5 的排查入口 |
| `CHANGELOG.md` | Unreleased / 新增 记录 P34 |

## 3. 错误码覆盖

### 3.1 CLI 命令层（真实子进程或 shell）

| 错误码 | 用例 |
| --- | --- |
| `invalid_org_spec` | `test_invalid_org_spec_hint_points_at_validate`、`test_unreadable_org_spec_hint_points_at_the_path` |
| `model_unavailable` | `test_model_unavailable_hint_points_at_scripted_or_provider` |
| `invalid_recording` | `test_invalid_recording_hint_points_at_re_export` |
| `replay_diverged` | `test_replay_diverged_hint_points_at_the_original_version` |
| `unknown_agent` | `test_unknown_agent_hint_points_at_validate_or_shell` |
| `unknown_task` | `test_unknown_task_hint_points_at_shell_tasks` |
| `kb_not_found` | `test_kb_not_found_hint_points_at_the_knowledge_key` |
| `invalid_state` | `test_invalid_state_hint_points_at_task_status` |
| `task_already_ended` | `test_task_already_ended_hint_points_at_resubmitting` |
| `timeout` | `test_timeout_hint_points_at_wait_options` |
| `interrupted` | `test_interrupted_hint_explains_it_is_safe_to_rerun` |
| `cli_error` | `test_cli_error_hint_explains_the_script_format`、`test_cli_error_for_submit_without_to_points_at_help` |
| `permission_denied` | `test_permission_denied_hint_points_at_permissions` |
| `member_not_found` | `test_member_not_found_hint_points_at_members` |
| `member_exists` | `test_member_exists_hint_points_at_role_or_remove` |
| `invitation_exists` | `test_invitation_exists_hint_points_at_pending_invitations` |
| `invitation_not_found` | `test_invitation_not_found_hint_points_at_invitations` |
| `invitation_not_pending` | `test_invitation_not_pending_hint_points_at_reinvite` |
| `invitation_expired` | `test_invitation_expired_hint_points_at_a_new_invite` |
| `last_owner` | `test_last_owner_hint_points_at_promoting_another_owner` |
| `invalid_membership` | `test_invalid_membership_hint_points_at_the_store_file` |
| `rate_limited` | `test_rate_limited_hint_points_at_rate_limit` |

### 3.2 动作执行器 / 成员注册表层

这些错误码由 agent 动作或注册表内部产生，不会中断 CLI 进程；用例真实触发错误，再校验共享渲染器
`_print_error` 输出的提示。

| 错误码 | 用例 |
| --- | --- |
| `not_direct_subordinate` | `test_not_direct_subordinate_action_error_has_a_hint` |
| `kb_not_owner` | `test_kb_not_owner_action_error_has_a_hint` |
| `outside_workspace` | `test_outside_workspace_action_error_has_a_hint` |
| `workspace_not_configured` | `test_workspace_not_configured_action_error_has_a_hint` |
| `invalid_member` | `test_invalid_member_seed_has_a_hint` |
| `invalid_role` | `test_invalid_role_has_a_hint` |
| `file_not_found` / `tool_not_allowed` | `test_agent_action_error_codes_are_renderable_as_cli_hints` |

### 3.3 HTTP 渠道错误码

`invalid_request` / `unauthorized` / `not_found` 由 HTTP 响应体返回，沿用既有
`tests/cli/test_http_api.py` 的端到端用例（分别在第 180 / 162 / 227 行断言）。本次同时为它们补上
CLI 侧提示，未来即使经由命令层暴露也能得到一致建议。

### 3.4 完整性守护

- `test_every_hint_bearing_code_has_a_non_empty_hint`：所有提示非空且可被 `_hint_for` 取回。
- `test_every_contract_error_code_is_documented_with_a_hint`：`CONTRACT_ERROR_CODES` 与 CLI 内部
  错误码集合必须全部出现在 `_ERROR_HINTS` 中，新增错误码漏写提示会直接失败。

## 4. 用户手册

`docs/USER-GUIDE.md` 6.5 节给出：

- 错误输出固定格式：`<错误码>: <原因>` + `提示：<下一步>`；
- `--json` 模式 stdout 保持纯净，错误只写 stderr；
- 按“组织/模型/录制”“任务/动作/限流”“成员/邀请/审计”“HTTP/本地错误”四组列出错误码、
  常见触发与建议；
- 动作层错误通过 `action_result.error` 进入事件与录制，与命令层错误共用错误码；
- 维护约定：新增错误码必须同时补 `_ERROR_HINTS` 与测试。

## 5. 验证

```bash
PLATOON_PENDING=xfail uv run --extra dev -p 3.12 pytest tests/ -q
# 385 passed, 4 skipped in 30.52s

uv run --extra dev -p 3.12 pytest tests/cli/test_cli_error_hints.py -q
# 34 passed

uv run --extra dev -p 3.12 ruff check .
# All checks passed!

uv run --extra dev -p 3.12 ruff format --check .
# 185 files already formatted

uv run --extra dev -p 3.12 mypy
# Success: no issues found in 40 source files
```

4 个跳过项仍为 3 条 Windows/PowerShell 专用用例与 1 条“`platoon.api` 已存在”的自检。

## 6. 边界

- 本次只补齐提示与测试，不改变错误码、退出码与 `--json` 结构。
- `invalid_request` / `unauthorized` / `not_found` 仍是 HTTP 渠道错误码，CLI 命令不会主动产生。
- 提示文案不承诺稳定；脚本应匹配第一行的错误码。
