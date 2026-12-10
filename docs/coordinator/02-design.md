# 02 内部设计

> **W-01 已定稿：本文的设计已迁移并修订为 [docs/DESIGN.md](../../docs/DESIGN.md)。**
> 该文件是后续实现的依据；本文保留作历史底稿，若两者冲突以 `docs/DESIGN.md` 为准。
> W-01 对契约与全部用例的评审结论、修正点和未决语义见 DESIGN 第 0、19 节。

这是推荐的实现设计，供实现节点照着动手。它**不是契约**：契约只有 `tests/e2e/harness/harness.py` 和 FEATURES.md。只要 e2e 全绿，内部可以偏离这里的设计，但偏离要在 PR 里写明理由，并同步更新本文件（定稿后迁移为 `docs/DESIGN.md`，见 W-01）。

## 1. 设计目标（按优先级）

1. **确定性。** 同样的输入和模型输出，必须产生同样的任务 ID、同样的事件顺序、同样的结果。这是 F-REC-002（确定性回放）和 V2 回归门禁的前提，从第一行代码就要保证，事后补极难。
2. **可测。** 所有时间阈值可配置并能压到亚秒级；所有外部依赖（模型、工作区、时钟）可替换。
3. **简单。** MVP 只需要单进程。不要提前做分布式、持久化、插件系统。

## 2. 模块划分

```
src/platoon/
  api.py          公开入口：launch / replay / load_recording；把内部异常转成 PlatoonError
  errors.py       PlatoonError(code, location=None, reason=None)
  spec.py         读取并校验组织声明 → OrgSpec（不可变数据）
  ids.py          确定性 ID 生成：t1, t2, …（任务）；m1, m2, …（消息）
  clock.py        时钟抽象：真实时钟；回放时可替换
  scheduler.py    单线程事件循环：事件队列 + 定时器 + agent 轮次调度
  org.py          Org：实现 OrgHandle，持有全部运行时状态，对外查询与人类操作
  task.py         Task 数据与状态机（唯一允许改任务状态的地方）
  agent.py        AgentRunner：事件 → 轮次 → 动作；生命周期；心跳
  actions.py      动作执行：委派、汇报、交付、打回、验收、读写知识、发布、工具、花费
  bus.py          进程内发布订阅（key 表达式匹配）；之后替换为 Zenoh 实现
  kb.py           共享知识：单一写入者、版本号
  budget.py       预算账本
  supervisor.py   监督者：失联、降级、违规、人工接管、事件列表
  recorder.py     录制：消息、任务事件、模型调用；导出与加载
  replay.py       回放：用录制的模型输出替代模型
  llm.py          LLM agent 循环：组织上下文、调用 LLMProvider、解析输出、重试、计费
  workspace.py    工作区：每个 agent 一个 git worktree；路径约束；生成变更 diff
  tools.py        内置工具 read_file / write_file / run_tests
```

**依赖方向**（只能从上往下依赖）：`api → org → {agent, supervisor, recorder} → {actions, llm} → {task, bus, kb, budget, workspace, tools} → {ids, clock, errors}`。`scheduler` 被 `org` 和 `agent` 使用。任何反向依赖都是设计问题，在评审时拦下。

## 3. 并发与调度模型（最重要的决定）

**推荐：单线程、协作式的确定性调度器。** 不要一个 agent 一个线程。

- `Org` 启动时创建一个后台线程，只在这一个线程里运行 `Scheduler`。所有运行时状态都只在这个线程里修改。
- 人类操作（`submit`、`cancel`、`takeover`、`publish`、`stop`）从测试线程调用：把操作作为事件放进线程安全的入站队列，然后**同步等待**它被调度线程处理完（用 `Future`），再返回结果或抛出 `PlatoonError`。
- 查询（`task`、`agents`、`budget` 等）也走同样的路径，或者读取调度线程每处理完一个事件后发布的不可变快照。推荐后者，实现简单、无锁。
- 调度循环：
  1. 取入站队列中的人类操作，按到达顺序处理；
  2. 取内部事件队列（FIFO）的下一个事件，交给目标 agent，跑完它这一轮（见第 5 节）；
  3. 检查到期的定时器（心跳检查等）；
  4. 都空时短暂休眠（例如 5 ms），避免空转。
- **事件顺序决定一切。** 内部事件队列严格 FIFO；同一时刻产生的多个事件，按产生的先后入队。这样同样的输入总得到同样的顺序。

为什么不用多线程：多线程下事件到达顺序取决于操作系统调度，回放时无法复现，任务 ID 也会因为创建顺序不同而不同。F-REC-002 会直接失败。

## 4. 确定性 ID

- 任务 ID 用递增计数器：`t1`、`t2`……，**不要用 uuid**。F-REC-002 的用例在原运行和回放之间按任务 ID 比对结果。
- 消息、事件同理。
- ID 生成器挂在 `Org` 上，不要用全局变量（多个组织可能在同一进程里，例如回放时）。

## 5. Agent 轮次

契约在 `tests/e2e/harness/scripted_model.py` 的模块文档里，这里是实现要点：

- 每个 agent 有一个事件收件箱。调度器取出一个事件，开始这个 agent 的**一轮**：
  - 第一次取回合时，观察 = 触发事件；
  - 执行回合对应的动作，得到 `action_result`；
  - 下一次取回合时，观察 = 上一个 `action_result`；
  - 直到：取到 `None`；或刚执行完 `deliver` / `hang`；或取到 `wait`。
- 一轮在调度线程内同步跑完（ScriptedModel 和 FakeLLM 都是同步、瞬时的）。真实模型很慢，将来需要异步化，但 MVP 验收之前不需要，不要提前做。
- 回合来源由角色的 `model` 字段决定：`"scripted"` 用 ScriptedModel 的 `next_turn(role, observation)`；其他值走 `llm.py` 的循环，产出同样结构的回合。**两条路径在"回合"之后完全一致**，动作执行只写一份。

## 6. 任务状态机

```
                 ┌─────────── reject（未超上限）───────────┐
                 ▼                                         │
accepted ──▶ running ──deliver(success)──▶ delivered ──accept──▶ succeeded
   │            │                              │
   │            ├──deliver(failure)──▶ failed  └─reject（超上限）─▶ degraded ─▶ awaiting_human
   │            ├──失联 / 预算耗尽 / 被暂停 / 无效输出──▶ failed            │
   └────────────┴──cancel / stop──▶ cancelled                               ├─continue─▶ running
                                                                            ├─deliver──▶ succeeded
                                                                            └─cancel───▶ cancelled
```

要点：

- 创建即 `accepted`；执行方开始处理（第一轮开始）时变 `running`。
- 发起方是人类（`issuer == "human"`）的任务，`deliver(success)` 直接进入 `succeeded`，不经过 `delivered`。
- 打回：`rejections += 1`；若 `rejections > max_rejections`，进入 `degraded`，并**在同一个处理步骤里**转为 `awaiting_human`，同时监督者状态改为 `awaiting_human`（`task` 指向它，`reason` 可读）。否则回到 `running`，并给执行方发 `task_rejected` 事件。
- `degraded` 只是瞬时状态，外部几乎观察不到，但要写进录制的任务事件。
- 终态：`succeeded`、`failed`、`cancelled`。终态任务上的任何操作都报 `task_already_ended`。
- 取消是递归的：取消一个任务，先取消它所有非终态的子任务。每个被取消任务的执行方都会收到 `task_cancelled` 事件（F-TASK-006-a 断言 dev 收到了它）。
- `stop()` 取消所有非终态任务，`failure_reason` 为 `org_stopped`，然后所有 agent 进入 `exited`。stop 之后查询仍然可用。
- 任务失败（任何原因）时，给发起方 agent 发 `task_failed` 事件，`task` 字段带 `failure_reason`。
- `task.py` 是唯一修改任务状态的地方，非法转换直接抛内部异常。这能在开发早期暴露大量逻辑错误。

## 7. 监督者

- **心跳**：每个 agent 记录 `last_seen`。没有被 `hang` 的 agent，调度器每次循环都替它刷新（它"活着"）；执行了 `hang` 的 agent 不再刷新。定时器检查：有进行中任务、且 `now - last_seen > heartbeat_timeout_s` 的 agent 判为失联，它的进行中任务以 `assignee_lost` 失败。空闲 agent 永远不会被判失联（F-SUP-001-b）。
- **违规**：每次越权（未授权工具、越出工作区）`violations += 1`；`> max_violations` 时 agent 进入 `suspended`，进行中任务以 `agent_suspended` 失败，监督者事件列表追加 `{"kind": "agent_suspended", "agent": ...}`。
- **监督状态**：`normal` → 有任务等待人工时为 `awaiting_human`。人工处理完所有等待中的任务后回到 `normal`。
- **人工接管**：`continue`（给执行方发 `instruction` 事件，任务回到 `running`）、`deliver`（任务以人给的结果 `succeeded`）、`cancel`。

## 8. 预算

- 账本按 agent 记 `used` 和 `limit`。`spend(amount)` 和每次 LLM 调用的 `cost` 都计入。
- `used >= limit` 时：这个 agent 不再取回合；它的进行中任务以 `budget_exhausted` 失败，通知发起方。
- **压线的那次调用**：LLM 调用返回后先计费；如果计费后超限，这次调用的输出不执行（D-13）。
- `budget()` 不带参数时返回全组织合计，`limit` 为各 agent 上限之和。

## 9. 频道

- key 表达式：`/` 分段；`*` 匹配恰好一段；`**` 匹配零到多段。语义与 Zenoh 一致，便于之后替换。
- `publish` 立即投递给所有订阅匹配的 agent 的"已收消息"列表（`received(agent)`）。MVP 中消息只用于查询，不触发 agent 轮次（F-COMM-001 没有要求）。

## 10. 共享知识

- 条目：`value`、`version`（从 1 开始）、`owner`。
- 只有 owner 能写，写入版本号加 1；读取不存在的键返回 `kb_not_found` 错误。
- agent 读到的值要记下来，供 LLM 上下文使用（F-AGENT-007-c）。

## 11. 录制与回放

- **录制什么**：
  - `messages`：agent 之间的事件投递（谁发给谁、什么事件）；
  - `task_events`：每一次任务状态变化 `{task, state}`；
  - `model_calls`：每次取回合 `{role, observation, turn}`，`turn` 为 `None` 也要记。
- **格式**：一个 JSON Lines 文件或单个 JSON 文件均可，`load_recording` 负责读回契约规定的结构。录制还要包含组织声明本身和全部人类操作（带它们在事件序列中的位置），否则无法回放。
- **回放**：重建组织，按录制的顺序重放人类操作；agent 取回合时，不调用模型，而是按 `(role, 第 n 次调用)` 从录制里取出当时的 `turn`。回放时传入的 `model` 只用来证明它没被调用。
- **为什么能做到**：因为第 3 节的单线程 FIFO 调度和第 4 节的确定性 ID。如果回放结果对不上，先查是不是引入了非确定性（多线程、`set` 迭代顺序、`time.time()` 参与了逻辑分支、uuid）。
- **心跳与回放**：失联判定依赖真实时间，回放时应以录制中的"失联事件"直接重放，而不是重新计时。

## 12. Agent 运行时（第 13 节）

### 12.1 LLM 循环（`llm.py`）

- 启动时对每个非 scripted 角色调用 `llm.check(model)`；失败抛 `PlatoonError(code="model_unavailable", reason=包含模型名)`，并且不启动任何 agent。
- 每次决策组装 `messages`：
  - `system`：岗位职责（`duty`）+ 动作协议说明（可用动作与 JSON 格式）+ 该角色被授权的工具；
  - `user`：当前任务的目标与验收标准、按时间顺序的进度、收到过的全部打回原因、读过的共享知识、上一个动作的结果、人工指示。
- 解析：`text` 必须是 JSON 对象，`action` 在动作词表中。否则为无效输出：不执行任何动作，计数加 1，立即重试；**连续**无效次数 `> max_invalid_outputs` 时，任务以 `invalid_output` 失败并通知发起方。一次有效输出把连续计数清零。
- FakeLLM 在没有更多应答时返回 `{"action": "wait"}`，表示结束本轮。

### 12.2 工作区（`workspace.py`）

- 声明了 `workspace.repo` 时，启动时为**每个有写权限的 agent** 创建一个 git worktree（基于仓库当前 HEAD），放在 `record_dir` 或临时目录下；只读 agent 也可以各给一个，简单统一。
- 路径约束：把相对路径解析到 worktree 根目录下，`resolve()` 之后必须仍在根目录内，否则 `outside_workspace`，记一次违规，**不执行**。
- 交付时生成变更：在 worktree 里 `git add -A` 后 `git diff --cached <base>`，得到能在原仓库 `git apply` 的统一 diff，放进 `result["change"]`。注意新文件也要包含。
- `stop()` 时清理 worktree（`git worktree remove --force`），并 `git worktree prune`，否则会在用户仓库里留下垃圾。
- 不要修改用户仓库的工作目录和分支。F-AGENT-005-a 断言原仓库的 `ok.txt` 不变。

### 12.3 工具（`tools.py`）

- `read_file(path)` → `{"content"}`；`write_file(path, content)` → `{}`；`run_tests()` 在 agent 的 worktree 中执行 `workspace.test` 命令 → `{"passed": 返回码为 0, "output": stdout+stderr}`。
- 命令要有超时（例如 120 秒），超时视为未通过。
- 未授权工具：`tool_not_allowed`，记违规。

## 13. 错误与异常

- 对外只抛 `PlatoonError`，带 `code`（见 harness.py 的 `ERR_*`），组织声明错误另带 `location`（如 `roles.dev.reports_to`）和 `reason`。
- agent 动作被拒绝时不抛异常，而是产生 `ok=False` 的 `action_result`。
- 内部不变量被破坏（非法状态转换等）抛内部异常，不要吞掉。测试会暴露它们。

## 14. 替换为 Zenoh（W-52）

- `bus.py` 定义一个最小接口：`publish(key, payload)`、`subscribe(keyexpr, callback)`。先做进程内实现，全部 e2e 绿了以后再加 Zenoh 实现，用配置切换。
- 替换只影响 `bus.py`，以及跨进程时才需要的序列化。**任务委派、监督等逻辑不应感知通信层。**
- 确定性：Zenoh 的回调在它自己的线程里，必须把收到的消息投递回调度线程的入站队列，不能在回调里直接改状态。

## 15. 实现顺序

见 03-backlog.md。核心原则：先 `spec → scheduler → task → agent`，这条链路串行做稳，再并行做外围模块。
