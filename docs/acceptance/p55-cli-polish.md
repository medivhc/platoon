# P55 CLI 拆分回归与子命令冒烟

- 分支：`p55-cli-polish`
- 基线：`origin/main@4520b65`（P54 CLI 模块拆分已合入）
- 日期：2026-12-13
- 范围：验证 P54 拆分后的模块健康度，补齐全部 CLI 子命令的成功路径冒烟。

## 1. 模块健康检查

### 1.1 无循环 import

对 `src/platoon/*.py` 的本地 import 做 AST 图扫描（函数体内的延迟 import 也计入）：

- 32 个模块、99 条本地依赖边；
- 深度优先搜索未发现环；
- `cli.py` 只依赖 `cli_parser` / `cli_common` / `cli_commands` / `cli_shell`，
  后三者之间没有反向依赖，也没有回到 `cli.py`。

新增 `tests/cli/test_cli_module_health.py::test_platoon_modules_have_no_local_import_cycles`
把该结论固定为回归；后续新增模块若形成环，测试会打印完整环路。

### 1.2 无残留死代码

对 `cli_common` / `cli_parser` / `cli_commands` / `cli_shell` 的模块级私有
函数、类与常量做全仓引用扫描，并与 vulture（min-confidence 80）交叉核对：

- 未发现未被引用的私有定义；
- vulture 只报告两个 `next_turn(role, observation)` 的 `observation` 参数未使用；
  这是模型接口要求保留的位置参数，已按惯例改名为 `_observation`，减少误报。
- `cli.py` 的 `__all__` 仍保留 P54 承诺的向后兼容 re-export，不作为死代码删除。

新增 `test_cli_split_modules_have_no_unreferenced_private_definitions` 固定该检查。

### 1.3 附带修复：P52 临时目录用例的全局 `/tmp` 竞争

全量运行时 `test_replay_and_compare_clean_up_temporary_directories` 曾偶发失败：
它扫描共享 `/tmp` 的 `platoon-replay-*` / `platoon-compare-*`，同一主机上其他
worktree/测试进程的并发清理会改变集合。现在用 `monkeypatch` 把
`tempfile.tempdir` 指向本用例的隔离目录，只比较本用例创建的临时目录。

## 2. 子命令集成冒烟

新增 `tests/cli/test_cli_subcommand_smoke.py`，全部通过真实子进程
`python -m platoon` 执行，并与 `_build_parser()` 的子命令集合交叉断言：

| 子命令 | 冒烟路径 |
|---|---|
| `validate` | 校验成员组织声明并读取 JSON `org` |
| `run` | 用 demo org/turns 下发任务并等待 `succeeded` |
| `replay` | 回放 `examples/demo/run.json`，断言 `verified=true` |
| `compare` | 对比同一录制，断言 `changed=false` |
| `serve` | 临时端口启动，探测 `/health` 后终止 |
| `members` | 读取 seed 成员并断言 alice/bob/carol |
| `invitations` | 读取空邀请列表 |
| `invite` | 邀请 dave 并解析 token |
| `accept` | 用 invite 返回的 token 接受邀请 |
| `revoke` | 邀请 erin 后撤销其 token |
| `remove` | 移除 carol 并断言返回成员名 |
| `role` | 将 bob 改为 member 并断言角色 |
| `audit` | 以 owner alice 读取审计列表 |
| `permissions` | 读取角色权限矩阵 |

原有的 `--help`、缺参、退出码和示例可执行性测试继续保留；P55 新增的是每个
子命令至少一条真实成功路径，避免拆分后只验证 parser 或 help 文本。

## 3. 验证

```bash
PLATOON_PENDING=xfail PYTHONPATH=src pytest tests -q
# 551 passed, 4 skipped

ruff check .
ruff format --check .
mypy
python tools/check_trace.py
python tools/check_version.py
python tools/check_docs.py --verify-count
python tools/check_cli_examples.py
```

跳过项为 3 条 Windows/PowerShell 专用用例与 1 条 `platoon.api` 自检。
