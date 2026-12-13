# P48 CLI 子命令示例验收（并行文档迭代）

- 分支：`p48-docs-iter`
- 基线：`origin/main@78077b4`（先 rebase；含 P47/P48 既有示例校验）
- 日期：2026-12-13
- 环境：Linux x86_64 / Python 3.12.16
- 结论：**通过**。14 个子命令的 `--help` 示例与 `platoon --help` 顶层示例都指向仓库内真实文件，
  `24` 条子命令示例 + `5` 条顶层示例可解析；全部可运行子命令示例用真实子进程执行通过。
  本轮补顶层示例校验与更多执行覆盖，新增 1 条测试，测试计数 `528 → 529 passed, 4 skipped`。

## 1. 目标与口径

本轮只做文档/示例迭代，不改产品行为：

1. 每个 CLI 子命令的 `--help` 至少有一条可复制的示例；
2. 示例中的组织、脚本、录制路径必须真实存在，参数必须能被 argparse 接受；
3. 能非阻塞执行的示例要实际跑通，并检查关键输出；
4. 校验入口同时接入本地脚本与 CI，防止后续示例漂移。

## 2. 示例清单

`python tools/check_cli_examples.py` 输出：

```text
CLI 示例检查通过：14 个子命令，24 条子命令示例，5 条顶层示例
```

| 子命令 | 示例数 | 示例引用的真实文件 |
| --- | --- | --- |
| `validate` | 2 | `examples/demo/org.yaml`、`examples/tutorial/hello-org.yaml` |
| `run` | 2 | `examples/demo/org.yaml` + `turns.yaml`、`examples/tutorial/hello-org.yaml` + `hello-turns.yaml` |
| `replay` | 2 | `examples/demo/run.json` |
| `compare` | 2 | `examples/demo/run.json`、`examples/demo/org.yaml` |
| `serve` | 2 | `examples/demo/org.yaml` + `turns.yaml`、`examples/demo/team-org.yaml` |
| `members` | 3 | `examples/demo/team-org.yaml` |
| `invitations` | 2 | `examples/demo/team-org.yaml` |
| `invite` | 2 | `examples/demo/team-org.yaml` |
| `accept` | 1 | `examples/demo/team-org.yaml` + `inv_xxx` |
| `revoke` | 1 | `examples/demo/team-org.yaml` + `inv_xxx` |
| `remove` | 1 | `examples/demo/team-org.yaml` |
| `role` | 1 | `examples/demo/team-org.yaml` |
| `audit` | 2 | `examples/demo/team-org.yaml` |
| `permissions` | 1 | `examples/demo/team-org.yaml` |

`inv_xxx`、`recordings` 是占位值：前者需要替换成 `invite` 返回的 token，后者由用户指定
录制目录；这不影响 `--help` 的可读性，实际执行用例会替换为临时目录与真实 token。

### 2.1 顶层帮助示例

`platoon --help` 末尾的 5 条示例现在也纳入同一套校验：

```text
platoon validate examples/demo/org.yaml
platoon run examples/demo/org.yaml --script examples/demo/turns.yaml --wait 10
platoon replay examples/demo/run.json --json
platoon compare examples/demo/run.json --org examples/demo/org.yaml
platoon serve examples/demo/org.yaml --script examples/demo/turns.yaml --port 8080
```

检查器会拆出子命令、交给对应 argparse 子解析器，并校验 `examples/` 路径是否存在。

## 3. 可执行性验证

### 3.1 只读示例

```bash
$ python -m platoon validate examples/demo/org.yaml
{"org": "demo", "roles": ["pm", "dev", "qa"], ...}

$ python -m platoon validate examples/tutorial/hello-org.yaml --json
{"org": "hello", "roles": ["dev"], "members": [], "knowledge": [], "workspace": null}

$ python -m platoon replay examples/demo/run.json --json
"verified": true

$ python -m platoon replay examples/demo/run.json --task t1
t1:
  state: succeeded

$ python -m platoon compare examples/demo/run.json --json
"changed": false

$ python -m platoon compare examples/demo/run.json --org examples/demo/org.yaml --json
"changed": false
"differences": []
```

### 3.2 `run` 示例端到端

`run --help` 的示例省略了 `--submit`，因此不会等待人工任务；测试在临时目录追加
`--record-dir` 与 `--export` 后执行：

```bash
$ python -m platoon run examples/demo/org.yaml \
    --script examples/demo/turns.yaml \
    --submit "交付登录功能" --acceptance "可以登录" --to pm --wait 10
state: succeeded
result:
  artifact: release-1
```

测试随后对导出的录制执行 `replay --task t1 --json`，断言 `"verified": true`。

### 3.3 成员链路示例按顺序执行

`members` / `invite` / `accept` / `role` / `audit` / `revoke` / `remove` 单独看都可复制，
但存在先后依赖。测试在同一个临时 `--record-dir` 下按真实用户顺序执行：

| 步骤 | 示例 | 关键假设/输出 |
| --- | --- | --- |
| 1 | `members ... --query ali --as alice --json` | 初始化名册，返回 `alice` |
| 2 | `members ... --record-dir recordings` | 无筛选时返回成员映射（`name: alice`） |
| 3 | `members ... --role admin --limit 20 --offset 0 --json` | 只返回 admin 角色 |
| 4 | `invite ... dave --role member --as alice --json` | 返回 `token` 与 `accept_path` |
| 5 | `invitations ... --status pending` | 新邀请出现在待接受列表 |
| 6 | `invitations ... --json` | 同一批邀请的 JSON 形态 |
| 7 | `accept ... inv_xxx --record-dir recordings` | 用步骤 4 的 token 替换 `inv_xxx`，输出 `name: dave` |
| 8 | `role ... dave admin --as alice --json` | `"role": "admin"` |
| 9 | `audit ... --as alice --limit 20` | 返回最近审计条目 |
| 10 | `audit ... --action member.role --outcome ok`（过滤示例） | 只保留成功的角色变更 |
| 11 | `invite ... erin --ttl 3600 --record-dir recordings --json` | 第二个邀请，避免与已加入的 dave 冲突 |
| 12 | `revoke ... inv_xxx --as alice --json` | 用步骤 11 的 token，`"status": "revoked"` |
| 13 | `remove ... dave --as alice --json` | `name: dave` 被移除 |

`serve` 示例不执行：它是前台阻塞进程，示例检查只保证参数可解析、文件存在；服务行为由
P45/P46 的 HTTP 验收覆盖。

## 4. 新增校验入口

### 4.1 `tools/check_cli_examples.py`

检查规则：

- 每个子命令必须至少有一条示例，`platoon --help` 顶层至少有一条示例；
- 示例以 `platoon <子命令>` 开头，且与所在子命令一致；顶层示例的子命令必须存在；
- `shlex.split` 后交给对应 argparse 子解析器，参数非法即失败；
- 示例中任何以 `examples/` 开头的 token 必须在仓库中存在。

失败示例：

```text
CLI 示例检查失败：
  - replay: 示例引用的文件不存在：recordings/run.json
```

退出码：通过 `0`，失败 `1`。

### 4.2 接入点

| 入口 | 调用 |
| --- | --- |
| `scripts/check.sh` | `"$PYTHON" tools/check_cli_examples.py` |
| `scripts/check.ps1` | `& $python tools\check_cli_examples.py` |
| CI | `python tools/check_cli_examples.py` |

### 4.3 测试

`tests/cli/test_cli_usage_examples.py`（6 条）：

1. 子命令集合与示例集合一致，且总数不少于 24；
2. 所有子命令示例可解析、引用文件存在、无检查问题；
3. 顶层帮助示例可解析、引用文件存在、无检查问题；
4. `run` 示例端到端执行并可回放；
5. `validate` / `replay` / `compare` / `permissions` 的双示例都执行；
6. 成员链路示例按顺序执行，覆盖无筛选名册、角色筛选、邀请列表、审计过滤与撤销/移除。

## 5. 已知边界

| # | 现象 | 影响 | 处理 |
| --- | --- | --- | --- |
| 1 | `--help` 示例不展开 shell 变量与临时目录 | 用户直接复制成员链路示例时仍需按顺序替换 `inv_xxx` / `recordings` | 示例保持简短；验收文档给出完整顺序表 |
| 2 | `serve` 示例不能被自动执行 | 前台阻塞，无法在示例检查里跑完 | 只做参数与路径校验；HTTP 行为由 P45/P46 覆盖 |
| 3 | `run` 示例默认不提交任务 | 直接复制只启动组织，不产生可回放任务 | 示例保留最小启动形态；完整任务示例见 README 3.5 |
| 4 | 示例路径以 `examples/` 为前缀 | 检查器只校验该前缀，其他相对路径不检查 | 现有示例均使用 `examples/`；后续新增示例沿用该约定 |

## 6. 验证

```bash
PLATOON_PENDING=xfail pytest tests/ -q
# 529 passed, 4 skipped

python tools/check_cli_examples.py
# CLI 示例检查通过：14 个子命令，24 条子命令示例，5 条顶层示例

python tools/check_docs.py --verify-count
# 文档一致性通过：14 个子命令，测试计数 529 passed / 4 skipped

ruff check .
# All checks passed!

ruff format --check .
# 216 files already formatted

mypy
# Success: no issues found in 42 source files

python tools/check_trace.py
# 功能点 83 个，其中 MVP 49 个；已有测试覆盖的 MVP：49/49

python tools/check_version.py
# version: 1.0.0
```
