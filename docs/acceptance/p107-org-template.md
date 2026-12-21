# P107 · 从模板生成组织声明（F-ORG-005）

- 分支：`p106-next`（基于 `origin/main@df10d65`，rebase 到最新 `origin/main` 后保留全部代码与测试改动）
- 日期：2026-12-21
- 类型：组织模板生成子命令契约、错误路径、TDD 与文档同步
- 范围：`platoon template --list`、`platoon template <模板名>`、`--output` / `--force` / `--json`、参数与 IO 错误契约
- 功能点：`F-ORG-005` 从模板生成组织声明 [V2]

## 1. 能力说明

新增顶层子命令 `platoon template`（挂在“组织与任务”分组），把 `FEATURES.md` 的 `F-ORG-005`
落成可执行的 CLI 契约：

- `platoon template --list`：列出全部内置模板名称、简介、角色与用法；`--json` 输出
  `{"templates": [...]}`，条目按模板名升序，字段含 `name` / `title` / `description` / `org` / `roles`。
- `platoon template <模板名>`：把内置模板渲染为确定性的 YAML 组织声明并写到 stdout，重复执行
  逐字节一致。当前内置 `software-team`（“软件小队”）：
  - `pm`：无上级，`budget: 10000`，`model: scripted`；
  - `dev`：上级 `pm`，工具 `read_file` / `write_file` / `run_tests`，`budget: 10000`，`model: scripted`；
  - `qa`：上级 `pm`，工具 `read_file` / `run_tests`，`budget: 10000`，`model: scripted`。
- `--output <路径>`：把声明写入文件，不自动创建父目录；目标文件已存在时默认拒绝并提示 `--force`，
  加 `--force` 才覆盖；成功的人类可读输出包含写入路径与“已生成”。
- `--json`：生成时输出稳定摘要，字段集合恰为
  `template` / `org` / `roles` / `output` / `content`；未指定 `--output` 时 `output` 为 `null`，
  `content` 为声明全文。
- 顶层帮助命令分组加入 `template`，并补充顶层示例；子命令 `--help` 提供 `--list` 与
  `--output org.yaml` 两条可解析示例。

生成结果只包含声明文本，不启动组织、不调用模型、不写录制；用户可按需修改组织名、职责、预算
与工具后再执行 `platoon validate` 和 `platoon run`。

## 2. 校验与错误契约

| 场景 | 输入 | 结果 |
| --- | --- | --- |
| 缺少模板名 | `platoon template` | 退出码 `2`；stdout 为空；stderr 为子解析器的 `参数错误：...` + 指向 `platoon template --help`，不生成文件 |
| 未知模板名 | `platoon template no-such-template` | 同上，错误信息列出可用模板，不生成文件 |
| `--list` 混用 | `platoon template --list --output org.yaml`、`platoon template software-team --list` | 同上，不生成文件 |
| 无 `--output` 时 `--force` | `platoon template software-team --force` | 同上参数错误，不写 stdout |
| 目标已存在 | `--output` 指向已有文件且未加 `--force` | 退出码 `1`；stdout 为空；stderr 为 `cli_error: ...` + `提示：... --force ...`；原文件内容不变；无 traceback |
| 目标为目录 | `--output` 指向目录 | 退出码 `1`；`cli_error: 目标路径是一个目录：...` + `提示：...`；无 traceback |
| 父目录不存在 | `--output missing/org.yaml` | 退出码 `1`；`cli_error: 无法写入组织声明：...` + `提示：...`；不自动创建父目录；无 traceback |
| 强制覆盖 | 已有文件 + `--force` | 退出码 `0`；覆盖为模板声明；人类可读输出含路径与“已生成”；`--json` 摘要 `content` 与文件一致 |

模板声明 `software-team` 通过 `platoon validate <file> --json`，摘要中的 `org`、`roles` 与
`effective_models` 均与模板一致；修改组织名与预算后的声明同样可校验并通过 scripted 回合脚本
`platoon run --submit ... --wait 5 --export ... --json` 运行到 `succeeded`，导出录制可被
`platoon replay <recording> --json` 确定性回放且 `verified` 为 `true`。

未新增错误码：参数组合与未知模板走 argparse 参数错误（退出码 `2`），文件系统问题复用
`cli_error`（退出码 `1`）及已有 `提示：` 约定；`platoon errors` 目录与 HTTP 边界不变。

## 3. 测试与自查

新增 `tests/cli/test_org_template.py`（`@pytest.mark.feature("F-ORG-005")`、`@pytest.mark.v2`），
全部通过真实 `python -m platoon` 子进程执行：

| 用例 | 场景 | 关键断言 |
| --- | --- | --- |
| `test_F_ORG_005_a_list_shows_builtin_software_team_template` | F-ORG-005-a | 人类可读列出 `software-team` / “软件小队” / `pm` / `dev` / `qa`；JSON 仅含 `templates` 且按名排序 |
| `test_F_ORG_005_b_stdout_generation_is_valid_and_deterministic` | F-ORG-005-b | 两次输出逐字节一致、以换行结尾；YAML 角色、汇报关系、工具与模型正确；`validate --json` 成功 |
| `test_F_ORG_005_c_output_writes_file_and_requires_force_to_overwrite` | F-ORG-005-c | `--output --json` 摘要与文件一致；已有文件默认拒绝且原文件不变；`--force` 覆盖成功；人类可读输出含路径与“已生成” |
| `test_F_ORG_005_d_generated_spec_can_be_edited_and_run` | F-ORG-005-d | 修改组织名/预算后校验成功；`run --submit --wait 5 --export --json` 任务 `succeeded`；`replay --json` 的 `verified` 为 `true` |
| `test_F_ORG_005_e_invalid_invocations_are_parameter_errors`（4 组参数化） | F-ORG-005-e | 缺模板名、未知模板、`--list --output`、模板名 + `--list` 均退出 `2`、stdout 为空、提示 `platoon template --help`、无 traceback、不生成文件 |
| `test_F_ORG_005_f_output_errors_are_actionable_local_errors` | F-ORG-005-f | `--output` 指向目录或缺失父目录均退出 `1`、`cli_error` + `提示：`、无 traceback、不创建父目录 |
| `test_F_ORG_005_g_json_generation_reports_summary_and_content` | F-ORG-005-g | `--json` 字段集合恰为 5 个、`output` 为 `null`、`content` 可解析为 `org: software-team` |

TDD 与反向自查记录：

- 先提交 `FEATURES.md` 行为契约与 `docs/specs/org-template-scenarios.md`，再运行未实现的
  `tests/cli/test_org_template.py`：10 条全部因 `template` 子命令不存在/参数错误提示指向顶层
  而失败（`10 failed in 1.65s`），确认红灯原因后提交用例，再实现最少代码使 10 条通过
  （`10 passed in 1.25s`）。
- 反向自查一（红灯阶段）：未注册 `template` 子命令时 10 条全部失败，确认断言打在真实命令路径
  而不是内存桩上。
- 反向自查二：临时去掉已有文件保护（改为直接写入覆盖）后运行
  `tests/cli/test_org_template.py::test_F_ORG_005_c_output_writes_file_and_requires_force_to_overwrite`，
  立即在“原文件保持不变”断言失败；恢复保护后重新通过，确认 `--force` 保护真实生效。

## 4. 文档与示例同步

- `FEATURES.md`：补充 `F-ORG-005` 对外行为契约；`docs/specs/org-template-scenarios.md`：新增
  F-ORG-005-a ～ g 的 Given / When / Then 场景。
- `src/platoon/cli_parser.py`：顶层帮助“组织与任务”分组加入 `template` 与顶层示例；子命令
  `--help` 含 `--list` 与 `--output org.yaml` 两条示例。
- `README.md`：状态计数更新为 `911 passed, 6 skipped`，CLI 命令速查块与命令表加入 `template`，
  验收索引与 P107 验收记录追加本记录入口。
- `docs/USER-GUIDE.md`：30 秒验证与能力边界计数更新；6.3 CLI 示例加入模板列表/生成；新增
  `template` 行为说明；能力边界“已实现”补组织模板，并从“尚未实现”移除模板生成。
- `CHANGELOG.md`：`[Unreleased]` 新增 P107 组织模板生成条目并同步当前基线计数。
- `docs/ROADMAP.md`：当前基线计数同步，末尾追加 P107 分节（目标、非目标、执行结果）。

## 5. 最终验证结果（2026-12-21）

- `PYTHONPATH=src uv run --no-sync -p 3.12 python -m pytest tests/ -q`：
  `911 passed, 6 skipped in 117.48s (0:01:57)`
- `PYTHONPATH=src uv run --no-sync -p 3.12 python tools/check_docs.py --verify-count`：
  通过（18 个子命令，测试计数 `911 passed / 6 skipped`）
- `python3 tools/check_cli_examples.py`：通过（18 个子命令，34 条子命令示例，9 条顶层示例）
- `python3 tools/check_health.py`：通过（47 个模块，最大 `httpapi.py` 964 行，上限 1000）
- `python3 tools/check_trace.py`：通过（89 个功能点，MVP 覆盖 `51/51`）；`--all` 输出中
  `F-ORG-005` 已从“尚无测试的功能点”列表消失（其余尚未实现的 V2 / 后续功能点仍会列出）
- 针对性回归：`tests/tools/test_check_docs.py tests/cli/test_cli_usage_examples.py tests/cli/test_cli_ux.py tests/cli/test_cli_exit_contract.py tests/cli/test_cli_error_catalog.py tests/cli/test_org_template.py`：
  `92 passed in 9.35s`
- `git diff --check`：通过
- 本环境未安装 `ruff` 与 `mypy`，未执行这两项检查，不伪造结果。

## 6. 边界

本轮只新增内置组织声明模板读取/渲染与 `platoon template` 子命令及其文档、测试；不实现对话式
生成组织声明（F-ORG-006）、运行中增删角色（F-ORG-004）或自定义模板拉取；不改既有子命令语义、
任务状态机、HTTP 路由、错误码目录、录制格式、依赖或版本号，不创建 tag。
