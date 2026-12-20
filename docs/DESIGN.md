# Platoon 内部设计（W-01 定稿）

> 状态：2026-12-10 由 W-01 评审定稿，替代 `docs/coordinator/02-design.md`。
> 本文档描述实现方式，**不是契约**。契约只有 `FEATURES.md` 与 `tests/e2e/harness/`。
> 只要 e2e 测试仍然全绿，内部实现可以偏离本文；但偏离必须在一个 PR 里写明理由，
> 并同步修改本文档。改动外部行为必须先走 FEATURES.md / 场景 / 用例的流程。
>
> W-01 的评审范围：`tests/e2e/harness/harness.py`、`scripted_model.py`、
> `fake_llm.py`、`org_spec.py`、全部 63 个 MVP 用例，以及 `docs/specs/mvp-scenarios.md`。
> 评审发现的用例阻塞项与待裁决语义分别见第 0.2 节和第 19 节。

---

## 0. W-01 评审结论

### 0.1 相对 02-design 的修正

以下不是“新功能”，而是原设计在对照契约和用例后必须补细或纠正的地方。实现节点应以本文为准。

1. **回放是同步操作。** `api.replay()` 必须在返回前把录制重放到终点；测试返回后立即查询最终状态。
2. **预算失效点提前。** `used >= limit` 在“本次扣费之后、取下一回合/执行本次模型输出之前”判定；否则
   `F-BUDGET-001-a` 的 `model.remaining("dev") == 1` 不可能成立。
3. **工作区对每个 agent 都创建。** 不只是有写权限的 agent：`qa` 只有 `run_tests`，也必须有自己的 worktree。
   用 detached HEAD 创建，不创建分支、不改用户仓库的工作目录和当前分支。
4. **`stop()` 必须幂等。** 测试显式 `stop()` 后，fixture 的清理还会再调用一次；第二次必须安全返回。
5. **明确 agent 生命周期切换规则。** 启动即 `standby`；有 `accepted/running` 任务时为 `active`；
   交付成功后即可回到 `standby`，不必等验收。
6. **明确“当前任务/动作目标”。** 一轮里 `delegate/report/deliver` 的目标任务、`accept/reject` 的目标交付，
   都从触发事件与当前轮次上下文推导。见第 6.6 节。原设计没有定义这一点，实现时极易出错。
7. **明确轮次与观察的精确格式。** 见第 6.4、7、8 节，含 `action_result`、`task_failed` 等的字段。
8. **录制导出也走调度线程。** 运行中导出必须取得一致快照；回放的人类操作位置、同步终态、模型调用计数都要明确。
9. **依赖图补上 `replay`，并区分“调度基础设施”和“业务模块”。** 见第 2 节。
10. **启动顺序固定，先校验与模型检查，再创建资源。** 非法声明或模型不可用时不能留下 worktree，
    也不能调用任何模型（`F-ORG-002-a`、`F-AGENT-001-b`）。

### 0.2 阻塞项：`F-TASK-007-a` 的脚本不是合法回合

`tests/e2e/test_task.py::test_F_TASK_007_a_goal_shows_its_full_delegation_chain` 的 pm 脚本中
混入了两个 `expect_error` 函数对象：

```python
model.script(
    "pm",
    turn("delegate", to="dev", ...),
    turn("delegate", to="qa", ...),
    WAIT,
    expect_error,      # ← 不是 turn(dict)，也不是 None
    turn("accept"),
    WAIT,
    expect_error,      # ← 同上
    turn("accept"),
)
```

`ScriptedModel.next_turn` 会把它们原样返回。任何遵守 `scripted_model.py` 契约（回合是 dict 或 `None`）的实现，
都会在 pm 收到第一次 `task_delivered` 时拿到一个函数：要么抛 `AttributeError`，要么把它当非动作处理。
若当 `WAIT` 处理，两个 `accept` 会错位，仍有子任务无法 `succeeded`；若当 no-op 继续，则依赖了契约之外的语义。

这是用例/基础设施问题，不是设计可以绕过的问题。W-01 **不修改测试**，请协调者裁决后由第 4 步负责人修复。
建议改成（按“每个 `task_delivered` 占一轮”重排）：

```python
model.script(
    "pm",
    turn("delegate", to="dev", ...),
    turn("delegate", to="qa", ...),
    WAIT,
    turn("accept"),
    WAIT,
    turn("accept"),
)
```

### 0.3 外部行为未定义的开放问题

见第 19 节。第 19 节的条目不是本文档能决定的，**不能被测试当作验收依据**；在裁决前，实现可以暂按
“建议默认”推进，也可以对未覆盖路径抛 `NotImplementedError`，但必须在 PR 里注明。

### 0.4 阶段二补充（2026-12-12）

1. **回放按输入序号注入人类操作。** `human_actions.after_seq` 是“该操作被处理前已处理的输入数”。
   回放时 Org 对每个内部事件和人类操作都推进同一个输入序号；调度 tick 在每个输入边界检查并注入
   `submit/publish/cancel/takeover/stop`，不再在回放开始时一次性注入。
2. **回放是带校验的同步操作。** 到达终点后比较录制与重放的任务状态事件序列、人类操作位置与模型
   调用次数；不一致抛 `replay_diverged` 并给出第一个分叉点。录制结构非法抛 `invalid_recording`。
3. **运行期模型故障可恢复。** `llm.check` 通过后 `complete()` 仍可能失败。当前任务以
   `model_unavailable` 失败并通知发起方；调度线程与组织保持可用。
4. **CLI 回放是一等入口。** `platoon replay <recording>` 使用与 API 相同的同步回放和一致性校验，
   不要求用户提供模型对象；`run --export` 与 `replay` 组成可验收的闭环。

---

## 1. 设计目标与约束

按优先级：

1. **确定性。** 同样的输入和模型输出，必须得到同样的任务 ID、事件顺序和结果。这是 `F-REC-002`
   与 V2 回归门禁的前提。
2. **可测。** 所有时间阈值可配置并压到亚秒级；模型、工作区、时钟可替换。
3. **简单。** MVP 单进程。不提前做分布式、持久化、插件系统、异步模型调用。

其他硬约束：

- Python 3.11+；只依赖标准库与 `pyyaml`（MVP）。
- `src/platoon/**` 不得 import `tests/**`。harness 里的常量与形状是外部契约，实现用相同的字面量在
  `errors.py` 中维护。
- 未被本工作项实现的公开路径继续抛 `NotImplementedError`，不要返回占位值。

---

## 2. 模块划分与依赖

```
src/platoon/
  api.py          公开入口：launch / replay / compare / load_recording；异常转换
  errors.py       PlatoonError(code, location=None, reason=None) 与错误码常量
  spec.py         读取、校验组织声明 → 不可变 OrgSpec / RoleSpec
  ids.py          每个 Org 私有的确定性 ID 生成器：t1,t2…；m1,m2…；e1,e2…
  clock.py        时钟抽象：真实单调时钟；回放时替换为逻辑时间
  scheduler.py    单线程调度循环：入站命令队列、事件 FIFO、定时器、快照发布
  org.py          Org：实现 OrgHandle，持有全部运行时状态与人作为组织根节点
  task.py         Task 数据与状态机；唯一允许改任务状态的地方
  agent.py        AgentRunner：事件 → 轮次 → 动作；生命周期；hang/心跳标记
  actions.py      动作执行：委派、汇报、交付、打回、验收、读写知识、发布、工具、花费
  bus.py          进程内发布订阅 + key 表达式匹配；将来替换为 Zenoh
  kb.py           共享知识：单一写入者、版本号
  budget.py       预算账本
  supervisor.py   监督者：失联、违规/暂停、降级/人工接管、事件列表、状态聚合
  recorder.py     录制：消息、任务事件、模型调用、组织声明、人类操作位置
  replay.py       回放：读取录制，构造 replay 模式的 Org，同步重放
  compare.py      回放对比：候选声明/模型下重跑，输出任务、预算与调用次数差异
  llm.py          LLM 决策循环：上下文、调用、解析、重试；返回 turn 与 cost
  workspace.py    每个 agent 的 git worktree；路径约束；变更 diff；清理
  tools.py        内置工具 read_file / write_file / run_tests
```

### 2.1 依赖方向

只允许向下依赖，禁止反向依赖：

```
api
├── org
│   ├── scheduler
│   ├── agent ── llm
│   │              └── errors, clock
│   ├── supervisor
│   ├── recorder
│   ├── actions
│   ├── task, bus, kb, budget, workspace, tools
│   └── spec, ids, clock, errors
├── replay ── recorder, org
└── compare ── recorder, replay, org, spec
```

- `scheduler.py` 是基础设施：只依赖 `clock`、`errors` 和传入的回调/队列，不 import 业务模块。
- `actions.py` 是“任务动作”的唯一实现点，可以依赖 `task/bus/kb/budget/workspace/tools/ids/errors`，
  不得依赖 `org/scheduler/agent/supervisor/recorder`。
- `llm.py` 只负责“得到合法 turn + cost”，不直接改预算；扣费由 `agent`/`actions` 通过 `budget` 完成。
- `replay.py` 复用 `org` 与 `scheduler`，不复制任务/监督逻辑。
- `api.py` 把内部异常统一转换成带 `.code` 的 `PlatoonError`（内部 bug 除外，见第 16 节）。

---

## 3. 组织声明、启动与查询

### 3.1 组织声明形状

以 `tests/e2e/harness/org_spec.py` 的 `to_dict()` 为准：

```yaml
org: mvp
roles:
  pm:
    reports_to: null          # 顶层角色为 null；不能引用未定义角色
    subscribe: [org/eng/**]
    tools: []
    budget: 10000
    model: scripted
    duty: "..."               # 可选
knowledge:
  policy/code-style: {owner: pm, value: "PEP 8"}
supervision:
  heartbeat_timeout_s: 0.5
  max_rejections: 2
  max_violations: 2
  max_invalid_outputs: 2
rate_limit:                   # 可选；省略或 max_requests=0 表示不限制
  max_requests: 60
  window_s: 60
workspace:                    # 可选
  repo: /path/to/git/repo
  test: "/usr/bin/python check.py"
  shell: auto                 # 可选：auto/direct/sh/bash/powershell/pwsh/cmd
engine:                       # 可选：外部执行引擎
  type: agent-runtime         # 当前只支持 agent-runtime
  url: http://127.0.0.1:7419
  provider: openai
  token_env: AGENT_RUNTIME_TOKEN
  workspace: /path/to/agent-workspace   # 可选
  trace_dir: /var/log/tracekit/agent-runtime  # 可选
  timeout_s: 120
```

MVP 校验规则：

- `org` 必须是非空字符串；`roles` 非空；角色名唯一（YAML map 天然保证）；
  每个角色必须有 `reports_to`、`budget`、`model`。
  `subscribe`、`tools` 缺失按空列表处理；`duty` 可选。
- `reports_to` 为 `null` 表示直属人类；否则必须是已定义角色。
- 汇报关系不得成环（含自指）。错误 `location` 用 `roles.<name>.reports_to` 形式，
  `reason` 必须包含环上的角色名。
- `budget` 是非负整数。`tools` 中的名字必须属于内置工具集合。
- `knowledge` 中每条必须有 `owner`（已定义角色）和 `value`。
- `supervision` 缺省时使用与标准组织一致的默认值；数值必须为正。
- `rate_limit` 可选；`max_requests` 是非负整数，`window_s` 是正数。`max_requests=0` 表示不限制。
- `workspace` 若存在，`repo` 必须是存在且已有至少一个 commit 的 git 仓库；`test` 非空。
  `shell` 可选，默认 `auto`；只接受 `auto` / `direct` / `sh` / `bash` / `powershell` /
  `pwsh` / `cmd`，非法值报 `invalid_org_spec`，`location` 为 `workspace.shell`。
- `engine` 可选；`type` 只接受 `agent-runtime`，`url` 必须是 http(s) 地址，
  `provider` / `token_env` 非空，`timeout_s` 为正数。`workspace` / `trace_dir`
  的相对路径按声明文件所在目录解析。存在 `engine` 时，非 `scripted` 角色的决策
  经该引擎产生；启动检查失败以 `model_unavailable` 拒绝启动。
- 多余字段忽略（向前兼容）。

### 3.2 启动顺序

`launch()` 必须严格按以下顺序执行，任何一步失败都不能留下半启动状态：

1. 读文件 → YAML 解析 → 校验声明。失败抛 `PlatoonError(code="invalid_org_spec", location=..., reason=...)`。
   此时不创建调度线程、不创建 worktree、不调用模型。
2. 对每个非 `scripted` 的模型名去重后调用 `llm.check(model)`。任何异常都转成
   `PlatoonError(code="model_unavailable", reason="<异常/模型名>")`，且不启动任何 agent。
   `llm` 为 `None` 而声明里有非 `scripted` 角色时的行为见第 19 节 Q-04。
3. 创建 recorder、worktree（若有工作区）、全部 `AgentRunner`（初始 `standby`）和 `Org`。
   失败则清理已创建的 worktree 后抛错。
4. 发布初始快照，启动调度线程。
5. `launch()` 在初始快照可查询后才返回。

测试可在返回后立即查询 `agents()` 并看到 `standby`（`F-ORG-001-a`）。

### 3.3 人类操作者与组织树

- 组织树根是伪成员 `human`，不出现在 `agents()` 里。
- 未声明 `members` 时，组织自动拥有 owner `human`；`submit()` 产生的根任务 `issuer == "human"`，
  保持旧行为。声明 `members` 后，`submit(..., actor=...)` 的 `issuer` 是实际成员，省略时用第一个 owner。
- owner / admin 可以取消任意非终态任务（不限于自己发起的任务）；member 只能取消自己发起的任务。
  权限矩阵、邀请与审计见 `membership.py` 与 `FEATURES.md` 第 16 节。
- `agents()` 返回 `name -> {"role", "reports_to", "state", "model", "duty"}`；没有 duty 时为 `None`。
- `tree()` 返回 `{"name": "human", "children": [...]}`。每个角色节点为
  `{"name", "state", "children"}`，多个顶层角色按声明顺序作为 human 的子节点。
- 所有查询返回深拷贝，调用方修改返回值不能影响运行时。

### 3.4 查询与快照

- `task()` 返回契约字段全集：
  `{"id", "state", "issuer", "assignee", "goal", "acceptance", "progress", "result", "failure_reason",
  "rejections", "children"}`。有工作区且执行方成功交付时，`result` 还含 `"change"`。
- `progress` 是按时间顺序的字符串列表；`children` 是按创建顺序的任务 ID 列表。
- `supervisor()`、`budget()`、`violations()`、`received()`、`kb_get()` 的形状见 harness 注释。
- 查询读取调度线程在处理完每个输入后发布的不可变快照。`launch()` 返回前必须有初始快照。
- `stop()` 之后所有查询仍可用；终态数据不得被清理。
- 未知任务/agent 的查询行为见第 19 节 Q-02。

---

## 4. 并发与调度模型

**单线程、协作式、确定性。** 不要一个 agent 一个线程。

- `Org` 启动一个后台线程，只在这个线程里修改运行时状态。
- 测试线程调用 `submit / cancel / takeover / publish / stop / export_recording` 时，把命令放进
  线程安全入站队列，然后同步等待 `Future`：调度线程处理完并更新快照后才返回结果或抛 `PlatoonError`。
- 查询读快照；`export_recording` 是命令，因为它需要一致视图。
- 调度循环：
  1. 按到达顺序处理入站命令；
  2. FIFO 取出一个内部事件，交给目标 agent 同步跑完一轮；
  3. 刷新存活信号（未 `hang`、未 `exited` 的 agent）；
  4. 检查到期定时器（心跳）；
  5. 若有状态变化，发布新快照；
  6. 无事可做时等待，最长约 5 ms，避免空转。
- 内部事件队列严格 FIFO。一轮中产生的多个事件按动作产生顺序入队。同一个 agent 的事件按队列顺序
  一次只处理一轮，保证事件顺序可复现。
- 心跳依赖真实单调时钟，但只用于“是否失联”的判定，不参与任务 ID、事件顺序或结果；回放时改用
  录制中的逻辑事件（见第 15 节）。
- `stop()` 幂等：第一次取消所有非终态任务并把 agent 置为 `exited`；之后再次调用立即返回。
- 调度线程遇到内部异常时：记录异常、让等待中的命令抛出它、标记组织失败；不得静默吞掉，也不得
  把内部 bug 伪装成“功能未实现”。

---

## 5. 确定性

- ID 生成器挂在 `Org` 实例上，每个 Org 从 1 开始：任务 `t1,t2…`、消息 `m1,m2…`、事件 `e1,e2…`。
  不使用 uuid、时间戳或全局计数器。回放重建 Org 时从 1 重新计数，因此 ID 自然一致。
- 所有有序集合用 list 或“插入顺序的 dict”；需要遍历 set 时先排序或转 list。不得让 set 迭代顺序参与结果。
- 时间只影响心跳/超时。任务顺序由事件产生顺序决定，不由时间戳排序决定。
- 随机性为零。若将来引入并发，必须把所有输入回投调度线程。

---

## 6. 任务模型与状态机

### 6.1 Task 数据

```
Task:
  id: str
  issuer: str | None      # agent 名或 "human"
  assignee: str           # agent 名
  parent: str | None      # 父任务 id
  goal: str
  acceptance: str
  state
  progress: list[str]
  rejection_reasons: list[str]  # 内部字段；供重做时的 LLM 上下文与审计
  result: dict | None
  failure_reason: str | None
  rejections: int
  children: list[str]
```

`task.py` 是唯一允许修改任务状态的地方；非法转换抛内部异常。每次状态变化（含瞬时 `degraded`）
写一条录制的 `task_events: {"task", "state"}`。

### 6.2 状态转换

| 当前 | 触发 | 新状态 | 副作用 |
| --- | --- | --- | --- |
| `accepted` | 执行方开始本轮 | `running` | 记录；agent 进入 active |
| `running` | `deliver(success)`，issuer 是 agent | `delivered` | 保存 result（含工作区 diff）；通知 issuer `task_delivered`；本轮结束 |
| `running` | `deliver(success)`，issuer 是 human 或组织成员 | `succeeded` | 保存 result；不经过验收 |
| `running` | `deliver(failure)` | `failed` | `failure_reason = reason`；通知 issuer `task_failed`；本轮结束 |
| `running` | 失联 | `failed` | `failure_reason = assignee_lost`；通知 issuer |
| `running` | 预算耗尽 | `failed` | `failure_reason = budget_exhausted`；通知 issuer |
| `running` | 违规超限被暂停 | `failed` | `failure_reason = agent_suspended`；通知 issuer |
| `running` | 连续无效输出超限 | `failed` | `failure_reason = invalid_output`；通知 issuer |
| 任意非终态 | 人类取消 / `stop` | `cancelled` | 先递归取消非终态子任务；`stop` 时 `failure_reason = org_stopped`。人类取消通知执行方 `task_cancelled`，若被取消任务的发起方是 agent 也通知发起方；`stop` 只通知执行方 |
| `delivered` | `reject`，`rejections+1 <= max` | `running` | `rejections += 1`；追加 reason 到内部 `rejection_reasons`；清空 result；通知执行方 `task_rejected(reason)` |
| `delivered` | `reject`，`rejections+1 > max` | `degraded` → `awaiting_human` | `rejections += 1`；追加 reason；同一处理步骤内进入 `awaiting_human`；监督者转 `awaiting_human`；**不再**通知执行方重做 |
| `delivered` | `accept` | `succeeded` | 保留 result |
| `awaiting_human` | 人工 `continue` | `running` | 清空旧 result；给执行方发 `instruction(text)`；监督者重算 |
| `awaiting_human` | 人工 `deliver` | `succeeded` | `result = payload`；通知发起方 agent（若有）；监督者重算 |
| `awaiting_human` | 人工 `cancel` | `cancelled` | 通知发起方 agent（若有）；监督者重算 |
| 终态 | `cancel` / 人工操作 | 终态 | 拒绝：`task_already_ended`，状态不变 |

要点：

- “超过上限”指 `> max_rejections`：上限 2 时第 3 次打回触发。测试期望此时 `rejections == 3`。
- `degraded` 只作为同一处理步骤中的瞬时状态写入录制；快照不会在 `degraded` 与 `awaiting_human`
  之间发布，因此外部查询到的是 `awaiting_human`。
- 打回后回到 `running` 时必须清空上一次的 `result`，否则重做失败时会残留旧产出。
- 失败任务的 `failure_reason`：执行方 `deliver(failure)` 用模型给出的 reason 原文；
  其余系统原因使用 harness 的 `REASON_*` 字面量。
- `rejection_reasons` 是内部字段，不出现在 `task()` 契约里；LLM 上下文用它提供全部打回原因
  （`F-AGENT-007-b`）。
- 取消由人类发起时 `failure_reason` 为 `None`；`stop()` 发起时为 `org_stopped`。
- 根任务由 `submit` 创建，`issuer = human`。agent 委派产生的子任务 `issuer = 委派方`。
- 被拒绝的 `delegate` 不创建子任务，父任务 `children` 不变。

### 6.3 事件通知

| 事件 | 收件人 | 触发时机 |
| --- | --- | --- |
| `task_assigned` | 执行方 | 任务创建（含人类 submit 的根任务） |
| `task_delivered` | 发起方 agent | 下级成功交付 |
| `task_rejected` | 执行方 | 未超限的打回 |
| `task_failed` | 发起方 agent | 任务失败，含 `failure_reason` |
| `task_cancelled` | 执行方；发起方 agent（若有） | 任务被取消 |
| `instruction` | 执行方 | 人工接管 `continue` |

人类是 issuer 时没有“收件 agent”，不产生投递给 human 的回合；人类通过查询观察。

### 6.4 事件的观察 payload

所有观察都是 dict，且必有 `"event"`。`task` 字段是任务快照（至少含契约字段）：

```
{"event": "task_assigned",  "task": {...,"state":"accepted"|"running"}}
{"event": "task_delivered", "task": {...}}
{"event": "task_rejected",  "task": {...}, "reason": str}
{"event": "task_failed",    "task": {...,"state":"failed","failure_reason":...}}
{"event": "task_cancelled", "task": {...}}
{"event": "instruction",    "task": {...}, "text": str}
{"event": "action_result",  "action": str, "ok": bool, "result": Any, "error": str | None}
```

### 6.5 取消与停止

- 取消一个任务时，先取消它所有非终态子任务，再取消自己。每个被取消任务的执行方都收到
  `task_cancelled`（若 agent 可接收）。`F-TASK-006-a` 断言 dev 收到了它。
- `stop()` 取消所有非终态任务（包括 `delivered`、`awaiting_human`），原因 `org_stopped`，
  然后把所有 agent 置为 `exited`。stop 之后查询仍可用，且可重复调用。

### 6.6 当前任务与动作目标

动作必须知道作用在“哪个任务”上。MVP 约定：

- 一轮由某个事件触发。事件里的 `task` 是该事件的上下文任务。
- `task_assigned`、`task_rejected`、`instruction`：执行方的当前任务就是事件里的任务。
- `task_delivered`：`accept` / `reject` 的目标是该事件里的**子任务**；执行方的“当前任务”（若需要
  `delegate`）是子任务的 parent，且 parent 的 assignee 必须是该 agent。
- `task_failed`、`task_cancelled`：事件任务是子任务；若 actor 是 parent 的 assignee 且 parent 非终态，
  当前任务是 parent；否则当前任务为事件任务。
- 同一个 agent 可以同时持有多个非终态任务，MVP 不做“一个 agent 只能一个任务”的限制；一轮只处理一个
  事件，动作始终作用在由该事件推导出的目标任务上，因此顺序仍确定。
- `report` / `deliver`：目标必须是 actor 为 assignee、状态为 `accepted/running` 的任务；
  本轮开始时先把 `accepted` 置为 `running`。
- `delegate`：parent 是 actor 的当前任务；子任务 `issuer = actor`、`assignee = to`。
- 动作在当前任务上非法、且契约没有定义错误码时，返回 `action_result(ok=False)`，
  使用内部错误码（见第 19 节 Q-07），不得抛到调度线程外。

---

## 7. Agent 生命周期与轮次

### 7.1 生命周期

契约状态：`unconfigured / standby / active / suspended / exited`。

- 启动后所有角色为 `standby`。MVP 不使用 `unconfigured`，它是给未来动态组织预留的。
- `active` 的判定：该 agent 至少有一个 `accepted/running` 的任务。
  - `delivered`、`awaiting_human` 不算 active；所以 `dev` 交付成功后即可回 `standby`（`F-LIFE-001-b`）。
  - 打回使其任务回到 `running` 时，重新进入 `active`。
- 违规数超过 `max_violations` 后进入 `suspended`，不再取任何回合；MVP 没有人工恢复暂停的操作。
- `stop()` 后所有 agent 为 `exited`。
- `hang` 是独立于生命周期的“不再存活/不再取回合”标记。被 hang 的 agent 仍可能是 `standby/active`，
  但调度器不会给它新回合，也不再刷新它的 `last_seen`。

### 7.2 轮次算法

调度器把一个事件交给目标 agent 后，在该调度线程里同步跑完这一轮：

1. 如果目标 agent 处于 `suspended`、`exited` 或已 `hang`，不跑轮次；事件仍按第 6 节规则处理定时器/后续。
2. 把触发事件作为第一次观察，必要时把 `accepted` 任务置为 `running`。
3. 取一个回合：
   - `model == "scripted"`：`model.next_turn(role_name, observation)`；`role_name` 是角色名（如 `"dev"`），
     不是模型名。
   - 其他模型：走 `llm.py` 的决策循环，但产出同样是“回合”。
4. 执行回合并得到 `action_result`；把 `action_result` 作为下一次观察。
5. 结束条件（任一满足即结束本轮）：
   - 取回 `None`；
   - 取回 `{"action":"wait"}`（不产生 `action_result`）；
   - 刚执行完 `deliver`；
   - 刚执行完 `hang`；
   - 任务因失败/暂停/预算耗尽/取消而结束；
   - LLM 连续无效输出超限。
6. 本轮结束后重新计算 `active/standby`（除非 `suspended/exited`）。

同一轮内，一个事件只开始一次；连续动作不等待新事件。

### 7.3 脚本化模型路径

- `ScriptedModel.calls` 记录每一次 `next_turn` 调用，包括返回 `None` 的最后一次。
- 正常回合必须是 dict 且 `action` 在词表中；`WAIT` 是 `{"action":"wait"}`。
- 非 dict 且非 `None` 的回合不在契约内；当前用例里存在这样的问题，见第 0.2 节。
- 一个角色脚本耗尽后返回 `None`，本轮结束，不产生手自动作。

### 7.4 LLM 路径

见第 13 节。两条路径在“拿到回合”之后共用同一套 `actions.py`。

---

## 8. 动作语义

所有动作返回 `action_result: {"event":"action_result","action", "ok", "result", "error"}`。
`ok=True` 时 `error=None`；`ok=False` 时 `result=None`，`error` 是错误码。

| 动作 | 前置条件 | 效果 | 失败错误 |
| --- | --- | --- | --- |
| `delegate` | 有当前任务；`to` 是 actor 的直接下级 | 创建 `accepted` 子任务并通知 `task_assigned` | `not_direct_subordinate` |
| `report` | 当前任务 `running/accepted` | 追加 progress，不改任务状态 | 内部错误码 |
| `deliver` | 当前任务 `running`，actor 是 assignee | 见 6.2；工作区成功交付时加 `change` | 内部错误码 |
| `reject` | 目标子任务为 `delivered`，actor 是 issuer | 见 6.2 | 内部错误码 |
| `accept` | 目标子任务为 `delivered`（或已由人工交付为 `succeeded`），actor 是 issuer | 转 `succeeded`；已是 `succeeded` 时幂等确认 | 内部错误码 |
| `call_tool` | `tool` 在 actor 的 `tools` 中 | 见第 14 节 | `tool_not_allowed` / `outside_workspace` |
| `read_kb` | key 存在 | 返回 `{"value","version","owner"}` | `kb_not_found` |
| `write_kb` | actor 是 key 的 owner；可选 `base_version` 与当前版本一致 | 版本 +1；写入新值 | `kb_not_owner` / `kb_version_conflict` / 缺失 key 见 Q-03 |
| `publish` | — | 交给 bus 立即投递，不触发 agent 轮次 | — |
| `hang` | — | 标记不再存活、不再取回合；结束本轮 | — |
| `spend` | — | 扣预算；随后做预算失效判定 | — |
| `wait` | — | 结束本轮，不产生 `action_result` | — |

说明：

- `deliver(success)` 的 `result` 是回合参数去掉 `action`、`status` 后的 dict。
  例如 `{"status":"success","artifact":"login.py"}` → `result = {"artifact":"login.py"}`。
  有工作区时再合并生成的 `"change"`。
- `deliver(failure)` 的 `reason` 原文写入 `failure_reason`，`result = None`。
- 人工 `deliver` 的 payload 直接作为 `result`（必须是 dict；测试传的是 dict）。
- 被拒绝的动作同样产生 `action_result`；未授权工具、越界路径要记违规（第 9 节）。
- `publish` 只影响 `received()`，不影响任务/agent 轮次（`F-COMM-001` 没有要求触发 agent）。

---

## 9. 监督者

### 9.1 心跳与失联

- 每个 agent 有 `last_seen`。调度器每轮刷新所有未 `hang`、未 `exited` 的 agent；被 `hang` 的不再刷新。
- 定时器检查：对每个未 `exited` 且存在 `accepted/running` 任务的 agent（**包括被 hang 的**），
  若 `now - last_seen > heartbeat_timeout_s`，判为失联。正常 agent 每轮都刷新，因此只有 hang 后才会超时。
- 失联时，该 agent 所有 `accepted/running` 任务以 `assignee_lost` 失败，并通知各自 issuer。
  `delivered` 任务不算“执行方进行中”，不能因为执行方失联而失败。
- 空闲 agent 的 `last_seen` 一直在刷新，因此永远不会被判失联（`F-SUP-001-b`）。
- hang 后不再取回合；任务在超时后失败（`F-SUP-001-a`）。

### 9.2 违规与暂停

- 未授权工具、越出工作区各记 1 次违规；操作被拦截、不执行。
- `violations > max_violations` 时：
  - agent 进入 `suspended`；
  - 它所有 `accepted/running` 任务以 `agent_suspended` 失败并通知 issuer；
  - 监督者事件列表追加 `{"kind":"agent_suspended","agent":<name>,"task":<task_id>}`（task 可为 None）；
  - 本轮立即结束，不再取下一回合。
- 违规计数按 agent 查询，初始为 0。

### 9.3 监督状态

`supervisor()` 返回 `{"state", "reason", "task", "events"}`。

- 令 `waiting` 为所有 `awaiting_human` 任务，按创建顺序排列：
  - 空：`state = "normal"`，`reason = None`，`task = None`；
  - 非空：`state = "awaiting_human"`，`task = waiting[0]`，`reason` 是可读字符串，
    例如 `"任务 t3 连续打回 3 次，超过上限 2，等待人工接管"`。
- 契约里还有 `degraded`。MVP 中任务降级与等待人工在同一处理步骤完成，外部只能观察到
  `awaiting_human`；`degraded` 作为任务瞬时状态写入录制，不发布到监督者快照。
- 多个 `awaiting_human` 任务同时存在时的指针规则是建议，见 Q-05。
- `events` 是 append-only 列表，元素是 `{"kind", "agent", "task"}`；`agent`/`task` 可为 `None`。
  失联、暂停、降级都可以记录；`F-SUP-001-b` 只要求空闲 agent 不产生事件。

### 9.4 人工接管

只允许对外部可观察到的 `awaiting_human` 任务执行（其他状态的行为见 Q-01）：

- `continue(payload: str)`：任务回到 `running`，清空旧 result，给执行方发 `instruction(text=payload)`。
- `deliver(payload: dict)`：任务直接 `succeeded`，`result = payload`。
- `cancel`：任务 `cancelled`，给执行方发 `task_cancelled`（若可接收）。
- 处理完立刻重算监督者状态；没有等待任务时回到 `normal`。

---

## 10. 预算

- 每个 agent 一份账本：`used`（初始 0）与 `limit`（来自声明）。
- 以下操作在发生时立即扣费：
  - 动作 `spend(amount)`；
  - 每次真实模型调用 `complete()` 返回的 `cost`（包括无效输出和 `wait` 应答；FakeLLM 的 wait 为 0）。
- **失效判定点**：每次扣费后立即检查 `used >= limit`。
  - 若本次是 `spend`：先完成扣费并产生 `action_result(ok=True)`，然后失败任务。
  - 若本次是模型调用：先计费；达到/超过上限时**丢弃本次输出的 turn，不执行**，任务直接失败。
- 预算耗尽时，该 agent 所有 `accepted/running` 任务以 `budget_exhausted` 失败并通知 issuer；
  本轮结束，不再取回合。`F-BUDGET-001-a` 要求耗尽后脚本中还剩 1 个回合没被取走。
- 已耗尽的 agent 不再取回合。新任务被委派给它时的行为见 Q-06。
- `budget(agent)` 返回该 agent 的 `{"used","limit"}`；`budget()` 返回全组织 `used` 之和与 `limit` 之和。
- 预算耗尽不等于 `suspended`；agent 生命周期仍按“是否有进行中任务”退到 `standby`。

---

## 11. 频道

- `publish(channel, body)` 是入站命令；在调度线程里立即投递给所有订阅匹配的 agent，
  每个 agent 的 `received()` 追加一次 `{"channel", "body"}`（深拷贝）。
- 不触发 agent 轮次。MVP 中频道消息只用于查询。
- key 表达式：`/` 分段；`*` 匹配恰好一段；`**` 匹配零到多段，语义与 Zenoh 一致。
- 同一 agent 的多个订阅模式都匹配时，同一条消息只投递一次。
- `received(agent)` 按投递顺序返回，stop 之后仍可查询。

---

## 12. 共享知识

- 每条：`value`、`version`（初始 1）、`owner`（角色名）。
- `read_kb(key)`：返回最新值、版本、owner；key 不存在返回 `ok=False, error="kb_not_found"`。
- `write_kb(key, value, base_version?)`：
  - actor 不是 owner → `ok=False, error="kb_not_owner"`，值和版本不变；
  - actor 是 owner → 版本 +1，值替换；
  - 声明了 `base_version` 且与当前 `version` 不一致 → `ok=False, error="kb_version_conflict"`，
    值和版本不变，`action_result.detail` 带 `{key, current_version}`（F-STATE-003）；
  - `base_version` 不是正整数 → `ok=False, error="invalid_request"`，不写入；
  - 缺失 key 的写入见 Q-03。
- 每次成功读取，把 `{key, value, version}` 记入该 agent 的读取历史，供后续 LLM 上下文使用
  （`F-AGENT-007-c`）。
- `kb_get(key)` 是外部查询：返回 `{"value","version","owner"}`；缺失 key 的行为见 Q-03。
- 单写入者与版本号都在调度线程内完成，无并发问题。写入是“检查 owner → 检查基准版本 → 递增”
  的同一次调度线程内原子操作，因此并发写入冲突检测（F-STATE-003）不需要额外锁。

---

## 13. LLM 决策循环

### 13.1 启动检查

见 3.2。每个非 `scripted` 模型名调用一次 `llm.check`；失败 `model_unavailable`，不换模型。

### 13.2 每次决策的上下文

`messages` 是 `[{"role":"system"|"user"|"assistant","content":str}, ...]`。
MVP 至少包含：

- system：岗位职责 `duty`（可能为空）、动作协议说明（动作词表 + JSON 格式）、该角色被授权的工具；
- user：当前任务的目标与验收标准、按时间顺序的 progress、收到过的全部打回原因、读取过的共享知识、
  上一个动作的结果、人工指示、触发本轮的观察事件。

测试只断言子串（`F-AGENT-003-a`、`F-AGENT-007-a/b/c`），不要求具体排版。

### 13.3 解析与无效输出

- `text` 必须是 JSON 对象；`action` 必须在动作词表中；动作必需参数齐全。否则是无效输出：
  - 不执行任何动作，不产生 `action_result`；
  - 连续无效计数 +1，立即重试；
  - 连续无效计数 `> max_invalid_outputs` 时，把当前任务以 `invalid_output` 失败并通知 issuer
    （上限 2 时第 3 次触发）。
- 任意一次有效输出（包括 `wait`）把连续无效计数清零。
- 无效输出也要计费（该次模型调用已发生）。

### 13.4 计费与压线

`complete()` 返回后先扣 `cost`，再看预算（第 10 节）。达到/超过上限时，本次输出的 turn 不执行。
`F-AGENT-009-b` 依赖这一点：预算 5，第一次花费 3 执行，第二次花费 4 后直接失败。

### 13.5 回合与结束

- 合法 `wait`：结束本轮。
- 合法 `deliver` / `hang`：执行后结束本轮。
- FakeLLM 没有更多应答时返回 `{"action":"wait"}`（cost 0），表示结束本轮。
- 运行时模型调用异常（启动检查之后才不可用）：不执行本次输出，记一条 `turn=None` 的模型调用
  （`text` 带故障原因、cost 0），把当前任务以 `model_unavailable` 失败并通知发起方，结束本轮。
  调度线程不退出，组织仍可接受后续任务；不做静默重试或换模型。

### 13.6 回放模式

回放时不调用 `llm.check` / `llm.complete` / `ScriptedModel.next_turn`。由录制回合驱动同一个循环，
见第 15 节。

---

## 14. 工作区与工具

### 14.1 创建与清理

- 声明了 `workspace` 时，为**每个** agent（有写权限、只读、只跑测试都包括）创建一个 worktree：
  - 路径放在 `record_dir` 下的独立子目录（或专用临时目录），按组织/agent 唯一命名；
  - 以当前仓库 `HEAD` 为 base，使用 `git worktree add --detach <path> <base_sha>`；
  - 不创建分支、不改用户仓库当前分支和工作目录；
  - base commit SHA 启动时记录，用于交付 diff。
- 启动失败时清理已创建的 worktree；`stop()` 时对每个 worktree 执行
  `git worktree remove --force <path>`，随后 `git worktree prune`。清理失败不得掩盖用例失败。
- 原仓库的测试文件保持原样：`F-AGENT-005-a` 断言原 `ok.txt` 仍是 `"no"`。

### 14.2 路径约束

- agent 的所有文件路径相对于自己的 worktree 根。
- `Path(root / path).resolve()` 后必须仍在 `root.resolve()` 内；`..`、绝对路径、符号链接都靠 `resolve()` 拦截。
- 越出工作区：`action_result(ok=False, error="outside_workspace")`，记 1 次违规，不执行。

### 14.3 工具

| 工具 | 参数 | 结果 |
| --- | --- | --- |
| `read_file` | `{"path"}` | `{"content": str}`（UTF-8） |
| `write_file` | `{"path","content"}` | `{}`；父目录在根目录内时创建 |
| `run_tests` | `{}` | `{"passed": bool, "output": str}` |

- `call_tool` 的工具名必须在角色的 `tools` 中，否则 `tool_not_allowed` 并记违规，不执行。
- `run_tests` 在 agent 的 worktree 中执行 `workspace.test`：用 `shlex.split`，不经过 shell；
  捕获 stdout+stderr 合并为 `output`；退出码 0 为 `passed=True`。
- 命令超时 120 秒，超时视为未通过并带上已有输出。
- 没有声明 workspace 时工具的行为见 Q-07。

### 14.4 交付变更

- 执行方 `deliver(success)` 且组织有 workspace 时，在它的 worktree 中：
  1. `git add -A`（包含新文件与删除）；
  2. `git diff --cached <base_sha>`（必要时加 `--binary`、禁用外部 diff）；
  3. 把统一 diff 放入 `task.result["change"]`。
- diff 必须能直接 `git apply -` 到原仓库（`F-AGENT-005-b`）。MVP 不定义谁在何时合并，见 D-13。

---

## 15. 录制与回放

### 15.1 录制内容

每次运行生成一份文件（推荐单个 JSON，UTF-8），包含：

- 规范化后的组织声明（回放时重建 Org 用）；
- 全部人类操作及其在调度输入序列中的位置。录制层给每个处理过的调度输入（人类命令或内部事件）
  分配递增的 `input_seq`；人类操作记录“处理前已处理的输入数” `after_seq`。回放时在对应位置注入；
- `messages`：agent 之间的事件投递（`task_assigned/task_delivered/...`），至少含来源、目标、事件类型。
  注意：不能只录频道消息；`F-REC-001-a` 的闭环里频道消息为空，但任务事件消息非空；
- `task_events`：每次任务状态变化 `{"task","state"}`，包括瞬时 `degraded`；
- `model_calls`：每次“取回合/决策尝试”的 `{role, observation, turn}`。`role` 是角色名；`turn` 为 `None`
  也要记录。LLM 路径的一次无效输出也算一条决策尝试：`turn=None`，文件内额外记录 `invalid=True`
  与原始 `text/cost/messages`；重放要靠这些额外字段区分“无效重试”和“本轮结束”。
  契约要求的 `role/observation/turn` 三字段必须始终存在。

`load_recording(path)` 返回契约规定的三个列表键，`task_events` 元素至少含 `task/state`，
`model_calls` 元素至少含 `role/observation/turn`。额外元数据可以存在文件里，但不要依赖测试读取。
阶段三起导出还会附带 `tasks` 任务快照与 `budget` 预算快照，只供 `compare()` 作基线；它们不是
`F-REC-002` 回放契约的一部分。

读取时做完整结构校验，任何一项失败都抛 `invalid_recording`，不进入回放：

- `version` 必须存在且等于当前录制版本；缺失、布尔值、字符串或未来版本都拒绝，不能静默按当前版本读取。
- `messages` / `task_events` / `model_calls` 必须显式存在且是列表；`human_actions` 可以缺失，视为没有人类操作。
- `messages` 元素必须是对象，`source/target/event` 是字符串，`task` 是字符串或 `null`。
- `model_calls` 元素的 `role` 是字符串，`observation` 是对象，`turn` 是对象或 `null`；可选的
  `invalid` 是布尔值，`text` 是字符串或 `null`，`cost` 是非布尔整数或 `null`，`messages` 是列表或 `null`。
- `task_events.state` 必须是已知任务状态。
- `human_actions` 的动作必须属于 `submit/publish/cancel/takeover/stop`，payload 必须是对象，
  各动作的必需字段（目标、验收标准、接收人、频道、任务、接管决策等）必须是正确类型的字符串；
  `after_seq` 必须是非负整数并按非递减顺序排列。

### 15.2 导出

- `export_recording(path)` 是入站命令：在调度线程上取一致视图、写文件、返回 `Path`。
- 运行中（尚未 stop）必须可导出；`F-REC-001-a` 在任务结束后、stop 前导出。
- 写入失败应抛错，不能留下半份文件却返回成功。

### 15.3 回放

`api.replay(recording, *, model)` 必须是**同步**的：

1. 读取并校验录制；结构/版本非法抛 `PlatoonError(code="invalid_recording")`；
2. 用录制中的组织声明重建 Org，使用 replay 模式：不做 `llm.check`，不创建真实模型调用；
3. 由 `replay.py` 提供“回放模型”：按 `(role, 该角色的第 n 次决策尝试)` 返回录制中的结果，
   `invalid=True` 的重放为“无效输出重试”，其余返回 `turn`；不触碰调用方传入的 `model`；
4. 把录制中的 `human_actions` 预置到 Org；Org 在调度 tick 中按 `after_seq` 与当前输入序号
   注入 `submit/cancel/takeover/publish/stop`，与录制时的人类操作位置一致；
5. 处理完录制的全部输入与回合，达到录制终点；若调度已空闲但仍有模型调用或人类操作无法推进
   （例如 `after_seq` 越过录制终点），立即抛 `replay_diverged`，不等待超时；
6. 校验重放结果：模型调用必须全部消耗且不能产生录制外的新调用；任务状态事件序列与人类操作位置
   必须逐项一致。不一致抛 `PlatoonError(code="replay_diverged")`，`reason` 指出第一个分叉点；
7. 返回 `OrgHandle`。此时查询立即得到最终状态（`F-REC-002-a`）。

其他要求：

- 传入的 `model` 只用于证明回放没有调用模型；测试断言它的 `calls == []`（`F-REC-002-b`）。
- ID、事件顺序由同一套确定性规则重建，任务 ID 与录制一致。
- 回放不重新按真实时间计算心跳；失联/超时以录制中的事件重现，避免回放时间和原运行不同。
- 回放取回合的次数/角色必须与录制一致；对不上时不要“凑结果”，抛错并指出第一个分叉点。
- 回放返回后调用 `stop()` 也必须幂等、清理 worktree。
- MVP 的 `F-REC-002` 只覆盖纯脚本化、无工作区的闭环。涉及工作区/外部工具的录制回放见 Q-08。

---

## 16. 错误处理

- `PlatoonError`：
  - `code`：契约错误码字面量（`invalid_org_spec`、`model_unavailable`、`task_already_ended` 等）；
  - `location`：声明错误的位置，如 `roles.dev.reports_to`、`roles.qa.budget`；
  - `reason`：可读原因，必须包含关键对象名（例如未知角色、不可用模型名）。
- 人类操作被拒绝时抛 `PlatoonError`，测试用 `expect_error` 检查 `.code`。
- 录制读取/回放使用两个稳定错误码：`invalid_recording`（结构或版本非法）与
  `replay_diverged`（重放结果与录制不一致）。
- agent 动作被拒绝时**不抛异常**，返回 `action_result(ok=False, error=...)`。
- 内部不变量（非法状态转换、不可能的分支）抛内部异常，不吞。调度线程要把它交给等待中的命令，
  不能静默继续。
- 未实现的公开路径抛 `NotImplementedError`，这是 CI `PLATOON_PENDING` 机制认定的“待办”。

---

## 17. 用例导出的硬性约束（实现最易违反的清单）

| # | 约束 | 用例 |
| --- | --- | --- |
| 1 | 启动后 agent 立即是 `standby`，launch 返回前已有快照 | F-ORG-001-a |
| 2 | 非法声明/模型不可用时不启动 agent、不调用模型 | F-ORG-002-a、F-AGENT-001-b |
| 3 | 被拒绝的委派不创建子任务，也不给目标 agent 回合 | F-TASK-002-a/b |
| 4 | 打回未超限才给执行方 `task_rejected`；第 3 次打回后不再给 | F-SUP-002-a/b |
| 5 | 交付成功后执行方即可回 `standby` | F-LIFE-001-b |
| 6 | 停止幂等，且所有非终态任务（含子任务）都取消 | F-LIFE-003-a/b、F-TASK-006-b |
| 7 | 取消已结束任务必须抛 `task_already_ended` | F-TASK-006-c |
| 8 | 空闲 agent 不判失联；被 hang 的 agent 不再刷新存活信号 | F-SUP-001-a/b |
| 9 | 违规第 3 次触发暂停，进行中任务以 `agent_suspended` 失败 | F-SUP-004-b |
| 10 | 预算达到上限后立即失败，不再取下一个回合 | F-BUDGET-001-a |
| 11 | 发布频道消息不触发 agent 轮次 | F-COMM-001 |
| 12 | `export_recording` 可在 stop 前调用，`model_calls` 数量等于 `ScriptedModel.calls` | F-REC-001-a |
| 13 | `replay` 返回时已是终态，且传入模型从未被调用 | F-REC-002-a/b |
| 14 | 每个 agent 的 worktree 独立；原仓库文件不变 | F-AGENT-005-a |
| 15 | 带工作区的成功交付必须给出可 `git apply` 的 `change` | F-AGENT-005-b |
| 16 | 无效输出不产生动作；第 3 次连续无效才失败 | F-AGENT-008-a/b |
| 17 | 模型调用先计费；压线调用输出不执行 | F-AGENT-009-b |

---

## 18. 实现顺序

沿用 `03-backlog.md`：`spec → scheduler → task → agent` 先串行做稳，再并行外围模块。
W-02 只建骨架和签名，所有方法体抛 `NotImplementedError`；不要为了骨架通过而返回占位值。
实现过程中需要偏离本文时，先在 issue 写清理由，由架构节点评估、协调者批准，再更新 DESIGN。

---

## 19. 开放问题（交协调者/负责人裁决）

以下问题在现有 FEATURES/场景/用例中没有唯一答案。本文不替负责人拍板；给出推荐选项供一字回复。
在裁决前，实现可以按“建议默认”实现未覆盖路径，也可以抛 `NotImplementedError`，但 PR 必须注明。

### Q-01 对非 `awaiting_human` 任务执行人工接管

- 问题：`takeover()` 在任务不存在、终态、或正常 `running` 时，应报什么？
- 建议：终态沿用 `task_already_ended`；存在但不在 `awaiting_human` 时返回
  `PlatoonError(code="invalid_state", reason=...)`。若未来要测，需在 harness 增加错误码（契约变更）。

### Q-02 非法人类操作的错误语义

- 问题：`submit(to=<未知角色>)`、`cancel(<未知任务>)`、`task(<未知任务>)`、`budget(<未知 agent>)` 的报错。
- 建议：统一抛 `PlatoonError`，新增稳定代码 `unknown_agent` / `unknown_task`；不要抛 `KeyError`。
  是否需要写进 harness 的 `ERR_*` 由协调者决定。

### Q-03 共享知识的缺失 key

- 问题：`write_kb` 写不存在的 key 谁算 owner？`kb_get` 查询不存在的 key 返回什么？
- 建议：MVP 的 key 只能由组织声明预置；`write_kb` 缺失 key 返回 `kb_not_found`，`kb_get` 缺失 key
  也抛 `PlatoonError("kb_not_found")`。`read_kb` 的行为已经由测试固定为 `kb_not_found`。

### Q-04 非 scripted 角色缺少 `llm` 或缺少 `model` 字段

- 问题：API 的 `llm` 参数可省略；声明中 `model` 是否必填？
- 建议：`model` 必填，缺失时报 `invalid_org_spec`，location 为 `roles.<name>.model`；
  `llm is None` 且存在非 scripted 角色时，报 `model_unavailable`（reason 含模型名）。
  不自动把非 scripted 角色降级成 scripted。

### Q-05 多个任务同时等待人工 / 监督者的 `degraded`

- 问题：`supervisor()` 只有一个 `task` 字段；多个任务进入等待人工时指向谁？`degraded` 是否可见？
- 建议：等待任务按创建顺序排队，`task` 指向最早一个；`state` 始终显示 `awaiting_human`；
  `degraded` 只是任务处理步骤内的瞬时状态，不作为可查询的监督状态（与 D-13/场景澄清一致）。
  若要求可查询 `degraded`，需要新增契约用例。

### Q-06 向已暂停 / 已耗尽预算的 agent 委派新任务

- 问题：`delegate` 成功创建任务后，目标已无法工作，任务会一直挂着还是立即失败？
- 建议：创建后立即以 `agent_suspended` / `budget_exhausted` 失败并通知 issuer；目标不取回合。
  这需要在 `actions.py` 委派路径上显式做前置检查。

### Q-07 动作在非法状态 / 缺少工作区 / 文件不存在时的返回

- 问题：例如事件后再次 `deliver`、没有 workspace 就 `read_file`、读取不存在的文件。
- 建议：都返回 `action_result(ok=False)`，使用内部扩展错误码
  `invalid_state`、`workspace_not_configured`、`file_not_found`；不抛异常、不崩溃调度线程。
  这些内部码是否升级为契约码由协调者决定。

### Q-08 回放中的工作区/工具外部副作用与运行时模型故障

- 问题：工具调用会碰真实文件/网络，回放无法重新执行；启动检查通过后模型运行时故障也无定义。
- 已裁决（阶段二）：运行时模型故障让当前任务以 `failure_reason="model_unavailable"` 失败并通知
  issuer，不做静默重试或换模型；调度线程和组织继续运行。
- 仍开放：工作区/工具回放应记录并重放工具 `action_result`，作为 V2 回归门禁前的补充设计；
  MVP 的 F-REC-002 仍只承诺纯组织行为。

### Q-09 `F-TASK-007-a` 用例脚本阻塞项

- 见第 0.2 节。**这不是产品语义问题，也不是设计能绕过的**。请协调者批准由第 4 步负责人修脚本；
  在修复前该用例不可能由合规实现变绿。

---

## 20. 阶段三：回放对比（F-REC-003）

阶段二完成“同一配置下确定性回放”。阶段三在其上增加“同一份录制、不同配置下重新运行并比较结果”，
为后续回归门禁（F-EVO-003、F-INTEL-005）提供数据面；本阶段不实现进化和模型分配本身。

### 20.1 外部行为

- `api.compare(recording, *, spec=None, model=None)` 同步返回一份比较结果，不修改原录制。
- `spec` 是可选的组织声明路径：省略时使用录制中的组织声明；提供时用它重建候选组织。
- `model` 是可选的新模型：省略时沿用录制中的模型回合；提供时每个决策都调用它，
  录制中的模型回合不再使用。后者用于模拟“换模型/换脚本后再跑一次”。
- 录制中的人类操作仍在原 `after_seq` 位置注入。候选运行不要求任务状态事件与录制一致，
  差异本身就是输出。
- 比较结果至少包含：
  - `baseline` / `candidate`：任务终态（`state/rejections/result/failure_reason`）、
    预算（每个角色与合计的 `used/limit`）、模型调用次数（总数与按角色）；
  - `differences`：逐项差异，任务差异带 `task` 与 `field`，预算差异带 `agent` 与 `field`；
  - `changed`：是否存在差异；
  - `human_actions`：录制中的操作数与候选实际注入数。
- CLI 提供 `platoon compare <recording> [--org <spec>] [--script <script>] [--json]`。
  比较成功退出码 0（即使有差异）；录制非法退出码 2；本地/IO 错误退出码 1。

### 20.2 候选运行

1. 读取并校验录制；候选声明非法时仍用 `invalid_org_spec`，不进入运行。
2. 用候选声明重建 Org，并使用 replay 模式：逻辑时钟、不创建 worktree、不调用启动检查。
   工作区/工具的外部副作用不在本阶段比较范围内（与 Q-08 一致）。
3. 预置录制中的 `human_actions`，由 Org 在 `after_seq` 边界注入。
4. 候选模型：
   - 未提供 `model` 时，用 `ReplayModel` 按角色顺序取录制回合；它只消费录制，不触碰真实模型。
   - 提供 `model` 时，用一层计数包装把每次决策转交给它；录制回合被忽略。
5. 运行到“调度空闲且静止”即停止，不要求到达录制终点。候选可能因配置变化提前结束、
   留下未注入的人类操作，`human_actions.applied` 会如实反映。
6. 超时（默认 10 秒）或调度线程抛出非契约异常时，以 `replay_diverged` 报错并说明对比运行失败；
   契约错误（如候选声明非法）保持原错误码。

### 20.3 基线数据

- 新录制在导出时额外写入 `tasks`（任务快照）、`budget`（按角色与合计）两个顶层对象，
  作为比较基线；它们不改变 `load_recording` 的三个列表契约。
- 旧录制没有这两个对象时：任务只从 `task_events` 还原终态，预算从 `model_calls.cost` 求和、
  限额从录制中的组织声明读取；缺少的字段不参与差异比较，避免把“未知”误报成“改变”。
- 比较只读取录制，不写回；同一份录制可以反复比较。

### 20.4 非目标

- 不执行工作区/工具的外部副作用重放，也不把工具结果纳入差异。
- 不做“指标变差即拒绝”的门禁判定；那属于 F-EVO-003，需要先确认指标口径。
- 不把比较结果自动应用回组织声明或模型配置。

---

## 21. 阶段五：v1.0 GA 加固

### 21.1 外部请求限流（F-SUP-006）

- `Org` 持有一个滑动窗口计数器，只统计 `submit` / `cancel` / `takeover` / `publish`
  这些会改变组织状态的公开请求。
- 窗口内第 `max_requests + 1` 次请求抛 `PlatoonError(code="rate_limited")`，在投递调度命令
  之前失败，因此不会创建任务、不会产生事件。
- 查询方法不限流；`stop()` 不限流，保证任何情况下都能优雅收尾。
- 回放模式不创建限流器：录制中的历史请求必须全部在原位置重放。
- 阈值来自组织声明的 `rate_limit`，随录制一起保存，但回放/对比不执行限流。

### 21.2 崩溃自动恢复（F-SUP-007）

- `Org._handle_event` 在调用 `AgentRunner.run_turn` 时捕获 `Exception`（不吞
  `KeyboardInterrupt` / `SystemExit`）。
- 崩溃时：
  1. 若事件关联的任务仍处于 `accepted` / `running`，以 `failure_reason="agent_crashed"`
     失败并通知非人类 issuer；
  2. 记录监督事件 `agent_crashed`；
  3. 调用 `AgentRunner.restart()` 清除本轮临时状态，回到 `standby`（`suspended` / `exited`
     保持不变）；
  4. 记录监督事件 `agent_restarted`。
- 调度线程对事件/定时器/轮询中的未预期异常做兜底捕获，记录 `scheduler_panic` 事件后继续；
  只有 `KeyboardInterrupt` / `SystemExit` 或 panic 处理器自身失败才停止线程。
- 崩溃处理不改变任务状态机的既有转换规则，不引入自动重试；是否重做由发起方决定。

### 21.3 滚动升级与回滚（F-REL-001）

- 部署单元是文件系统目录：`<root>/<node>/releases/<version>` + `current` / `previous` 符号链接。
- 升级按节点串行：安装/暂存 → 健康检查 → 原子切换 `current`。
- 任一节点失败时，按相反顺序回滚本轮已切换节点，并对回滚目标再次健康检查。
- 回滚只交换符号链接，不删除旧版本；手动回滚后 `previous` 指回回滚前的版本。
- 脚本不依赖组织运行时内部状态，可在 CI 或发布机独立执行；Kubernetes 等平台可使用平台
  自身的滚动发布，本脚本用于无编排环境与回滚演练。

---

## 附录 A：02-design 与本文的差异索引

| 主题 | 02-design | 本文 |
| --- | --- | --- |
| 回放返回时机 | 未定义 | 同步重放到终点 |
| 预算失效 | “超限”模糊 | 每次扣费后 `>=` 判定，压线不执行输出 |
| worktree 范围 | 写权限优先 | 每个 agent 一个，detached |
| stop | 未提幂等 | 幂等 |
| active/standby | 未定义切换 | 有 accepted/running 即 active |
| 动作目标 | 未定义 | 由事件推导当前任务 |
| 录制导出 | 未定义线程 | 入站命令，一致快照 |
| 依赖图 | 无 replay 分支 | 加入 replay，scheduler 为基础设施 |
| 启动失败清理 | 未定义 | 固定顺序，失败清理 worktree/线程 |
