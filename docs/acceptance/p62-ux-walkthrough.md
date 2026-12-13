# P62 新用户视角完整体验走查：安装 → 首跑 → 验收 → 成员 → 审批 → 回放

- 分支：`p62-ux-walkthrough`
- 基线：`origin/main@e6a2573`（已合入 P61，版本 `1.2.0`）
- 日期：2026-12-13
- 环境：Linux 5.15 x86_64，12th Gen Intel i7-12700，20 逻辑核（共享容器）；
  Python 3.12.16；全新临时 venv；不调用真实大模型、不需要 API key
- 结论：**上手路径通过，未发现 P1 阻断问题**。从空环境安装到邀请、审批、回放、HTTP 渠道
  均可按 README / 教程走通；发现 3 个 P2（明显摩擦）与 3 个 P3（体验打磨），均在本文第
  10 节按严重度列出。本轮只做走查与记录，不修改业务行为、教程正文或错误码语义。

## 1. 走查目标与方法

本轮不以“功能是否存在”为目标，而是模拟第一次接触仓库的用户：

1. 只按 README、`docs/QUICKSTART.md` 与 `docs/tutorial/` 的公开说明操作；
2. 安装到临时 venv，不覆盖仓库内 `.venv`，不提交任何录制；
3. 所有任务、成员、HTTP 操作都走真实 CLI 子进程或 `curl`，不 import 内部模块；
4. 另外验证文档承诺的错误路径、退出码与录制一致性；
5. 最后以代码仓库的测试与静态检查确认没有把环境问题误判成产品问题。

证据目录为 `/tmp/p62-walk/`，安装报告为 `/tmp/p62-walk/install-smoke.md`。仓库内只新增本报告与
索引，不改变安装脚本、CLI 行为或示例回合。

### 1.1 严重度定义

| 级别 | 定义 | 对用户的影响 |
| --- | --- | --- |
| **P1 阻断** | 核心路径无法完成、数据错误、安全风险 | 必须修复后才能发布 |
| **P2 明显摩擦** | 会误导用户或产生静默错误，但有绕过方式 | 应尽快修复或明确提示 |
| **P3 体验打磨** | 文案、帮助、可发现性、一致性 | 可排入后续小步迭代 |

本轮统计：**P1 = 0，P2 = 3，P3 = 3**。

## 2. 上手路径总览

```mermaid
flowchart LR
    A[install.sh<br/>4/4 smoke] --> B[validate + demo]
    B --> C[第一个任务<br/>hello]
    C --> D[验收闭环<br/>rework + 打回]
    D --> E[成员/邀请<br/>invite → accept → role]
    E --> F[人工审批<br/>awaiting_human → takeover]
    F --> G[回放/对比<br/>replay + compare]
    G --> H[HTTP 渠道<br/>health / tasks / approvals]
    H --> I[取消与退出<br/>cancel / stop / quit]
```

| # | 用户步骤 | 结果 | 关键证据 |
| --- | --- | --- | --- |
| 1 | 全新 venv 执行 `./install.sh` | 通过 | 版本 `1.2.0`；安装后 smoke 4/4 |
| 2 | `validate` + `./scripts/demo.sh` | 通过 | `t1=succeeded`、`children=[t2,t3]`、回放 `verified=true` |
| 3 | 教程第 2 篇 hello 任务 | 通过 | `state=succeeded`、`progress` 有汇报、回放 2 次模型回合 |
| 4 | 教程第 3 篇打回/返工 | 通过 | `t2.rejections=1`、`t1.result=login_v2.py`、回放 `verified=true` |
| 5 | 教程第 4 篇成员/邀请/审计 | 通过 | 邀请、重复邀请、接受、改角色、审计、分页全部符合预期 |
| 6 | 教程第 4 篇人工审批 | 通过 | `awaiting_human`、3 个 actions、`takeover continue` 后成功 |
| 7 | 教程第 5 篇回放/对比 | 通过 | 原配置 `changed=false`；换脚本 2 条差异；换组织 3 条预算差异 |
| 8 | HTTP 渠道 | 通过 | `/health` 200、无令牌 401、`POST /tasks` 202、405 带 `Allow` |
| 9 | 取消与退出 | 部分通过 | `cancel` 可回放；`stop`/`quit` 录制语义不一致（见 P2-2） |

## 3. 安装与自检

### 3.1 安装

为避免污染仓库，使用临时 venv 与临时 Python：

```bash
./install.sh --venv /tmp/p62-venv --python /tmp/p50-venv/bin/python \
  --report /tmp/p62-walk/install-smoke.md
```

关键输出（图 1）：

```text
==> 虚拟环境：/tmp/p62-venv
==> 创建 venv（Python 3.12.16）
==> 引导 pip（uv pip 优先，get-pip.py 回退）
==> 使用 get-pip.py 引导 pip
==> 升级 pip
==> pip install .
==> 验证控制台入口与模块入口
    platoon 1.2.0
    platoon 1.2.0
==> 安装后 smoke：init → turn → task → replay
PASS init: version=1.2.0；org=demo；roles=pm/dev/qa
PASS turn: scripted 回合=10；roles=pm/dev/qa；录制=run.json
PASS task: t1=succeeded；children=['t2', 't3']；result={'artifact': 'release-1'}
PASS replay: verified=true；model_calls=10；tasks=[t1]
结果：4/4 通过
```

同时验证了低版本解释器的失败路径：

```text
$ ./install.sh --venv /tmp/p62-old --python /usr/bin/python3.8 --no-smoke
exit=1
错误：Platoon 需要 Python 3.11+，当前为 Python 3.8.10；请用 --python python3.12
或 PLATOON_PYTHON=python3.12 指定解释器
```

失败时没有留下半安装的 `/tmp/p62-old`，符合“版本不够直接失败”的说明。

### 3.2 组织校验与一键 demo

```text
$ platoon validate examples/demo/org.yaml
org: demo
roles:
- pm
- dev
- qa
members: []
knowledge:
- policy/code-style
workspace: null
```

`./scripts/demo.sh` 输出根任务 `t1` 为 `succeeded`、`children=['t2','t3']`、
`result.artifact=release-1`，随后回放显示 `verified: true`、`model_calls: 10`、
`task_event_count: 11`。与 README / QUICKSTART 的描述一致。

## 4. 第一个任务（教程第 2 篇）

按教程原样执行：

```bash
platoon run examples/tutorial/hello-org.yaml \
  --script examples/tutorial/hello-turns.yaml \
  --record-dir /tmp/p62-walk/t02 \
  --submit "写一份 hello.txt" \
  --acceptance "文件内容为 hello" \
  --to dev --wait 5 --export /tmp/p62-walk/t02/run.json --json
```

结果（图 2）：

```json
{
  "id": "t1",
  "state": "succeeded",
  "issuer": "human",
  "assignee": "dev",
  "goal": "写一份 hello.txt",
  "acceptance": "文件内容为 hello",
  "progress": ["正在生成 hello.txt"],
  "result": {"artifact": "hello.txt"},
  "failure_reason": null,
  "rejections": 0,
  "children": []
}
```

紧接着回放：

```text
$ platoon replay /tmp/p62-walk/t02/run.json --json
org: hello
verified: true
model_calls: 2
message_count: 1
task_event_count: 3
human_action_count: 1
```

教程里的三个判断点全部成立：`state=succeeded`、`progress` 有进度、`result.artifact` 正确。
`--json` 的 stdout 只输出任务快照；`recording: ...` 走 stderr，不破坏 `| jq` 管道（实测
`jq -r .state` 得到 `succeeded`）。

## 5. 验收闭环：委派、打回、返工、交回人类（教程第 3 篇）

```mermaid
sequenceDiagram
    participant H as 人类
    participant PM as pm
    participant DEV as dev
    H->>PM: t1 交付登录功能
    PM->>DEV: t2 实现登录接口
    DEV->>PM: login_v1.py
    PM->>DEV: reject 缺少错误处理
    DEV->>PM: login_v2.py
    PM->>PM: accept
    PM->>H: deliver login_v2.py
    Note over H,DEV: t2.rejections=1 / t1.succeeded
```

实际结果与教程完全一致：

| 观察点 | 教程期望 | 实际 |
| --- | --- | --- |
| 根任务 | `t1.succeeded`，`children=['t2']` | 一致 |
| 子任务 | `t2.succeeded`，`rejections=1` | 一致 |
| 交付物 | `t1.result.artifact=login_v2.py`、`t2.result.artifact=login_v2.py` | 一致 |
| 进度 | `t2.progress` 有重做前后两条 | 一致 |
| 回放 | `verified=true`，`model_calls=10`，`task_event_count=9` | 一致 |

`platoon replay ... --task t2` 只过滤展示，但仍校验完整录制；这一点也与教程说明一致。

## 6. 成员、邀请与审计（教程第 4 篇）

### 6.1 名册、筛选与权限矩阵

```text
$ platoon members examples/demo/team-org.yaml --record-dir /tmp/p62-walk/members --json
alice: owner / bob: admin / carol: member
$ platoon members examples/demo/team-org.yaml --role admin --limit 20 --offset 0 ...
{"items":[{"name":"bob","role":"admin",...}],"total":1,"limit":20,"offset":0,"next_offset":null}
```

分页边界正确：`role=admin` 只返回 bob；`next_offset=null` 表示只有一页；越界 offset 返回空页。
`platoon permissions` 输出 owner / admin / member 三个角色的稳定动作集合。

### 6.2 邀请 → 接受 → 改角色 → 审计

```mermaid
sequenceDiagram
    participant ALICE as alice(owner)
    participant REG as members.json / audit
    participant DAVE as dave
    ALICE->>REG: invite dave --role member
    REG-->>ALICE: token + accept_path (pending)
    DAVE->>REG: GET /invitations/<token>
    REG-->>DAVE: 200 HTML 接受页
    DAVE->>REG: POST /invitations/<token>/accept
    REG-->>DAVE: 303 See Other
    ALICE->>REG: role dave admin
    REG-->>ALICE: dave.role=admin
    ALICE->>REG: audit --action member.role
    REG-->>ALICE: from=member, to=admin, outcome=ok
```

接受的 HTML 页面包含以下关键结构（图 3）：

```html
<title>邀请 · dave · Platoon</title>
<h1>dave</h1>
<p class="status pending">待接受</p>
<form method="post" action="/invitations/inv_xxx/accept">
```

响应头同时带 `Cache-Control: no-store`、`X-Content-Type-Options: nosniff`、
`Referrer-Policy: no-referrer`，符合邀请页的安全预期。

边界与错误路径：

| 操作 | 期望 | 实际 |
| --- | --- | --- |
| 重复邀请 dave | `invitation_exists`，退出码 2 | 一致；提示指向 `invitations --status pending` / `revoke` |
| 错误 token 接受 | `invitation_not_found`，退出码 2 | 一致 |
| 邀请期间 `serve` 正在运行 | 邀请仍可被接受页看到 | 一致：200 页面，POST 返回 303 |
| `role dave admin` | 成员角色变更 | 一致 |
| `audit --action member.role` | 出现 `from/to` 与 `outcome=ok` | 一致 |
| 最后 owner 降级 | `last_owner` | 由 P61 成员流覆盖；本轮未重复制造 |

> 本轮 `serve` 未输出访问日志，因此没有在 P62 重新验证 token 日志脱敏；该项沿用 P61
> `members` e2e 的证据。

### 6.3 人工审批与接管

使用 `examples/tutorial/approval-org.yaml` 与 `approval-turns.yaml`，PM 连续打回两次，
第二次超过 `max_rejections=1`：

```text
$ platoon run ... --submit "交付登录功能" --to pm --wait 5
exit=3
approval_required: 1 个任务正在等待人工审批（t2）；原因：连续打回 2 次（上限 1），
最近一次：仍然缺少错误处理。用 takeover t2 continue|deliver|cancel 处理，
或运行 approvals 查看列表 / GET /approvals 查询。
timeout: 任务 t1 未在 5.0s 内进入 ['cancelled', 'failed', 'succeeded']
```

在交互式 shell 中：

```text
supervisor
{"state": "awaiting_human",
 "reason": "任务 t2 连续打回 2 次，超过上限 1，等待人工接管",
 "task": "t2",
 "events": [{"kind": "task_degraded", "agent": "dev", "task": "t2"}]}

approvals
[{"id": "t2", "state": "awaiting_human", "rejections": 2,
  "reason": "连续打回 2 次（上限 1），最近一次：仍然缺少错误处理",
  "actions": [
    {"decision": "continue", "requires_payload": true},
    {"decision": "deliver", "requires_payload": true},
    {"decision": "cancel", "requires_payload": false}
  ]}]
```

执行 `takeover t2 continue 补上错误处理再提交` 后，dev 重做并交付 `login_v3.py`，PM 验收，
`t2` 与 `t1` 均变为 `succeeded`。回放该录制：

```text
verified: true
model_calls: 11
message_count: 7
task_event_count: 13
human_action_count: 2
tasks.t2.state: succeeded
tasks.t2.rejections: 2
```

说明人工接管动作也被录制并在回放中忠实重建。

## 7. 回放与对比（教程第 5 篇）

```mermaid
flowchart LR
    R[run --export] --> F[(run.json)]
    F -->|replay| V{verified}
    V -->|true| OK[任务/消息/人类操作一致]
    F -->|compare 原配置| C0[changed=false]
    F -->|compare --script| C1[changed=true + differences]
    F -->|compare --org| C2[budget / model_calls 差异]
```

| 场景 | 结果 |
| --- | --- |
| 原配置 compare | `changed=false`，`differences=[]`，`human_actions.recorded=applied=1` |
| 换 `replay-alt-turns.yaml` | `changed=true`，2 条 `task`/`result` 差异，产物为 `login_v2_alt.py` |
| 换候选组织（预算 5000） | `changed=true`，3 条 `budget` 差异 |
| 随包 `examples/demo/run.json` 回放 | `verified=true`，不需要先跑组织 |
| 损坏 JSON | `invalid_recording`，退出码 2，无 traceback |
| 缺 `version` 的 `{}` | `invalid_recording: 缺少 version 字段`，退出码 2 |
| 不存在的录制文件 | `cli_error`，退出码 1，提示如何生成录制 |
| 回放未知任务 | `unknown_task`，退出码 2 |

`compare` 的退出码 0 只表示“对比完成”，有差异时仍是 0；教程第 5 篇明确提醒看
`changed` / `differences`，实测与文档一致。

## 8. HTTP 渠道

以 `PLATOON_API_TOKEN=secret` 启动 `serve --port 0`，用 `curl` 覆盖：

| 请求 | 状态 | 关键响应 |
| --- | --- | --- |
| `GET /health`（无令牌） | 200 | `{"ok":true,"version":"1.2.0","org":"demo","roles":["pm","dev","qa"]}` |
| `GET /tasks`（无令牌） | 401 | `unauthorized` + 中文 `hint` |
| `POST /tasks`（带令牌） | 202 | 返回任务快照，`t1=succeeded`、`children=['t2','t3']` |
| `GET /tasks/t1` | 200 | 任务快照 |
| `GET /usage` | 200 | `limit=30000`、`model_calls=10` |
| `POST /health` | 405 | `method_not_allowed`，`Allow: GET` |
| `GET /nope` | 404 | `not_found` |
| `POST /tasks` 指定未知角色 | 400 | `unknown_agent` + 可用角色提示 |
| `GET /invitations/<token>` | 200 | HTML 接受页，`no-store` |
| `POST /invitations/<token>/accept` | 303 | `Location: /invitations/<token>` |

错误信封统一为 `{"error","reason","status","hint"}`，与用户指南 8.2 一致；`405` 同时给出
`Allow` 头，脚本可以据此修正方法。

## 9. 取消、停止与退出

### 9.1 显式 cancel（QUICKSTART 路径）

```text
submit --to dev --acceptance 能运行 实现登录
cancel t1
export /tmp/p62-walk/cancelled.json
quit
```

回放结果：

```text
verified: true
model_calls: 2
task_event_count: 3
tasks.t1.state: cancelled
```

取消动作被录制并可在回放中重建，符合 QUICKSTART 的描述。

### 9.2 stop / quit 的录制语义（发现问题）

在同一个“只等待”的 dev 组织上，先 submit 一个运行中任务，再分别用 `stop` 与 `quit`
退出，并让 `platoon run` 自动导出录制：

```text
# stop
tasks.t1.state = cancelled
tasks.t1.failure_reason = org_stopped

# quit
tasks.t1.state = running
tasks.t1.failure_reason = null
```

原因在入口顺序：`stop` 先调用 `org.stop()`（取消未结束任务），再导出；`quit` 先跳出 REPL、
导出，最后才在 `finally` 中 `org.stop()`。因此同一句“停止组织”的两种写法，录制里的任务
状态不同。详见第 10 节 P2-2。

另外，交互式 shell 执行 `stop` 时没有输出“已取消 N 个未结束任务”之类的收尾摘要，用户只能
看到退出前的最后一次任务快照，无法确认停止是否带走了运行中的任务。

## 10. 发现的问题（按严重度）

| ID | 级别 | 领域 | 问题 | 证据 | 建议 |
| --- | --- | --- | --- | --- | --- |
| **P2-1** | P2 明显摩擦 | 安装文档 | 教程第 1 篇仍写 `platoon 1.0.0` / `__version__ 1.0.0`，wheel 示例也是 `platoon-1.0.0` | [01-install.md](../tutorial/01-install.md) 第 47/55/83/85 行；实际 `platoon --version` 为 `1.2.0` | 改为 `1.2.0` 或版本占位符；在文档检查里加版本一致性断言 |
| **P2-2** | P2 明显摩擦 | 退出/录制 | `stop` 导出的未结束任务是 `cancelled/org_stopped`，`quit` 导出的是 `running/null`；两种写法被文档并列 | `/tmp/p62-walk/stop3.json` vs `/tmp/p62-walk/quit.json`；`jq .tasks.t1.state` 分别为 `cancelled` / `running` | `quit` 也先 `org.stop()` 再导出；shell 退出时打印取消任务数；补一条 stop/quit 录制一致性用例 |
| **P2-3** | P2 明显摩擦 | 审批接管 | 文档写 `takeover <id> deliver <JSON>`，但未提示 JSON 需要 shell 引号；不带引号时结果被静默包成 `{"value":"{artifact:...}"}` | `takeover t2 deliver {"artifact":"manual.zip"}` → `{"value":"{artifact:manual.zip}"}`；加单引号后 → `{"artifact":"manual.zip"}` | 教程示例统一写成 `takeover t2 deliver '{"artifact":"manual.zip"}'`；或在 `deliver` 时对非 JSON payload 给出明确提示 |
| **P3-1** | P3 打磨 | 帮助 | `platoon --help` 的“命令分组”只列 validate/run/replay/compare/serve/errors，漏掉 members/invitations/invite/accept/revoke/remove/role/audit/permissions | `platoon --help` 输出；扁平“命令”列表里有，但分组里没有 | 增加“成员管理”分组，保持与 shell `help` 一致 |
| **P3-2** | P3 打磨 | 帮助 | `platoon run --help` 没有显示 `--wait` 默认 5 秒，而用户指南与教程都写默认 5 秒 | help 文本只有“等待任务的秒数”；实际无 `--wait` 时 5.07s 超时 | 在 help 里补“默认 5 秒”，或写明与 `--submit` 配合使用 |
| **P3-3** | P3 打磨 | 帮助示例 | 顶层帮助示例 `platoon run examples/demo/org.yaml ... --wait 10` 没有 `--submit`；此时 `--wait` 不生效，命令只是进入交互 shell，非交互环境下立即退出 0 | `platoon --help` 末尾示例；`run --wait` 只在 `args.submit` 分支使用 | 示例补上 `--submit ... --to pm`，或改成 `./scripts/launch.sh ...` 表示交互启动 |

### 10.1 本轮未发现的问题（已核对）

- 安装到临时 venv、安装后 smoke、低版本 Python 快速失败均符合文档。
- `validate`、`run --submit`、`replay`、`compare`、`members`、`invite`、`accept`、`role`、
  `audit`、`permissions`、`serve` 的正常路径与主要错误路径均符合用户指南。
- `--wait` 超时退出码 3、`--export` 仍写出录制；缺少 `--to` 时退出码 2。
- HTTP 鉴权、405 `Allow`、404、400、邀请接受页 303 与 `no-store` 均符合契约。
- 损坏录制、缺字段、未知任务、缺失文件分别落到 `invalid_recording` / `unknown_task` /
  `cli_error`，没有 traceback。

## 11. 自动化回归与静态检查

```text
$ PYTHONPATH=src python -m pytest tests/acceptance -q
34 passed, 3 skipped

$ PYTHONPATH=src python -m pytest -q
600 passed, 4 skipped

$ ruff check .                         → All checks passed!
$ ruff format --check .                → 258 files already formatted
$ mypy                                 → Success: no issues found in 49 source files
$ python tools/check_docs.py --verify-count
  → 文档一致性通过：15 个子命令，测试计数 600 passed / 4 skipped
$ python tools/check_trace.py           → 功能点 84 个，其中 MVP 50 个；覆盖 50/50
$ python tools/check_version.py         → 1.2.0（pyproject / __init__ / CHANGELOG）
$ python tools/check_cli_examples.py    → 15 个子命令，27 条子命令示例，6 条顶层示例
```

跳过项仍是 3 条 Windows/PowerShell 专用脚本用例与 1 条 `platoon.api` 已存在的自检，
与 v1.2.0 基线一致。

## 12. 复现与边界

### 12.1 最小复现命令

```bash
# 1) 安装（使用临时 venv，避免污染仓库）
./install.sh --venv /tmp/p62-venv --python /tmp/p50-venv/bin/python \
  --report /tmp/p62-walk/install-smoke.md

# 2) 首跑
./scripts/demo.sh
platoon run examples/tutorial/hello-org.yaml \
  --script examples/tutorial/hello-turns.yaml \
  --record-dir /tmp/p62-walk/t02 \
  --submit "写一份 hello.txt" --acceptance "文件内容为 hello" \
  --to dev --wait 5 --export /tmp/p62-walk/t02/run.json --json

# 3) 回放 / 对比
platoon replay /tmp/p62-walk/t02/run.json --json
platoon compare /tmp/p62-walk/rework/run.json --json
platoon compare /tmp/p62-walk/rework/run.json \
  --script examples/tutorial/replay-alt-turns.yaml --json

# 4) 成员流（所有命令共用同一个 --record-dir）
platoon members examples/demo/team-org.yaml --record-dir /tmp/p62-walk/members --json
platoon invite examples/demo/team-org.yaml dave --role member --as alice \
  --record-dir /tmp/p62-walk/members --json
platoon accept examples/demo/team-org.yaml <token> --record-dir /tmp/p62-walk/members --json
platoon role examples/demo/team-org.yaml dave admin --as alice \
  --record-dir /tmp/p62-walk/members --json
platoon audit examples/demo/team-org.yaml --as alice --action member.role \
  --record-dir /tmp/p62-walk/members --json

# 5) HTTP
PLATOON_API_TOKEN=secret platoon serve examples/demo/org.yaml \
  --script examples/demo/turns.yaml --port 0 --json
curl -s http://127.0.0.1:<port>/health
curl -s -H "Authorization: Bearer secret" http://127.0.0.1:<port>/tasks/t1
```

### 12.2 边界

- 本轮只使用 `scripted` 模型，未验证真实 LLM 适配器、外部网络与真实工作区工具链。
- 共享容器存在调度抖动；本报告只关心功能与文档一致性，不做性能结论。
- 3 条 Windows / PowerShell 用例在 Linux 上跳过；跨平台结论沿用既有平台报告。
- 报告中的 `/tmp/p62-walk/` 证据不会提交到仓库；命令与关键输出已内联，便于复跑。
- 本轮没有修改 `install.sh`、CLI 行为、错误码或录制格式；P2/P3 建议留待后续小步修复。
