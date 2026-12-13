# P33 CLI 契约收紧：错误码目录验收

- 分支：`p33-cli-contract`（已 rebase 到 `origin/main@2793cf7`，版本 `1.1.0`）
- 日期：2026-12-13
- 环境：Linux x86_64；Python 3.12.11；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过**。`platoon errors` 成为唯一对外错误码目录，CLI 退出码与 HTTP 状态映射由目录派生，
  用户指南 6.6 与目录逐项一致；全量 `570 passed, 4 skipped`，lint / 类型检查 / 追溯 / 文档检查全绿。

## 1. 背景与目标

P34 把每个契约错误码的修复提示补齐，P42 固定了退出码与 stderr 格式，但“错误码有哪些、各自走哪个
退出码、HTTP 用到什么状态码”仍分散在三处：`errors.py` 的常量与 `CONTRACT_ERROR_CODES`、
`cli_common.py` 的退出码常量、`httpapi.py` 的 `_STATUS_BY_CODE`，以及用户指南里的人工表格。
新增错误码时任何一处漏改都不会被测试发现，成员/HTTP 错误码的 `contract` 归属也不清楚。

P33 的目标：

1. 用一份目录登记全部对外错误码的分类、退出码、HTTP 状态码与说明；
2. 新增 `platoon errors [--category] [--json]`，让人和脚本都能查询，字段稳定；
3. CLI 退出码与 HTTP 状态映射从目录派生，删除重复的手工映射；
4. 用户指南给出同一份目录表，并由测试守住目录、映射、文档三方一致。

## 2. 改动

| 文件 | 改动 |
| --- | --- |
| `FEATURES.md` | 新增 F-CLI-010“错误码目录” |
| `docs/specs/cli-scenarios.md` | 新增 F-CLI-010-a ～ e 五个场景 |
| `src/platoon/errors.py` | 新增 `ErrorSpec` / `ERROR_CATALOG` / `ERROR_CATEGORIES`；`CONTRACT_ERROR_CODES` 由目录派生；新增 `exit_code_for` / `http_status_for`；退出码常量迁到这里 |
| `src/platoon/cli_common.py` | 退出码改为从目录 re-export；错误提示表不变 |
| `src/platoon/cli.py` | `PlatoonError` 的退出码改由 `exit_code_for` 决定；注册 `errors` 子命令 |
| `src/platoon/cli_parser.py` | 新增 `platoon errors` 与 `--category` / `--json`；帮助新增“契约”分组与示例 |
| `src/platoon/cli_commands.py` | 新增 `_cmd_errors`，输出人类可读目录或稳定 JSON |
| `src/platoon/httpapi.py` | `_STATUS_BY_CODE` 改为从目录派生，删除重复映射 |
| `tests/cli/test_cli_error_catalog.py` | 11 条用例：目录完整性、顺序、退出码、HTTP 映射、提示、CLI 输出、分类筛选、未知分类、用户指南一致性、可发现性 |
| `docs/USER-GUIDE.md` | 新增 6.6 错误码目录（33 行表）；6.3 / 6.5 / 7.4 同步；测试计数与功能点计数刷新 |
| `README.md` | 命令速查、故障排查与计数同步 |
| `docs/VISION.md` | 功能点计数 84 / MVP 50 |
| `CHANGELOG.md` | Unreleased 新增 P33 条目 |

## 3. 错误码目录

`platoon errors` 输出 33 个错误码，按固定分类顺序排列（P57 合入后新增
`method_not_allowed` / `internal_error` 两个 `channel` 码，v1.2.0 目录为 35 个）：

| 分类 | 数量 | 示例 |
| --- | --- | --- |
| `spec` | 1 | `invalid_org_spec` |
| `model` | 1 | `model_unavailable` |
| `task` | 6 | `invalid_state`、`unknown_task`、`rate_limited` |
| `knowledge` | 2 | `kb_not_found`、`kb_not_owner` |
| `tool` | 4 | `file_not_found`、`outside_workspace` |
| `recording` | 2 | `invalid_recording`、`replay_diverged` |
| `channel` | 3 | `invalid_request`、`unauthorized`、`not_found` |
| `member` | 11 | `permission_denied`、`last_owner`、`invitation_expired` |
| `cli` | 3 | `timeout`、`interrupted`、`cli_error` |

其中 `scope=contract` 的 30 个错误码由 `PlatoonError` 抛出，构成 `CONTRACT_ERROR_CODES`；
`scope=cli` 的 3 个是 CLI 进程自身的稳定输出。`file_not_found` 走本地错误退出码 `1`，
`timeout` / `interrupted` 分别是 `3` / `130`，其余契约错误码为 `2`。

`--json` 的每一项固定为：

```json
{
  "code": "rate_limited",
  "category": "task",
  "exit_code": 2,
  "http_status": 429,
  "scope": "contract",
  "summary": "外部请求超过组织声明的限流阈值"
}
```

## 4. 守护用例

| 关注点 | 用例 |
| --- | --- |
| 所有 `ERR_*` 常量都登记 | `test_F_CLI_010_a_catalog_lists_every_error_constant` |
| 字段完整、分类分组、顺序稳定 | `test_F_CLI_010_a_catalog_entries_are_complete_and_stable` |
| 退出码按 scope 收敛 | `test_F_CLI_010_a_contract_codes_use_contract_exit_codes` |
| HTTP 状态码与目录一致 | `test_F_CLI_010_a_http_statuses_come_from_the_catalog` |
| 每个错误码都有提示 | `test_F_CLI_010_a_every_catalog_code_has_a_hint` |
| 文本目录覆盖全部错误码 | `test_F_CLI_010_a_errors_command_lists_every_code` |
| `--json` 字段与顺序稳定 | `test_F_CLI_010_b_errors_json_has_a_stable_shape` |
| 分类筛选 | `test_F_CLI_010_c_category_filter_matches_json` |
| 未知分类是参数错误 | `test_F_CLI_010_d_unknown_category_is_a_parameter_error` |
| 用户指南表格与目录一致 | `test_F_CLI_010_e_user_guide_catalog_matches_registry` |
| 顶层与子命令帮助可发现 | `test_F_CLI_010_e_errors_command_is_discoverable` |

## 5. 验证

```bash
pytest -q
# 570 passed, 4 skipped

ruff check .
# All checks passed!

ruff format --check .
# 235 files already formatted

mypy
# Success: no issues found in 47 source files

python tools/check_trace.py
# 功能点 84 个，其中 MVP 50 个；已有测试覆盖的 MVP：50/50

python tools/check_docs.py --verify-count
# 文档一致性通过：15 个子命令，测试计数 570 passed / 4 skipped

python tools/check_cli_examples.py
# CLI 示例检查通过：15 个子命令，27 条子命令示例，6 条顶层示例

python tools/check_version.py
# version: 1.1.0
```

4 个跳过项仍为 3 条 Windows/PowerShell 专用用例与 1 条“`platoon.api` 已存在”的自检。

## 6. 边界

- 不改变任何既有错误码的字面量、stderr 两行格式或 `--json` 成功输出结构。
- `platoon errors` 只做只读查询，不需要组织声明、录制目录或启动组织。
- 错误提示文案仍不承诺稳定，脚本应匹配 `code`；需要退出码/HTTP 状态时用 `platoon errors --json`。
- 本次不新增业务错误码，只把既有错误码收口到同一目录。
