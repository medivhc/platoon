# P3 CLI 产品化验收清单

本清单用于验收 P3（分支 `p2-cli-productization`，基线提交 `6b3ec9c`）的 CLI 产品化成果。
每一项都给出可复现命令与本次验收的实际结果；命令在仓库根目录执行，未安装时代码路径用
`PYTHONPATH=src`，安装后用 `platoon`。

> 验收环境：Linux x86_64、Python 3.13.7、20 核；`pyyaml 6.x`。
> 说明：本文是 P3 时点的验收记录，测试数量与版本号反映当时状态；阶段二及后续回放修复见
> [`p3-stage2.md`](p3-stage2.md)。
> 验收提交：P3 基线 `6b3ec9c`，性能优化后 `c277b9a`（CLI 行为不变）。

## 1. 门槛结果

| 门槛 | 命令 | 结果 |
| --- | --- | --- |
| 构建 | `python -m build --wheel` | 生成 `dist/platoon-0.0.1-py3-none-any.whl` |
| 测试 | `pytest -q` | P3 基线 `80 passed, 1 skipped`；当前 P4 分支 `84 passed, 1 skipped` |
| 测试（CI 模式） | `PLATOON_PENDING=xfail pytest -q` | 同上，全部通过，无 xfailed |
| Lint | `ruff check .` | `All checks passed!` |
| 格式 | `ruff format --check .` | 全部文件已格式化 |
| 类型 | `mypy` | P3 基线 `29 source files`；P4 含基准与新增测试后 `31 source files`，均无问题 |
| 可追溯性 | `python tools/check_trace.py` | MVP 覆盖 `32/32` |
| 安装冒烟 | 独立 venv 安装 wheel 后 `platoon --version` | `platoon 0.0.1`（退出码 0） |

## 2. 功能验收项

| # | 验收项 | 命令 / 操作 | 期望 | 实际 |
| --- | --- | --- | --- | --- |
| 1 | 控制台入口已声明 | 查看 `pyproject.toml` 的 `[project.scripts]` | `platoon = "platoon.cli:main"` | 一致；wheel 内 `entry_points.txt` 同样声明 |
| 2 | 版本与帮助 | `platoon --version`、`platoon --help` | 输出版本；帮助列出 `validate` / `run` | 通过 |
| 3 | 校验合法声明 | `platoon validate org.yaml` | 退出码 0，输出组织名、角色、知识、工作区 | 通过 |
| 4 | 校验非法声明 | `platoon validate bad.yaml` | 退出码 2，`invalid_org_spec`，说明缺字段 | `invalid_org_spec: 缺少必填字段 reports_to` |
| 5 | 一次下发并等待完成 | `platoon run ... --submit ... --wait 5 --json` | 退出码 0；任务 `succeeded`；带 `result` 与 `children` | `succeeded {'artifact': 'release-1'} ['t2']` |
| 6 | 导出录制 | 上一条命令加 `--export run.json` | JSON 含 `org`、`messages`、`task_events`、`model_calls`、`human_actions`、`version` | 6 个顶层键齐全；`messages 3 / task_events 7 / model_calls 6` |
| 7 | 等待超时 | `--wait 0.2 --wait-state succeeded` | 退出码 3，stderr 有 `timeout:`，仍导出录制 | 通过；`timeout-recording=yes` |
| 8 | 模型不可用 | 声明 `model: gpt-demo` 且不提供 provider | 退出码 2，`model_unavailable`，不启动组织 | 通过 |
| 9 | 脚本非法 | 脚本动作不在词表内 | 退出码 1，`cli_error`，指出非法回合 | 通过 |
| 10 | 交互式 shell 主要命令 | stdin 输入 `agents/tree/tasks/task/submit/budget/supervisor/publish/received/kb/violations/export/stop` | 命令均有输出，`stop` 后退出码 0 | `rc=0`，关键字段齐全 |
| 11 | wheel 安装后可用 | 独立 venv 安装 wheel，运行 `platoon validate` | 不依赖仓库源码即可运行 | 通过 |
| 12 | 非 TTY 输入 | `printf 'agents\nquit\n' \| platoon run org.yaml` | 退出码 0，输出 agent 列表 | 由 `tests/cli/test_cli.py` 覆盖并通过 |

## 3. 自动化覆盖

- `tests/cli/test_cli.py`：控制台入口声明、版本与帮助、合法/非法声明、`--submit` 闭环与录制、
  stdin 交互、非 scripted 模型拒绝。
- `tests/e2e/`：任务状态机、委派/交付/验收/打回、取消、预算、监督、录制回放、频道与共享知识。
- `tools/check_trace.py`：确认每个 MVP 功能点都有测试引用。

## 4. 不在 P3 范围

以下能力不属于本次 CLI 产品化验收，仍由后续工作项跟踪：

- 具体云模型适配器与密钥管理（W-50）；CLI 当前只内置 scripted 模型。
- Zenoh 通信层替换（W-52）；当前仍是进程内总线。
- 模板生成、对话式建组织等更高级 CLI 交互；W-53 已把现有 CLI 行为补成 `FEATURES.md` 第 15 节的
  F-CLI-001 ～ F-CLI-009，并补齐场景与用例，见 [`w53-cli.md`](w53-cli.md)。新增 CLI 功能点仍需先改
  `FEATURES.md` 并确认。

## 5. 结论

P3 的构建、检查、测试与 CLI 端到端路径全部通过，可以作为 P4 的基线。
