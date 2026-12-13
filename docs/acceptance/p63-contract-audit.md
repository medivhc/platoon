# P63 审批 / 回放 HTTP API 契约审计

- 分支：`p63-contract-audit`
- 基线：`origin/main@b3e7518`（P61 基准与 P62 性能/走查合入后）
- 日期：2026-12-13
- 环境：Linux x86_64；Python 3.12.16；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过**。HTTP 渠道 11 个端点的请求/响应 schema 与字段枚举已固化为可回放快照；
  13 条成功路径、13 条错误路径与真实组织的“审批 → 接管 → 导出录制 → 回放”全部通过；
  全量 `655 passed, 4 skipped`。

## 1. 目标与边界

本轮把审批、任务、用量、成员与邀请接口的外部结构固定下来，防止以下漂移：

- 响应少字段、多字段或嵌套形状变化；
- 任务状态、审批决策、成员角色、邀请状态或错误码新增后没有同步契约；
- 方法不允许时缺少 `Allow`，错误信封缺少 `status` / `Cache-Control`；
- 真实回放后的 task 快照与在线 HTTP 快照字段不一致。

**边界说明**：仓库当前没有独立的 `/replay` HTTP 路由，回放仍通过
`platoon.api.replay()` / `platoon replay` 消费录制。因此“回放”部分不是新增路由，
而是把在线审批流的 task schema 与导出录制回放后的 task 快照用同一份契约校验。

## 2. 新增文件

| 文件 | 作用 |
| --- | --- |
| `tests/contract/http_api_snapshot.json` | 11 个端点的请求/响应 schema、5 组闭合枚举与公共定义 |
| `tests/contract/schema_support.py` | 轻量 schema 校验器、JSON 请求器与用例模型 |
| `tests/contract/conftest.py` | 确定性假组织、坏组织与真实组织内嵌 HTTP 服务夹具 |
| `tests/contract/test_http_api_contract.py` | 成功/错误路径回放、枚举自检、真实审批与回放交叉验证 |

不修改 `src/platoon/httpapi.py`：契约测试没有发现需要修复的响应结构或枚举缺口。

## 3. 端点覆盖

快照覆盖 11 个端点，成功路径用确定性假组织逐条回放：

| # | 端点 | 关键断言 |
| --- | --- | --- |
| 1 | `GET /health` | `ok` 布尔、版本 `x.y.z`、角色数组无重复 |
| 2 | `POST /tasks` | `202`、task id + 完整 task 快照 |
| 3 | `POST /webhook` | 与 `/tasks` 共用请求/响应契约 |
| 4 | `GET /tasks/{id}` | task 快照；`awaiting_human` 时带 `approval` |
| 5 | `GET /approvals` | `org` / `total` / `approvals`，每项带 `reason` 与 3 个 actions |
| 6 | `POST /approvals/{id}/takeover` | 决策枚举、payload 形状、返回 task 快照 |
| 7 | `GET /usage` | 总量与单 agent 两种形状 |
| 8 | `GET /budget` | 与 `/usage` 共用 schema |
| 9 | `GET /members` | 分页字段与成员枚举 |
| 10 | `GET /invitations/{token}` | 邀请状态枚举与 `accept_path` |
| 11 | `POST /invitations/{token}/accept` | JSON 接受后返回成员对象 |

错误路径覆盖：

- `401 unauthorized` + `WWW-Authenticate: Bearer`；
- `404 unknown_task` / `not_found` / `invitation_not_found`；
- `405 method_not_allowed` + 正确的 `Allow`（`GET` / `POST`）；
- `400 invalid_request` / `unknown_agent` / `invalid_state`；
- `500 internal_error`：响应不含异常消息或 traceback，且带修复提示。

所有 JSON 响应额外校验 `Content-Type: application/json` 与 `Cache-Control: no-store`。

## 4. 字段枚举校验

快照中的枚举与运行时常量逐项对照，新增值会直接让默认测试失败：

| 快照枚举 | 运行时来源 |
| --- | --- |
| `task_state` | `platoon.errors.TASK_STATES` |
| `approval_decision` | `platoon.org._APPROVAL_ACTIONS` |
| `member_role` | `platoon.membership.MEMBER_ROLES` |
| `invitation_status` | `platoon.membership._INVITATION_STATUSES` |
| `error_code` | `platoon.errors.CONTRACT_ERROR_CODES` |

同时断言每个错误码的 `http_status_for(code)` 与错误目录一致，并检查
`continue` / `deliver` 需要 payload、`cancel` 不需要。

## 5. 真实审批与回放交叉验证

`test_real_org_approval_flow_and_replay_share_the_same_contract` 使用真实 `Org`：

1. `POST /tasks` 下发任务并校验 `task_with_id` schema；
2. 轮询 `GET /approvals`，校验审批项、`reason` 与三种决策；
3. `GET /tasks/<id>` 校验 `approval` 子对象；
4. `POST /approvals/<id>/takeover` 直接交付人工结果，校验 task 快照；
5. 再次查询 `/approvals`，确认 `total == 0`；
6. 导出录制，用“禁止调用模型”的替身回放，校验回放后的 task 仍满足同一 schema，
   且 `state=succeeded`、`result={"artifact": "human.py"}`、`rejections=3`。

这同时证明契约不是只照着假数据写的：假组织用于覆盖分支，真实组织用于校准形状。

## 6. 验收命令

| 检查项 | 命令 | 结果 |
| --- | --- | --- |
| 契约套件 | `pytest tests/contract -q` | `34 passed` |
| 全量测试 | `PYTHONPATH=src python -m pytest tests -q` | `655 passed, 4 skipped` |
| Lint | `ruff check .` | All checks passed |
| 格式 | `ruff format --check .` | 265 files already formatted |
| 类型 | `mypy` | Success: no issues found in 49 source files |
| 可追溯性 | `python tools/check_trace.py` | 功能点 84，MVP 50/50 |
| 文档一致性 | `python tools/check_docs.py --verify-count` | 655 passed / 4 skipped |
| CLI 示例 | `python tools/check_cli_examples.py` | 15 个子命令，27 + 6 条示例 |

跳过项仍为 3 条 Windows/PowerShell 专用用例与 1 条 `platoon.api` 已存在的自检。

## 7. 结论

- 审批与回放相关 HTTP 响应现在有可回放的 schema 快照，成功与错误路径都受默认 `pytest` 保护；
- 字段枚举与运行时常量绑定，新增状态/角色/错误码时不会静默漂移；
- 真实审批流的在线响应与回放后的 task 快照共用同一份契约；
- 本轮不修改业务行为、HTTP 路由、录制格式或错误码语义，不创建 tag，也不直接修改 `main`。
