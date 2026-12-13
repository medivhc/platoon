# P60 新用户走查与核心场景图文

- 分支：`p60-ux-docs-iter`
- 基线：`origin/main@7b586ec`（v1.2.0 正式发布已合入）
- 日期：2026-12-13
- 环境：Linux x86_64；Python 3.13.5；Platoon `1.2.0`
- 结论：**通过**。按 README 快速开始实测安装、首跑、核心场景，修正了成员/审计命令的
  `--record-dir` 一致性偏差；新增成员审批与回放对比两篇图文教程及可复现示例。

## 1. 走查范围

严格按 README 的「安装 → 首次运行 → 核心场景」顺序执行，并覆盖 QUICKSTART 中的取消与
错误路径：

1. `./install.sh --reuse`：复用 venv、入口校验、安装后 smoke。
2. `./scripts/demo.sh`：demo 组织、根任务交付、确定性回放。
3. `platoon run/replay/compare`：tutorial hello 与 rework 示例。
4. `./scripts/launch.sh`：交互式 shell 下发、查询、导出、停止。
5. `platoon validate`：合法声明与文件不存在。
6. `platoon serve` + curl：`/health`、`POST /tasks`、`GET /tasks/t1`、`GET /usage`。
7. `members` / `invite` / 浏览器接受页 / `role` / `audit`。
8. 打回超限的 `approvals` 与 `takeover continue`。

## 2. 实测结果

### 2.1 安装与首跑

```text
$ ./install.sh --reuse
    platoon 1.2.0
    platoon 1.2.0
PASS init: version=1.2.0；org=demo；roles=pm/dev/qa
PASS turn: scripted 回合=10；roles=pm/dev/qa；录制=run.json
PASS task: t1=succeeded；children=['t2', 't3']；result={'artifact': 'release-1'}
PASS replay: verified=true；model_calls=10；tasks=[t1]
结果：4/4 通过

$ ./scripts/demo.sh
t1.state = succeeded
verified: true
model_calls: 10
```

### 2.2 任务与回放

```text
$ platoon run examples/tutorial/hello-org.yaml --script examples/tutorial/hello-turns.yaml \
    --submit "写一份 hello.txt" --acceptance "文件内容为 hello" --to dev \
    --wait 5 --export run.json --json
t1: succeeded, result.artifact=hello.txt

$ platoon replay run.json --json
verified: true, model_calls: 2

$ platoon compare run.json --json
changed: false, differences: []
```

### 2.3 shell、校验与 HTTP

```text
$ printf 'agents\nsubmit --to pm 交付登录功能\ntasks\ntask t1\nexport /tmp/readme-run.json\nstop\n' \
    | ./scripts/launch.sh
agents: pm / dev / qa
t1: running（assignee=pm）

$ platoon validate examples/demo/org.yaml --json
{"org": "demo", "roles": ["pm", "dev", "qa"], "members": [], ...}

$ platoon validate /tmp/does-not-exist.yaml
invalid_org_spec: ...（退出码 2，无 traceback）
提示：...

$ PLATOON_API_TOKEN=secret platoon serve examples/demo/org.yaml \
    --script examples/demo/turns.yaml --port 0 --json
{"event": "listening", "url": "http://127.0.0.1:<port>", "org": "demo"}

$ curl /health            -> 200 {"ok": true, "version": "1.2.0", ...}
$ curl -X POST /tasks     -> 202 t1 succeeded / children [t2, t3]
$ curl /tasks/t1          -> 200 任务快照
$ curl /usage             -> 200 used/limit/remaining/model_calls
```

### 2.4 成员流与浏览器接受页

```text
$ platoon members examples/demo/team-org.yaml --record-dir recordings --json
alice(owner) / bob(admin) / carol(member)

$ platoon invite examples/demo/team-org.yaml dave --role member --as alice \
    --record-dir recordings --json
{"token": "inv_...", "status": "pending", "accept_path": "/invitations/inv_..."}

$ platoon serve examples/demo/team-org.yaml --record-dir recordings --port 0 --json
$ curl /invitations/inv_...       -> 200 邀请页（Cache-Control: no-store）
$ curl -X POST .../accept         -> 303 See Other
$ curl /members                   -> dave 出现在名册

$ platoon role ... dave admin --as alice --record-dir recordings --json
$ platoon audit ... --as alice --action member.role --record-dir recordings --json
{"action": "member.role", "detail": {"from": "member", "to": "admin"}}
```

### 2.5 打回超限与人工审批

新增示例 `examples/tutorial/approval-org.yaml`（`max_rejections: 1`）与
`approval-turns.yaml`（连续两次打回）：

```text
$ platoon run examples/tutorial/approval-org.yaml \
    --script examples/tutorial/approval-turns.yaml \
    --record-dir recordings/tutorial-approval
> submit --to pm --acceptance 可以登录 交付登录功能
> approvals
- id: t2
  state: awaiting_human
  rejections: 2
  reason: 连续打回 2 次（上限 1），最近一次：仍然缺少错误处理
  actions: [continue, deliver, cancel]
提示：用 takeover <id> continue|deliver|cancel 处理；...
> takeover t2 continue 补上错误处理再提交
> task t2
state: succeeded
result.artifact: login_v3.py
```

## 3. 修正的偏差

| 位置 | 偏差 | 修正 |
| --- | --- | --- |
| README 3.6 | `audit` 命令缺少 `--record-dir recordings`，与同一段 `invite` / `role` 的状态目录不一致 | 补上 `--record-dir recordings` |
| README 3.6 | `members --role admin` 示例漏了 `--record-dir`，与上一行不一致 | 补上 `--record-dir recordings` |
| README CLI 速查 | `audit ... --outcome denied` 缺少 `--record-dir` | 补上 `--record-dir recordings` |

未发现命令输出与 README 预期不符；安装、demo、run/replay、serve、成员流与审批流程均按
文档工作。

## 4. 新增文档与示例

| 文件 | 内容 |
| --- | --- |
| `docs/tutorial/04-members-and-approval.md` | 成员邀请/接受/改角色/审计，邀请状态图、人工审批时序图与 `takeover` 决策表 |
| `docs/tutorial/05-replay-and-compare.md` | 录制 → 回放 → 对比流程图、`verified` / `changed` 字段说明与差异示例 |
| `examples/tutorial/approval-org.yaml` | `max_rejections: 1` 的审批示例组织 |
| `examples/tutorial/approval-turns.yaml` | 连续两次打回、触发 `awaiting_human` 的回合脚本 |
| `examples/tutorial/replay-alt-turns.yaml` | 改变最终产物的候选回合，用于演示 `compare` 差异 |

README 的 3.3、3.4、3.6 与新手教程索引均已链接新文档。

## 5. 回归

```text
$ PYTHONPATH=src .venv/bin/python -m pytest tests -q
598 passed, 4 skipped

$ ruff check .
All checks passed!

$ ruff format --check .
All checks passed!

$ mypy
Success: no issues found

$ python tools/check_trace.py
功能点 84 个，其中 MVP 50 个；已有测试覆盖的 MVP：50/50

$ python tools/check_docs.py --verify-count
文档一致性通过

$ python tools/check_cli_examples.py
CLI 示例检查通过
```

跳过项为 3 条 Windows/PowerShell 专用脚本用例与 1 条 `platoon.api` 已存在的自检。
