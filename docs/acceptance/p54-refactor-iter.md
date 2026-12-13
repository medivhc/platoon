# P54 最大模块拆分（并行重构迭代）

- 分支：`p54-refactor-iter`
- 基线：`origin/main@8d5d695`（含 P52 回放稳定性扩展）
- 日期：2026-12-13
- 环境：Linux x86_64 / Python 3.12（uv 管理）
- 结论：**通过**。`src/platoon/cli.py` 从 1277 行拆成入口 + 四个职责模块，
  行为与公开导入保持兼容；全量测试 `541 passed, 4 skipped`。

## 1. Top3 大文件（重构前）

| # | 文件 | 行数 |
| ---: | --- | ---: |
| 1 | `src/platoon/cli.py` | 1277 |
| 2 | `src/platoon/membership.py` | 1220 |
| 3 | `src/platoon/org.py` | 761 |

本轮选择最大的 `cli.py`。它同时承担参数解析、输入校验、命令实现、交互 shell、
错误提示、渲染和入口分发，职责过多，后续增加命令时冲突面也最大。

## 2. 拆分结果

| 模块 | 职责 | 行数 |
| --- | --- | ---: |
| `src/platoon/cli.py` | 入口、`run` 命令、向后兼容 re-export | 235 |
| `src/platoon/cli_common.py` | 退出码、错误提示、渲染、脚本加载、等待与审计过滤等共享工具 | 359 |
| `src/platoon/cli_parser.py` | argparse 构建与输入类型校验 | 403 |
| `src/platoon/cli_commands.py` | 除 `run` 外的子命令实现 | 250 |
| `src/platoon/cli_shell.py` | 交互式 shell 与内置命令分发 | 208 |

`cli.py` 体积下降约 82%，各模块可以独立阅读和测试。

### 兼容性处理

- `cli.py` 继续 re-export 原有函数、常量与 `ScriptedFileModel`，测试和工具里的
  `import platoon.cli as cli` / `from platoon.cli import _build_parser` 不需要改。
- `main()` 与 `_cmd_run()` 保留在 `cli.py`，让既有 `monkeypatch.setattr(cli, "_repl", ...)`
  的测试语义不变；`run` 的非交互路径仍从 `cli` 模块查找 `_repl`。
- 模块加载仍然不导入 `org` / `api` / YAML 等重模块，保留原有启动路径优化。

## 3. 验证

```bash
PLATOON_PENDING=xfail pytest tests/ -q
# 541 passed, 4 skipped

ruff check .
ruff format --check .
mypy
# 全绿

python -m build
# platoon-1.1.0 sdist/wheel

python tools/check_trace.py
# MVP 49/49

python tools/check_docs.py --verify-count
# 文档一致性通过：14 个子命令，测试计数 541 passed / 4 skipped

python tools/check_cli_examples.py
# 14 个子命令，24 条子命令示例，5 条顶层示例

python tools/check_version.py
# version: 1.1.0
```

## 4. 附带修复

`README.md` 的 P51 历史索引行含有 `530 passed / 4 skipped` 字样，被
`tools/check_docs.py` 当成当前计数，导致基线 `main` 上文档检查红测。本次改为
“同步当时的测试计数（530 通过 / 4 跳过）”，不改变历史事实，也不影响当前计数。

## 5. 边界

- 只做结构拆分，不改变 CLI 参数、输出、退出码或运行时行为。
- 未改动 `membership.py` / `org.py`；它们仍是后续可独立重构的候选。
- 如果后续要拆 `membership.py`，建议优先分离“成员/邀请模型”和“持久化/审计锁”，
  避免把权限矩阵与文件锁混在同一模块。
