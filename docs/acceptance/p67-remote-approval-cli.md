# P67 · 顶层远程审批命令

**分支**：`p67-takeover`
**基线**：`origin/main@46817c9`（P66 合入后，`680 passed, 4 skipped`）
**日期**：2026-12-14
**范围**：把 P66 验收记录的 P66-05（顶层 CLI 没有 `takeover` 命令）补成可用的远程审批
命令，让运行中的 `platoon serve` 也能用 CLI 查询和接管审批任务。

## 1. 背景与目标

P66 走查确认：人工审批只能在 `platoon run` 的交互式 shell 里完成，或由外部系统直接调用
`POST /approvals/<id>/takeover`。长期运行在 `platoon serve` 里的组织因此缺少一条纯 CLI 的
审批路径，脚本和运维人员需要自己拼 `curl` 请求。

P67 的目标是补上这条路径，同时保持既有语义不变：

- `platoon approvals` 读取 `GET /approvals`，输出与服务端一致；
- `platoon takeover` 调用 `POST /approvals/<id>/takeover`，支持 `continue` / `deliver` / `cancel`；
- 服务地址与令牌可用命令行参数或环境变量提供；
- 服务端稳定错误码、原因与提示原样呈现，连接失败按本地错误处理；
- 不改变任务状态机、HTTP 路由、审批语义或错误码集合。

## 2. 命令面

| 命令 | 作用 | 关键参数 |
| --- | --- | --- |
| `platoon approvals` | 列出运行中服务的待审批任务 | `--url`、`--token`、`--timeout`、`--json` |
| `platoon takeover <id> <decision> [payload]` | 执行一次人工接管 | `--url`、`--token`、`--timeout`、`--json` |

默认值：

- `--url`：`PLATOON_API_URL`，否则 `http://127.0.0.1:8080`；只接受 `http` / `https` 根地址。
- `--token`：`PLATOON_API_TOKEN`，未设置时不发送鉴权头。
- `--timeout`：10 秒，必须是正数。

payload 规则：

- `continue` 必须带文本 payload，多个位置参数按空格拼接后作为给执行方的指示；
- `deliver` 必须带 payload，按 JSON 解析；标量或普通文本由服务端按既有语义包装成
  `{"value": ...}`；
- `cancel` 不接受 payload。

成功时 `--json` 输出服务端返回的任务快照或审批列表；人类可读输出给出任务 ID、状态、
审批原因和下一步 `takeover` 命令。错误路径：

| 场景 | 输出 | 退出码 |
| --- | --- | --- |
| `continue` / `deliver` 缺少 payload | `cli_error`，联网前失败 | `2` |
| 非 http(s) URL、非正 timeout、未知 decision | argparse 参数错误 | `2` |
| 未知任务 | `unknown_task` | `2` |
| 非待审批任务 | `invalid_state` | `2` |
| 终态重复接管 | `task_already_ended` | `2` |
| 错误令牌 | `unauthorized` | `2` |
| 服务未启动 / 地址不可达 | `cli_error` + 连接提示 | `1` |

## 3. 实现

- `src/platoon/remote.py`
  - 标准库 `urllib.request` 实现的轻量客户端；
  - `approvals()` 读取 `/approvals`，`takeover()` 提交 `{"decision", "payload"}`；
  - 服务端错误信封转成 `RemoteError`，保留 `error` / `reason` / `hint`；
  - 连接失败、超时、非 JSON 响应统一为 `cli_error`，不输出 traceback。
- `src/platoon/cli_commands.py`
  - `_cmd_approvals()`：JSON 输出整页，人类可读输出列表与 `takeover` 提示；
  - `_cmd_takeover()`：在联网前校验 payload，成功后输出快照或一行摘要。
- `src/platoon/cli_parser.py`
  - 新增 `--url` / `--token` / `--timeout` 共用参数；
  - `_server_url()` 只接受 http(s) 根地址；
  - 顶层帮助新增“远程审批”分组与两条示例。
- `src/platoon/cli.py`
  - 注册 `approvals` / `takeover` 分发；
  - `PlatoonError` 处理保留可选的 `hint`，让服务端提示直达 stderr。

HTTP 服务端与 `Org` 未修改，命令只是既有审批 API 的薄客户端。

## 4. 回归测试

新增 `tests/cli/test_cli_remote_approval.py`，12 条真实子进程用例：

| 用例 | 覆盖 |
| --- | --- |
| `test_F_CLI_011_approvals_lists_waiting_tasks` | JSON 列表、人类可读列表与 `takeover` 提示 |
| `test_F_CLI_011_approvals_says_when_nothing_is_waiting` | 空审批态 |
| `test_F_CLI_011_takeover_continue_resumes_the_task` | `continue` 后任务继续、根任务成功、审批清空 |
| `test_F_CLI_011_takeover_deliver_records_the_human_result` | `deliver` JSON 结果与父任务推进 |
| `test_F_CLI_011_takeover_deliver_wraps_scalar_payload` | 标量 payload 包装为 `{"value": ...}` |
| `test_F_CLI_011_takeover_cancel_closes_the_approval` | `cancel` 后任务取消、审批清空 |
| `test_F_CLI_011_takeover_requires_continue_and_deliver_payloads` | 缺少 payload 在联网前以退出码 2 失败 |
| `test_F_CLI_011_takeover_reports_server_contract_errors` | `unknown_task` / `invalid_state` / `unauthorized` |
| `test_F_CLI_011_takeover_on_terminal_task_reports_already_ended` | 终态重复接管 |
| `test_F_CLI_011_takeover_reports_an_unreachable_server` | 连接失败为 `cli_error`，无 traceback |
| `test_F_CLI_011_remote_defaults_come_from_environment` | `PLATOON_API_URL` / `PLATOON_API_TOKEN` 默认值 |
| `test_F_CLI_011_remote_arguments_are_validated` | URL / timeout / decision 参数校验 |

同时加强 `tests/cli/test_cli_ux.py` 的帮助分组与子命令示例断言。

## 5. 验证结果

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 全量测试 | `pytest tests -q` | 692 passed, 4 skipped |
| 远程审批回归 | `pytest tests/cli/test_cli_remote_approval.py -q` | 11 passed |
| CLI 测试 | `pytest tests/cli -q` | 241 passed |
| Lint | `ruff check .` | 通过 |
| 格式 | `ruff format --check .` | 通过 |
| 类型 | `mypy` | 通过 |
| 可追溯性 | `python tools/check_trace.py` | MVP 51/51 |
| 文档计数 | `python tools/check_docs.py --verify-count` | 通过，692 passed / 4 skipped |
| CLI 示例 | `python tools/check_cli_examples.py` | 17 个子命令，32 条示例，8 条顶层示例 |
| 构建 | `python -m build` | 通过 |
| 发布物 | `python scripts/verify_artifact.py` | 通过 |

## 6. 边界与说明

- 命令只面向运行中的 `platoon serve`；`platoon run --submit --wait` 退出后进程内任务不保留，
  仍需交互式 shell 或改用 `serve`。
- 不新增远程任务提交/查询命令；本轮只补审批的查询与接管。
- `cancel` 不需要 payload，额外 payload 会被忽略，避免把 `continue` 的指示误传给取消操作。
- 未改变服务端权限模型：HTTP 仍使用共享令牌与默认成员身份；按成员身份鉴权属于后续工作。
- `--url` 只接受服务根地址，不支持路径前缀；服务默认监听 `127.0.0.1`。

## 7. 结论

P66-05 已闭环：运行中的 HTTP 渠道现在有与 shell 等价的 CLI 审批入口，且错误码、退出码与
服务端响应保持一致。原有 `run` 交互式 shell、`Org.takeover()` 与 HTTP 路由行为不变。
