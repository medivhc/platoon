# 3. 走完验收闭环

本篇目标：让 PM 把目标拆给 dev，dev 交付后被打回一次、带原因重做、通过验收，最后由 PM 把结果
交回人类；再用回放证明整条链路可复现。
前置：[跑通第一个任务](02-first-task.md)已完成。

---

## 1. 组织与目标

教程示例放在 `examples/tutorial/`：

- [`rework-org.yaml`](../../examples/tutorial/rework-org.yaml)：`pm` 直接向人类汇报，`dev` 向 `pm` 汇报。
- [`rework-turns.yaml`](../../examples/tutorial/rework-turns.yaml)：PM 委派 → 打回一次 → 验收 → 交回人类。

```text
human
  └─ t1 交付登录功能（pm）
       └─ t2 实现登录接口（dev）
            ├─ 第 1 次交付 login_v1.py  → PM 打回「缺少错误处理」
            └─ 第 2 次交付 login_v2.py  → PM 验收通过
```

组织声明里把 `max_rejections` 设为 2，意思是同一份交付最多自动打回 2 次；第 3 次打回会转入
`awaiting_human`，等待人工接管。

---

## 2. 跑完一条带返工的闭环

```bash
platoon run examples/tutorial/rework-org.yaml \
  --script examples/tutorial/rework-turns.yaml \
  --record-dir recordings/tutorial-rework \
  --submit "交付登录功能" \
  --acceptance "可以登录" \
  --to pm \
  --wait 5 \
  --wait-state succeeded \
  --export recordings/tutorial-rework/run.json \
  --json
```

期望根任务：

```json
{
  "id": "t1",
  "state": "succeeded",
  "issuer": "human",
  "assignee": "pm",
  "goal": "交付登录功能",
  "acceptance": "可以登录",
  "progress": [],
  "result": {
    "artifact": "login_v2.py"
  },
  "failure_reason": null,
  "rejections": 0,
  "children": [
    "t2"
  ]
}
```

`t1` 的 `children` 里只有一个 `t2`，说明 PM 把工作委派给了 dev。子任务的细节在录制里，
可以直接回放查看：

```bash
platoon replay recordings/tutorial-rework/run.json --task t2
```

期望：

```text
recording: recordings/tutorial-rework/run.json
org: rework
verified: true
model_calls: 10
message_count: 5
task_event_count: 9
human_action_count: 1
tasks:
  t2:
    id: t2
    state: succeeded
    issuer: pm
    assignee: dev
    goal: 实现登录接口
    acceptance: 单测通过
    progress:
    - 完成 80%
    - 补上错误处理
    result:
      artifact: login_v2.py
    failure_reason: null
    rejections: 1
    children: []
```

重点看三个字段：

- `state: succeeded`：返工后最终通过验收。
- `rejections: 1`：被打回一次。
- `progress` 有两条：说明 dev 确实重做了一轮，而不是复用第一次的结果。

---

## 3. 闭环里每一步发生了什么

| 步骤 | 触发方 | 任务状态变化 | 你能观察到什么 |
| --- | --- | --- | --- |
| 人类下发目标 | `human` | 创建 `t1`（`accepted`） | `t1.issuer == "human"`、`assignee == "pm"` |
| PM 委派 | `pm` | 创建 `t2`（`accepted`），`t1` 仍在运行 | `t1.children == ["t2"]` |
| dev 开始执行 | `dev` | `t2` 从 `accepted` 到 `running` | `agents()` 里 dev 为 `active` |
| dev 交付 | `dev` | `t2` 从 `running` 到 `delivered` | `t2.result.artifact == "login_v1.py"` |
| PM 打回 | `pm` | `t2` 回到 `running`，`rejections += 1` | dev 收到 `task_rejected`，带上原因 |
| dev 重做并交付 | `dev` | `t2` 再次 `delivered` | `t2.result.artifact == "login_v2.py"` |
| PM 验收通过 | `pm` | `t2` 从 `delivered` 到 `succeeded` | `t2.rejections == 1` |
| PM 交回人类 | `pm` | `t1` 从 `running` 到 `succeeded` | `t1.result.artifact == "login_v2.py"` |

关键规则：

- **agent 发起的任务要验收。** dev 成功交付后先进入 `delivered`，不会自动完成；必须由发起方
  `accept` 或 `reject`。
- **人类发起的任务不额外验收。** 成功交付后直接进入 `succeeded`，因为不存在「人类 agent」来点通过。
  这就是上一篇没有出现 `delivered` 的原因。
- **打回必须带原因。** 原因会进入 dev 的下一轮上下文，重做时据此修正。
- **打回会清空上一次结果。** 重做失败时不会残留旧产出。
- **验收通过保留结果。** `result` 会一直保留在任务快照、录制和最终交付里。

---

## 4. 成功、失败、取消

验收闭环不只处理成功路径：

| 场景 | 结果 |
| --- | --- |
| agent 交付成功 | 进入 `delivered`，等发起方验收 |
| 人类发起的任务交付成功 | 直接 `succeeded` |
| 执行方交付失败 | `failed`，`failure_reason` 保存原因，通知发起方 |
| 打回未超限 | 回到 `running`，通知执行方带原因重做 |
| 打回超过 `max_rejections` | 转入 `awaiting_human`，监督者状态同步为 `awaiting_human` |
| 人类取消任务 | 任务及其未结束子任务递归进入 `cancelled` |
| 停止组织（`stop` / `quit`） | 所有未结束任务进入 `cancelled`，`failure_reason` 为 `org_stopped` |

失败不会被静默吞掉：发起方会收到 `task_failed`，任务快照里能看到 `state: failed` 和
`failure_reason`。

---

## 5. 打回超限后人工接管

当 `rejections` 超过上限，任务停在 `awaiting_human`，自动流程暂停。人类有三种处理方式：

```text
takeover <task-id> continue <指示>       # 带着人工指示让执行方继续做
takeover <task-id> deliver <JSON 结果>   # 人类直接给出结果并结束任务
takeover <task-id> cancel                # 放弃该任务
```

`deliver` 的 JSON 在交互式 shell 中要用单引号包住，例如
`takeover t2 deliver '{"artifact":"manual.zip"}'`；详细说明见
[成员、邀请与人工审批](04-members-and-approval.md)。

例如在交互式 shell 中：

```text
tasks
# 看到 t2 的状态为 awaiting_human
takeover t2 continue 先补错误处理再提交
task t2
supervisor
```

`takeover continue` 后任务回到 `running`，执行方会收到一条 `instruction`，内容就是你在命令里写的
指示。之后仍走正常的交付与验收流程。

> 只有 `awaiting_human` 的任务可以接管；对终态任务会得到 `task_already_ended`，对其他状态会得到
> `invalid_state`。如果组织由 `platoon serve` 托管，可以在另一个终端用顶层
> `platoon approvals` / `platoon takeover` 完成同样的操作，详见
> [成员、邀请与人工审批](04-members-and-approval.md)。

---

## 6. 用回放验证闭环

回放不调用模型，只按录制里的模型回合和人类操作位置重建运行：

```bash
platoon replay recordings/tutorial-rework/run.json --task t1
```

输出 `verified: true` 表示：

- 回放得到的任务状态与录制一致；
- 人类操作位置与录制一致；
- 没有偷偷调用模型。

也可以回放仓库自带的示例录制，不需要先跑组织：

```bash
platoon replay examples/demo/run.json --task t1
```

如果录制损坏或结构不合法，命令会返回稳定的 `invalid_recording` 错误，而不是 traceback。

---

## 7. 验收闭环检查清单

- [ ] `t1` 为 `succeeded`，`children` 包含 `t2`
- [ ] `t2` 为 `succeeded`，`rejections` 为 1
- [ ] `t2.progress` 包含重做前的进度和重做后的进度
- [ ] `t1.result.artifact` 是最终交付物
- [ ] 回放输出 `verified: true`
- [ ] 能说清 `delivered` 和 `succeeded` 的区别
- [ ] 知道打回超限后去哪个状态、用什么命令接管

遇到报错或不符合预期的行为，查 [FAQ](FAQ.md)；完整字段、错误码与 API 说明见
[用户指南](../USER-GUIDE.md)。
