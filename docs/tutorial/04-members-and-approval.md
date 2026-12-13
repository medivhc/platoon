# 4. 成员、邀请与人工审批

本篇目标：把「人类成员如何加入组织、改角色、查审计」和「任务打回超限后如何人工接管」
两条运营路径走通。两条路径都不需要真实大模型，使用确定性的 `scripted` 模型。
前置：[安装与自检](01-install.md)已完成。

---

## 1. 两条路径一览

```mermaid
flowchart LR
    subgraph 成员治理
        A[owner alice] -->|invite dave| B[邀请 pending]
        B -->|浏览器接受页 / accept| C[成员 member]
        C -->|role dave admin| D[成员 admin]
    end
    subgraph 人工审批
        E[PM 委派 t2] --> F[dev 交付]
        F -->|连续打回超限| G[t2 awaiting_human]
        G -->|approvals + takeover continue| H[dev 重做]
        H --> I[t1 succeeded]
    end
    C -.-> J[(members.json)]
    D -.-> J
    B -.-> K[(members.audit.jsonl)]
    G -.-> K
```

文字版：

```text
成员治理：owner --invite--> pending --accept--> member --role--> admin
人工审批：delegate -> deliver -> reject x2 -> awaiting_human -> takeover continue -> succeeded
```

两条路径共享同一份成员状态：

- `record_dir/members.json`：成员与邀请快照；
- `record_dir/members.audit.jsonl`：只追加的审计日志，记录邀请、接受、改角色、越权与任务动作；
- 所有 CLI 命令用同一个 `--record-dir`，否则会看到不同的成员状态。

---

## 2. 成员、邀请与审计

示例组织 [`examples/demo/team-org.yaml`](../../examples/demo/team-org.yaml) 内置
alice（owner）、bob（admin）、carol（member）。

### 2.1 查看名册、筛选与权限矩阵

```bash
platoon members examples/demo/team-org.yaml \
  --record-dir recordings/tutorial-members --json
platoon members examples/demo/team-org.yaml \
  --role admin --limit 20 --offset 0 \
  --record-dir recordings/tutorial-members --json
platoon permissions examples/demo/team-org.yaml --json
```

期望看到三个种子成员，`--role admin` 只返回 bob（节选，实际还包含 `joined_at`）：

```json
{
  "items": [
    {"name": "bob", "role": "admin", "display_name": null, "invited_by": null}
  ],
  "total": 1,
  "limit": 20,
  "offset": 0,
  "next_offset": null
}
```

`permissions` 输出 owner / admin / member 三个角色的稳定动作集合；越权操作会返回
`permission_denied` 并写入审计。

### 2.2 邀请并接受

```bash
platoon invite examples/demo/team-org.yaml dave --role member --as alice \
  --record-dir recordings/tutorial-members --json
```

输出里记下 `token` 与 `accept_path`：

```json
{
  "token": "inv_xxx",
  "name": "dave",
  "role": "member",
  "invited_by": "alice",
  "status": "pending",
  "accept_path": "/invitations/inv_xxx"
}
```

推荐用浏览器接受。保持服务运行，并确保它与邀请使用同一个 `--record-dir`：

```bash
platoon serve examples/demo/team-org.yaml \
  --record-dir recordings/tutorial-members --port 8080
# 打开 http://127.0.0.1:8080/invitations/inv_xxx，点击接受
```

也可以在命令行完成：

```bash
platoon accept examples/demo/team-org.yaml inv_xxx \
  --record-dir recordings/tutorial-members --json
```

期望返回新成员（节选，实际还包含 `joined_at`）：

```json
{
  "name": "dave",
  "role": "member",
  "display_name": null,
  "invited_by": "alice"
}
```

邀请状态流转：

```mermaid
stateDiagram-v2
    [*] --> pending: invite
    pending --> accepted: 浏览器 / accept
    pending --> revoked: revoke
    pending --> expired: 超过 --ttl
    accepted --> [*]
    revoked --> [*]
    expired --> [*]
```

- 过期、已接受、已撤销再接受分别返回 `invitation_expired` / `invitation_not_pending`；
- 对已有待接受邀请的成员再次邀请返回 `invitation_exists`；邀请一个已经是成员的名字返回 `member_exists`；
- 邀请 token 就是接受凭证，只通过可信渠道传递，服务日志会自动脱敏。

### 2.3 改角色并查审计

```bash
platoon role examples/demo/team-org.yaml dave admin --as alice \
  --record-dir recordings/tutorial-members --json
platoon audit examples/demo/team-org.yaml --as alice \
  --action member.role \
  --record-dir recordings/tutorial-members --json
```

期望审计里能看到 `from` / `to`：

```json
[
  {
    "action": "member.role",
    "actor": "alice",
    "target": "dave",
    "outcome": "ok",
    "detail": {"from": "member", "to": "admin"}
  }
]
```

常见筛选：

```bash
platoon audit examples/demo/team-org.yaml --outcome denied \
  --record-dir recordings/tutorial-members --json
platoon audit examples/demo/team-org.yaml --actor alice --limit 20 \
  --record-dir recordings/tutorial-members --json
```

最后 owner 不能被移除或降级，否则返回 `last_owner`。完整权限矩阵与错误码见
[用户指南 6.4 组织角色与权限](../USER-GUIDE.md#64-组织角色与权限成员--邀请--审计)。

---

## 3. 任务打回超限后人工审批

示例组织 [`examples/tutorial/approval-org.yaml`](../../examples/tutorial/approval-org.yaml)
把 `max_rejections` 设为 `1`；回合脚本
[`approval-turns.yaml`](../../examples/tutorial/approval-turns.yaml) 让 PM 连续打回两次，
第二次超出上限后任务停在 `awaiting_human`。

### 3.1 走到审批状态

```bash
platoon run examples/tutorial/approval-org.yaml \
  --script examples/tutorial/approval-turns.yaml \
  --record-dir recordings/tutorial-approval
```

在交互式 shell 里下发目标：

```text
submit --to pm --acceptance 可以登录 交付登录功能
```

也可以直接用 `--submit` 启动，再用 `--wait` 观察超时提示：

```bash
platoon run examples/tutorial/approval-org.yaml \
  --script examples/tutorial/approval-turns.yaml \
  --record-dir recordings/tutorial-approval \
  --submit "交付登录功能" --acceptance "可以登录" --to pm --wait 5
```

任务进入审批后，`--wait` 会超时（退出码 `3`），提示里会给出待审批数量、原因与下一步动作：

```text
approval_required: 1 个任务正在等待人工审批（t2）；原因：连续打回 2 次（上限 1），最近一次：仍然缺少错误处理。请在交互式 shell 中运行 approvals 查看列表，再用 takeover t2 continue|deliver|cancel 处理；`--submit --wait` 进程退出后不会保留本次任务状态。
timeout: 任务 t1 未在 5.0s 内进入 ['cancelled', 'failed', 'succeeded']
```

> `approval_required` 实际输出为一行，这里为便于阅读保留原始换行位置。

`--submit --wait` 只用于观察状态：超时退出后组织与任务随之停止，不能在同一进程里继续接管。
要做人工接管，可以用下面的交互式 shell 方式启动组织，按提示执行 `approvals` 与 `takeover`；
如果组织由 `platoon serve` 托管，也可以在另一个终端用顶层 `platoon approvals` / `platoon takeover`
完成（见 3.4）。

### 3.2 用 approvals 查看下一步动作

```text
approvals
```

期望输出（节选）：

```text
- id: t2
  state: awaiting_human
  rejections: 2
  reason: 连续打回 2 次（上限 1），最近一次：仍然缺少错误处理
  actions:
  - decision: continue
    requires_payload: true
    description: 给出指示后继续
  - decision: deliver
    requires_payload: true
    description: 直接交付人工结果
  - decision: cancel
    requires_payload: false
    description: 取消该任务
提示：用 takeover <id> continue|deliver|cancel 处理；多个任务可先按 reason 判断优先级。
```

三种决策的区别：

| 决策 | 是否需要 payload | 结果 |
| --- | --- | --- |
| `continue` | 是，人工指示 | 任务回到 `running`，执行方收到指示后继续 |
| `deliver` | 是，JSON 结果 | 人类直接给出结果，任务结束 |
| `cancel` | 否 | 任务及其未结束子任务进入 `cancelled` |

`deliver` 的 payload 必须是 JSON；在交互式 shell 里要用单引号包住整个 JSON，例如
`takeover t2 deliver '{"artifact":"manual.zip"}'`。不加引号时 shell 会把花括号和冒号拆开，
结果被当成普通字符串包成 `{"value": "{artifact:manual.zip}"}`，不会得到 `artifact` 字段。

> 取消的是 agent 发起的子任务时，发起方 agent 会同时收到 `task_cancelled` 事件，可以继续推进或
> 失败父任务，不会让父任务永久停在 `running`。示例回合脚本主要演示 `continue` 闭环；`cancel`
> 后父任务如何结束，由发起方 agent 自己的后续回合决定。

### 3.3 接管并完成

```text
takeover t2 continue 补上错误处理再提交
task t2
```

期望 `t2` 重新执行并最终成功：

```text
id: t2
state: succeeded
result:
  artifact: login_v3.py
rejections: 2
```

根任务随后也完成：

```text
task t1
# state: succeeded
# result.artifact: login_v3.py
```

审批与接管的完整时序：

```mermaid
sequenceDiagram
    participant H as 人类
    participant PM as pm
    participant DEV as dev
    H->>PM: submit t1（交付登录功能）
    PM->>DEV: delegate t2
    DEV->>PM: deliver login_v1.py
    PM->>DEV: reject 1/1（缺少错误处理）
    DEV->>PM: deliver login_v2.py
    PM->>DEV: reject 2/1（仍然缺少错误处理）
    Note over PM,DEV: 超出 max_rejections → t2 awaiting_human
    H->>PM: approvals
    H->>PM: takeover t2 continue 补上错误处理再提交
    PM->>DEV: instruction
    DEV->>PM: deliver login_v3.py
    PM->>H: accept + deliver（t1 succeeded）
```

### 3.4 用 serve 与顶层命令远程审批

如果组织长期运行在 HTTP 渠道里，不需要为了接管再开一个交互式 shell。先用 HTTP 提交一个
任务，让它走到 `awaiting_human`，再用顶层命令查询和接管：

```bash
# 终端 1：启动服务；--json 的首行会给出实际监听地址
PLATOON_API_TOKEN=secret platoon serve examples/tutorial/approval-org.yaml \
  --script examples/tutorial/approval-turns.yaml \
  --record-dir recordings/tutorial-approval --port 8080 --json

# 终端 2：提交任务（返回 202 与 t1），等 t2 进入 awaiting_human
curl -s -X POST http://127.0.0.1:8080/tasks \
  -H "Authorization: Bearer secret" -H 'Content-Type: application/json' \
  -d '{"goal":"交付登录功能","acceptance":"可以登录","to":"pm"}'

# 查询待审批任务，再按决策接管
platoon approvals --url http://127.0.0.1:8080 --token secret
platoon takeover t2 continue "补上错误处理再提交" \
  --url http://127.0.0.1:8080 --token secret
```

> `PLATOON_API_TOKEN=secret` 只对同一行命令生效；如果另开终端，请显式传 `--token secret`
> 或在该终端 `export PLATOON_API_TOKEN=secret`，否则请求会返回 `401`。8080 已被占用时，
> 把 `--port 8080` 改成 `--port 0`，再用 `--json` 首行 `url` 里的实际地址替换下面的 URL。

`approvals` 的 `--json` 输出与 `GET /approvals` 相同；`takeover` 的 `--json` 输出任务快照。
`--url` 默认取 `PLATOON_API_URL` 或 `http://127.0.0.1:8080`，`--token` 默认取
`PLATOON_API_TOKEN`。`continue` / `deliver` 缺少 payload 时命令在联网前就返回参数错误；
未知任务、非待审批任务和错误令牌会原样给出服务端错误码与提示。

### 3.5 导出与回放

```text
export recordings/tutorial-approval/run.json
stop
```

```bash
platoon replay recordings/tutorial-approval/run.json --task t2 --json
```

`verified: true` 且 `t2.state == "succeeded"`，说明人工接管也被录制并在回放中忠实重建。
回放与对比的细节见下一篇 [回放与对比](05-replay-and-compare.md)。

---

## 4. 常见问题

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `permission_denied` | 当前成员角色没有该动作权限 | `platoon permissions <spec>` 查看矩阵，换 owner/admin 身份或加 `--as` |
| `last_owner` | 试图移除或降级最后一个 owner | 先提升另一个成员为 owner |
| `member_not_found` | `--record-dir` 与之前命令不一致，或成员名写错 | 所有成员命令使用同一个 `--record-dir`，先用 `members` 核对 |
| `invitation_expired` | 超过 `--ttl` | 重新 `invite` |
| `task_already_ended` | 对已结束任务执行 `takeover` | 用 `task <id>` 确认状态 |
| `invalid_state` | 对非 `awaiting_human` 任务执行 `takeover` | 先 `approvals` 找到正确任务 |
| `takeover` 后没有继续 | `continue` 缺少 payload 指示 | 补上 `takeover <id> continue <指示>` |

更多错误码与退出码见 [用户指南 6.6 错误码目录](../USER-GUIDE.md#66-错误码目录)；
完整成员流验收脚本见 `python scripts/members_e2e.py --source`。
