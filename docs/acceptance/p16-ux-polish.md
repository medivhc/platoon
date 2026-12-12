# P16 CLI 用户体验打磨验收

- 分支：`p16-ux-polish`（rebase 后基线 `main@3140f13`；原始开发基线 `main@971ab21`）
- 日期：2026-12-12
- 环境：Linux 5.15 x86_64；Python 3.13.7；pytest 9.2.0
- 结论：**通过**。帮助信息已分组并附示例，错误信息带可执行修复建议，退出码收敛为常量，
  `src/` 之外只更新文档与测试；产品行为（命令、输出结构、退出码取值）保持兼容。

## 1. 变更范围

| 文件 | 变更 |
| --- | --- |
| `src/platoon/cli.py` | 退出码常量 `EXIT_*`；帮助分组与子命令示例；错误 `提示：...`；参数错误统一指向 `--help` |
| `tests/cli/test_cli_ux.py` | 新增 11 个用例：分组帮助、示例、错误建议、参数错误、超时建议、shell 提示、JSON 输出保持纯净 |
| `docs/specs/cli-scenarios.md` | 补充 F-CLI-009-c（分组帮助与示例）、F-CLI-009-d（参数错误指向帮助） |
| `FEATURES.md` | F-CLI-009 补充帮助分组与可操作错误承诺 |
| `docs/USER-GUIDE.md` | 6.3 节补充 `--help` 分组、示例与 `提示：` 行为 |
| `docs/QUICKSTART.md` | 错误路径示例补充提示行与帮助入口 |
| `CHANGELOG.md` | Unreleased 增加 CLI 用户体验改进条目 |
| `README.md`、`docs/USER-GUIDE.md` | 测试计数同步为 rebase 后实测的 `349 passed, 4 skipped` |

未修改工作流、声明格式、录制格式或任何已有命令的退出码取值。

## 2. 对用户可见的变化

### 2.1 分组帮助与示例

```text
$ platoon --help
命令分组：
  组织与任务
    validate   校验组织声明
    run        启动组织，可选下发任务并等待
  录制与回放
    replay     确定性回放一份录制
    compare    用同一份录制对比配置变更的影响
  渠道
    serve      启动 HTTP / webhook 渠道

示例：
  platoon validate examples/org.yaml
  platoon run examples/org.yaml --script script.yaml --submit "交付登录功能" --to pm --wait 10
  ...

退出码：
  0   成功
  1   本地/IO 错误（例如文件不存在、脚本格式错误）
  2   契约/参数错误（例如非法声明、非法录制、参数缺失）
  3   等待超时
  130 人工中断
```

每个子命令（`validate` / `run` / `replay` / `compare` / `serve`）的 `--help` 末尾都有两到
三条可直接运行的示例；交互式 shell 的 `help` 也按“查询 / 人工操作 / 录制 / 退出”分组。

### 2.2 可操作的错误信息

错误仍以稳定错误码开头，第二行给出修复建议；`--json` 模式下 stdout 保持为空：

```text
$ platoon validate bad.yaml
invalid_org_spec: 缺少必填字段 reports_to
提示：检查组织声明的必填字段与角色引用，可先运行 `platoon validate <spec>` 预检。

$ platoon replay missing.json
cli_error: [Errno 2] No such file or directory: 'missing.json'
提示：检查路径是否正确，或先用 `platoon run ... --export <path>` 生成录制。

$ platoon run
usage: platoon run ...
platoon run: 参数错误：the following arguments are required: spec
提示：运行 `platoon run --help` 查看用法与示例。
```

`invalid_recording`、`replay_diverged`、`model_unavailable`、`unknown_agent`、`unknown_task`、
`kb_not_found`、`task_already_ended`、`tool_not_allowed`、`timeout`、`interrupted` 以及交互
shell 的用法错误都有对应建议；脚本格式错误会给出最小示例。

### 2.3 退出码规范化

`EXIT_OK` / `EXIT_LOCAL_ERROR` / `EXIT_CONTRACT_ERROR` / `EXIT_TIMEOUT` /
`EXIT_INTERRUPTED` 集中在 `cli.py`，所有命令与参数错误统一复用；取值保持
`0/1/2/3/130`，与 F-CLI-009 契约一致。

## 3. 质量门槛

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 全量测试 | `pytest tests/ -q` | `349 passed, 4 skipped` |
| CI 模式 | `PLATOON_PENDING=xfail pytest -q` | `349 passed, 4 skipped` |
| CLI 重复运行 | `pytest -q tests/cli` × 5 | 每次全绿 |
| Lint | `ruff check .` | `All checks passed!` |
| 格式 | `ruff format --check .` | `184 files already formatted` |
| 类型 | `mypy` | `Success: no issues found in 40 source files` |
| 可追溯性 | `python tools/check_trace.py` | 83 个功能点，MVP 49/49 |
| 版本一致 | `python tools/check_version.py` | `version: 1.0.0` |
| 构建 | `python -m build` | sdist + wheel 成功 |

跳过的 4 项均为预期：3 个 Windows/PowerShell 专用脚本用例（Linux 由用户旅程覆盖），
以及 `tests/harness_selftest/test_harness.py` 的“`platoon.api` 已存在”自检。

## 4. 兼容性说明

- 成功输出、`--json` 字段与既有错误码未变；新增提示只写 stderr，不污染 stdout。
- `compare` 有差异仍返回 `0`；录制非法仍是 `invalid_recording` + `2`。
- 参数错误仍返回 `2`，只是文案改为中文并附带帮助入口。
- 回放、HTTP 服务、录制格式与组织运行时未改动。
