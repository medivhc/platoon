# 竞品调研（2026-12 刷新）：多 agent 框架与 agent harness

> 任务：W-70。本文是 [competitors.md](competitors.md)（2026-12-10）的**刷新快照**，不替换原文；两份文档一起看，可以对照两周内的变化。
> 调研日期：**2026-12-12**。版本号、star 数、协议以当日 PyPI / GitHub API 为准；能力判断以官方文档的行为描述为准。
> 未直接核实的内容标 **（未核实）**；"未发现"只代表本次调研的一手文档里没有，不代表绝对不存在。
> 目的：核实 [VISION.md](../VISION.md#差异化) 的差异化表是否仍成立，并回答一个新问题：**2026 年底从"编排框架"转向"agent harness"的趋势，是否削弱了 Platoon 的组织级差异？**

---

## 1. 结论摘要

1. **检查点 / 持久化执行已经彻底商品化。** LangGraph 有 `RetryPolicy`、运行/空闲超时和心跳；CrewAI Flow 有 `@persist` 与 resume/fork；Microsoft Agent Framework 按 superstep 落 checkpoint；Pydantic AI 支持十种 durable execution 引擎，还提供不依赖引擎的 `StepPersistence`。到 2026 年底，"崩溃后能恢复"不再是稀缺能力，也不应再作为 Platoon 的差异点。
2. **"可回放"出现语义通胀，但确定性回放仍然稀缺。** Microsoft 说 Python 1.13.0 的 entry checkpoint 让"complete workflow run replayable"，Google ADK 说 graph workflow 是"deterministic processes"，CrewAI 能 fork 历史状态。但这些"回放"要么重新执行节点，要么只重放已记录的步骤；**没有一家承诺"给定录制，不调用真实模型，整次多 agent 运行的关键结果与录制时一致"**。LangGraph 甚至明确写重放会再次触发 LLM/API 调用且结果可能不同。这仍是 Platoon 最强的差异点。
3. **AutoGen 已归档，不要作为新依赖。** 仓库最后 push 是 2026-11-12，README 明确写 "archived and no longer maintained"，并建议迁移到 Microsoft Agent Framework。其代码包仍是 MIT，但仓库根 `LICENSE` 是 CC-BY-4.0（面向文档），协议信息容易被误读。
4. **竞争焦点从"框架"转向"harness"。** Claude Agent SDK 把 Claude Code 变成库（sessions、subagents、hooks、permissions、文件 checkpoint、skills/memory）；Pydantic AI Harness 提供 `StepPersistence`、子 agent、上下文压缩、权限；Microsoft Agent Framework 有 Harness Agent；OpenAI Agents SDK 有 sandbox agents。**单 agent 长任务的可靠性正在变成行业地基**，Platoon 不应在这一层竞争，而应把自己定位为"组织运行时"。
5. **成本可观测性已普及，预算硬约束仍缺失。** CrewAI 的 `flow.usage_metrics`、LangSmith、OpenTelemetry、Claude SDK 的 cost tracking 都能"事后看"；但"达到组织预算上限就停止调用并逐级上报"、"按任务/agent 归集后做数据驱动模型分配"仍未在调研框架中发现。
6. **自我改进的措辞必须收窄。** 记忆、skills、上下文压缩、`crewai train`、DSPy 优化器都已存在；仍然没有的是"提案 → 用历史录制做回归对比 → 指标不变差才生效 → 可回滚 → 不能越权改组织"的**受门禁约束的进化闭环**。
7. **协议整体对 Platoon 友好。** 主流是 MIT / Apache-2.0，与 Platoon 的 Apache-2.0 兼容；需要单独注意的是 Restate 服务端为 BSL 1.1（非 OSI 开源）、AutoGen 的仓库/代码双协议，以及 Claude Agent SDK "代码 MIT、使用受商业条款约束"的双层结构。

---

## 2. 版本与协议快照（2026-12-12）

### 2.1 主框架与 harness

Stars 只作采用度参考，不代表质量，也不代表与 Platoon 的相关性。

| 项目 | 仓库协议 | 包 @ 当日版本 | Stars | 备注 |
| --- | --- | --- | ---: | --- |
| LangGraph | MIT | `langgraph` 1.3.3 | 46,214 | 检查点、时间旅行、容错均成熟 |
| CrewAI | MIT | `crewai` 1.15.52 | 61,770 | PyPI 元数据未填 license，以仓库 LICENSE 为准 |
| AutoGen | **CC-BY-4.0（根 LICENSE）**；代码为 MIT（`LICENSE-CODE`） | `autogen-core` / `autogen-agentchat` 0.7.5 | 61,987 | **已归档**，最后 push 2026-11-12；不建议新项目采用 |
| Microsoft Agent Framework | MIT | `agent-framework` 1.27.0 | 300 | AutoGen + Semantic Kernel 的继任者，仓库较新 |
| OpenAI Agents SDK | MIT | `openai-agents` 0.27.0 | 31,162 | HITL、sessions、tracing、sandbox agents |
| Google ADK | Apache-2.0 | `google-adk` 2.16.1 | 22,627 | ADK 2.0，支持 Python/TS/Go/Java/Kotlin |
| Pydantic AI | MIT | `pydantic-ai` 2.81.0 | 21,659 | 十种 durable engine + Harness `StepPersistence` |
| Claude Agent SDK | MIT（SDK 代码） | `claude-agent-sdk` 0.2.193 | 8,777 | 文档明确使用受 Anthropic Commercial Terms 约束 |

### 2.2 参考层：durable execution 与优化器

| 项目 | 仓库协议 | 包 @ 当日版本 | Stars | 备注 |
| --- | --- | --- | ---: | --- |
| Temporal | MIT | `temporalio` 1.38.0 | 25,025 | 工作流确定性重放 + activity 心跳/重试 |
| DBOS | MIT | `dbos` 3.7.0 | 1,739 | 基于 Postgres 的 step checkpoint |
| Restate | **BSL 1.1**（非 OSI） | `restate-sdk` 1.6.0 | 4,817 | 限制"Public Restate Platform Service"；4 年后转 Apache-2.0 |
| DSPy | MIT | `dspy` 3.5.0 | 39,494 | 指标驱动的程序优化，最接近"有门禁的改进" |

### 2.3 协议解读

- **宽松型是主流。** 除 Restate 外，主框架和参考层都是 MIT 或 Apache-2.0。Platoon 采用 Apache-2.0，与这些项目集成、被企业采用都没有协议障碍。
- **CC-BY-4.0 出现在代码仓库根目录，不等于代码可用 CC-BY-4.0。** AutoGen 的根 `LICENSE` 是文档用的 CC-BY-4.0，`LICENSE-CODE` 才是 MIT；GitHub API 只读到根 LICENSE，所以显示 CC-BY-4.0。真正需要警惕的不是协议冲突，而是**仓库已归档、不再有安全修复**。
- **BSL 不是开源协议。** Restate 服务端允许生产使用，但禁止做"公共 Restate 平台服务"；如果 Platoon 未来做托管服务，不能把 Restate 当作无约束依赖。其 SDK 的 PyPI license 字段为空，必须回仓库看 LICENSE。
- **Claude Agent SDK 是双层结构。** SDK 代码仓库和 PyPI 包是 MIT，但官方文档 "License and terms" 明确写：使用 SDK 受 Anthropic Commercial Terms 约束。把它当依赖时，协议风险不在代码分发，而在服务条款和供应商绑定。
- **元数据不可靠。** CrewAI、Restate SDK 的 PyPI license 字段为空；LangGraph 用 `license_expression` 而不是 `license`。合规检查应读仓库 LICENSE，而不是只看 PyPI。

---

## 3. 逐框架更新（相对 2026-12-10）

### 3.1 LangGraph：容错做深，但回放仍是"重新执行"

- **容错**：`RetryPolicy`、节点超时、运行超时、空闲超时、心跳模式、节点级错误处理、Saga 补偿、superstep 边界的优雅停机；节点级超时和错误处理要求 `langgraph>=1.2`。文档明确重试会**从头重跑整个节点**，语义是 **at-least-once**，不保证外部副作用恰好一次。https://docs.langchain.com/oss/python/langgraph/fault-tolerance
- **时间旅行**：可以从历史 checkpoint 重放或分叉，但文档明确写 "re-executes nodes—it doesn't just read from cache. LLM calls, API requests, and interrupts fire again and may return different results." https://docs.langchain.com/oss/python/langgraph/use-time-travel
- **持久化分层**：checkpointer 保存线程级状态，store 保存跨线程的长期记忆；两者不是一回事。https://docs.langchain.com/oss/python/langgraph/persistence
- **判断**：LangGraph 是"检查点式可恢复"的标杆，也是"回放 ≠ 确定性回放"最清晰的证据。它的容错已经细到节点和运行两级，但仍然是**开发者按图组装的局部策略**，没有组织级失联判定、降级状态机和人工接管协议。

### 3.2 CrewAI：Flow 持久化 + 人工反馈路由

- **`@persist`**：可加在类或方法上，默认用 SQLite 持久化 Flow 状态，支持跨重启恢复。https://docs.crewai.com/en/concepts/flows
- **resume 与 fork 语义已经分开**：
  - `kickoff(inputs={"id": <uuid>})` 是 **resume**：加载该 UUID 的最新快照，继续写在同一个 `flow_uuid` 下，历史延长。
  - `kickoff(restore_from_state_id=<uuid>)` 是 **fork**：加载快照，但分配新的 `state.id`，源 Flow 历史不变。
  - 两者不能和 `from_checkpoint` 同时使用。
- **`flow.usage_metrics`**：Flow 结束后可拿到整次运行聚合的 token 用量，覆盖 Flow 编排的每个 Crew、agent 工具内的调用，以及 Flow 方法里的裸 `LLM.call(...)`。
- **`@human_feedback`**：要求 CrewAI >= 1.8.0；可暂停 Flow 收集人工反馈。指定 `emit` 时，人类自由文本会由 LLM 归一到 `approved` / `rejected` / `needs_revision` 等结果，再触发对应 `@listen`；可设 `default_outcome`。
- **判断**：CrewAI 把"状态快照 + 人工审批 + 用量统计"做成了易用的一体化能力，是这几家中产品化程度最高的。但 fork 出来的是**状态**，不是"同一份录制的确定性重放"；`@human_feedback` 是单点审批，不是组织级接管状态机。

### 3.3 Microsoft：AutoGen 归档，Agent Framework 接棒

- **AutoGen 已归档**：README 写 "Project archived and no longer maintained"，并明确 "Use archived repositories with caution... vulnerabilities... may remain unaddressed"；新项目应使用 Microsoft Agent Framework。https://github.com/microsoft/autogen
- **Microsoft Agent Framework（MAF）**：
  - 四大块：Agents、Harness Agent、Workflows、Integrations。Harness Agent 面向长任务，带 planning/todo、上下文压缩、文件与记忆、don't-ask-again 工具审批、可观测性。https://learn.microsoft.com/en-us/agent-framework/overview/agent-framework-overview
  - Workflow 支持 graph 与 functional 两种写法；按 **superstep** 执行，在每个 superstep 结束时落 checkpoint，保存所有 executor 状态、待处理消息、待处理请求/响应和共享状态。https://learn.microsoft.com/en-us/agent-framework/workflows/checkpoints
  - Checkpoint 后端：InMemory、File、Cosmos DB；恢复时必须保持工作流拓扑和 executor 身份一致。
  - **Python 1.13.0 起**增加 entry checkpoint：在第一个 superstep 前记录工作流输入，并在 request 响应送达时再记一次，官方称这让"complete workflow run replayable"。
  - 人工介入用 `RequestPort`；Python executor 用 `ctx.request_info()` + `@response_handler`；待处理请求会随 checkpoint 一起保存，恢复后继续。https://learn.microsoft.com/en-us/agent-framework/workflows/human-in-the-loop
- **判断**：MAF 是目前"checkpoint + HITL + harness"最完整的微软系方案，AutoGen 的历史包袱基本清零。但它的 "replayable" 是**恢复后重跑**，不是"不调用模型、结果一致"；entry checkpoint 只是让重跑有完整输入，不改变模型调用的非确定性。

### 3.4 OpenAI Agents SDK：把审批和状态序列化做扎实

- **HITL**：工具可声明 `needs_approval`，运行产生 interruption；`RunState` 可 `to_json()` / `from_json()` 持久化，之后恢复。https://openai.github.io/openai-agents-python/human_in_the_loop/
- **官方明确不保证恰好一次**："Approval permits a tool call to execute; it does not guarantee exactly-once execution." 如果进程在保存更新后的 run state 前崩溃，恢复后可能重复执行外部动作。
- **checkpoint 有 schema 版本**：滚动升级时要先让读 checkpoint 的 worker 升级，再让写新 schema 的 worker 上线；文档给出 0.26.2 读 0.26.1 的 schema 1.22 的例子。
- **sessions / sandbox agents / tracing**：会话、沙箱执行环境、span 级追踪齐备。https://openai.github.io/openai-agents-python/sessions/
- **判断**：OpenAI 把"HITL + 可序列化状态"做到了工程可用，但主动承认副作用语义的边界。它没有多 agent 组织协议，也没有确定性回放。

### 3.5 Google ADK：2.0 用图工作流统一五种语言

- ADK 2.0 提供 graph-based workflows，官方定义是 "deterministic processes that combine code logic and AI reasoning capabilities"，节点可以是 function、human input、tool、LLM。https://google.github.io/adk-docs/graphs/
- 运行时支持 sessions、state、memory、**rewind sessions**、resume agents、cancel runs；协议层支持 A2A。https://google.github.io/adk-docs/runtime/resume/
- 评估与优化有独立文档入口。https://google.github.io/adk-docs/optimize/
- **判断**：ADK 的 "deterministic" 指**编排逻辑**确定，不是模型输出可确定性重放。rewind session 能回到历史会话点，但恢复后新步骤仍会调用模型。ADK 的强项是跨语言、A2A 和 Google 生态，不是组织级监督。

### 3.6 Pydantic AI：durable execution 的商品化证据

- **十种引擎**：Temporal、DBOS、Prefect、Restate、Hatchet、AWS Lambda、Absurd、pgtask、Azure Durable Task、Apache Airflow；另有自定义引擎 builder。https://ai.pydantic.dev/durable_execution/overview/
- **journal 语义**：引擎记录 agent 的模型请求和被包装的工具调用；重启后重放已完成部分，重试进行中的那一步。事件投递是 **at-least-once**，记录过的单元可能重复投递。
- **不依赖引擎的 `StepPersistence`**：Pydantic AI Harness 把每个已完成的 step 快照到 File / SQLite / Mongo，支持 `continue_run` 和 `fork_run`，效果类似 checkpointer。https://pydantic.dev/docs/ai/harness/
- **判断**：Pydantic AI 把"durable execution 可选、可替换"讲得最清楚。它反证了检查点已经是基础设施；`fork_run` 也已经接近"从历史点分叉"。但 journal 重放的是**已记录的结果**，新步骤仍调用真实模型，不能替代"整次运行免模型、结果一致"的回归回放。

### 3.7 Claude Agent SDK：harness 竞争的新基准

- 把 Claude Code 作为库使用：sessions 可在后续恢复或 fork；subagents 可把工作交出去；hooks 拦截 agent 行为；permissions 控制哪些工具自动执行、哪些需要审批；checkpointing 可回滚文件改动；skills/commands/memory 从 `.claude/` 和 `~/.claude/` 自动加载；支持 MCP、plugins、cost tracking、OpenTelemetry。https://docs.claude.com/en/api/agent-sdk/overview
- **判断**：这是"单 agent 长任务 harness"的强基准：会话、记忆、权限、子 agent、文件回滚、成本追踪一应俱全。但它没有责任链、组织级心跳/降级、预算硬限额，也没有跨运行的确定性回放；文件 checkpoint 只是回滚工作区，不是重放决策过程。

### 3.8 参考层：Temporal / DBOS / Restate / DSPy

| 组件 | 2026-12 状态 | 对 Platoon 的含义 |
| --- | --- | --- |
| Temporal | 工作流代码必须确定性；API/LLM/DB 等非确定性操作放 Activity；Activity 可心跳、可重试；至少一次语义 | "确定性重放"只覆盖工作流代码，副作用仍可能重试；和 F-REC-002 不是同一层 |
| DBOS | 工作流函数确定性；非确定性操作放 step；step 完成后不再执行，用 checkpoint 结果 | 与 Temporal 同构，证明 checkpoint 是通用模式 |
| Restate | durable runtime + journal；服务端 BSL 1.1；SDK 1.6.0 | 适合作为执行底座参考；做托管服务时注意 BSL 限制 |
| DSPy | 优化器按 metric/trainset 编译程序，可保存程序版本 | 最接近"指标驱动的改进"，但优化的是单个程序/prompt，不是组织约束下的自我修改 |

---

## 4. 能力矩阵（2026-12-12）

图例：● 明确支持并可按需启用；◐ 部分支持 / 需自建 / 仅局部；○ 本次调研未发现；？ 未核实。

| 能力 | LangGraph | CrewAI | MAF | OpenAI SDK | ADK | Pydantic AI | Claude SDK | 参考层† |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 图 / 流程编排 | ● | ● | ● | ◐ | ● | ◐ | ◐ | ○ |
| 任务责任协议（接受/进度/交付/打回） | ○ | ◐ | ○ | ○ | ○ | ○ | ○ | ○ |
| 平级协作 | ◐ | ◐ | ◐ | ● | ● | ◐ | ◐ | ○ |
| 重试 / 超时 | ● | ● | ● | ◐ | ◐ | ● | ○ | ● |
| 步骤 / 节点心跳 | ● | ○ | ○ | ○ | ○ | ◐ | ○ | ● |
| 组织级失联检测 | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ |
| 循环打回降级 | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ |
| 越权拦截（按组织权限） | ○ | ○ | ○ | ◐ | ○ | ◐ | ◐ | ○ |
| 人工接管协议 | ◐ | ◐ | ◐ | ◐ | ◐ | ◐ | ◐ | ◐ |
| 检查点 / 恢复 | ● | ● | ● | ● | ● | ● | ● | ● |
| 历史点重放 / 分叉 | ● | ◐ | ◐ | ◐ | ◐ | ● | ◐ | ● |
| **确定性回放（免真实模型、结果一致）** | **○** | **○** | **○** | **○** | **○** | **○** | **○** | **○** |
| 预算硬限额 | ○ | ○ | ○ | ○ | ○ | ◐ | ○ | ○ |
| 用量 / 成本统计 | ● | ● | ● | ● | ● | ● | ● | ◐ |
| 数据驱动模型分配 | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ |
| 记忆 / 经验 | ◐ | ● | ◐ | ◐ | ◐ | ◐ | ● | ○ |
| 自我修改提案 | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ |
| 回归门禁 | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ |
| 进化边界（不改权限/预算/汇报） | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ |

† 参考层包含 Temporal、DBOS、Restate、DSPy。DSPy 只在"记忆/经验""回归门禁"相关行有参考意义，但其优化对象是程序而非组织。

**矩阵读法**：

- 前八行是"能不能把一次运行组织起来"；中间四行是"出问题能不能恢复/复现"；后六行是"能不能长期可控地变好"。
- 竞争最激烈的是**检查点/恢复、历史点分叉、用量统计**——这三行几乎全绿，说明它们已经是商品能力。
- 空白最集中的是**组织级失联、循环打回降级、预算硬限额、数据驱动分配、自我修改提案、回归门禁、进化边界**——这些不是"某个 API 没做"，而是缺少"组织"这个抽象层。

---

## 5. 五个维度逐一分析

### 5.1 协作方式：控制流丰富，责任链仍缺位

| 框架 | 协作模型 | 责任是否显式 | 平级协作 |
| --- | --- | --- | --- |
| LangGraph | 图 + subagents / handoffs / router | 边和状态可见，责任靠开发者设计 | 取决于图 |
| CrewAI | 顺序 / 层级 Flow，manager 拆解验收 | Task + `expected_output` + guardrail，接近任务契约 | 有限 |
| MAF | graph / functional workflow，executor 传值 | 执行路径显式，无责任语义 | 取决于图 |
| OpenAI SDK | handoffs / agents-as-tools | 调用关系可见，无责任链 | 是 |
| ADK | graph workflow + coordinator/subagents | 编排定义责任 | 是 |
| Pydantic AI | 单 agent 为主，多 agent 组合 | 无组织语义 | 有限 |
| Claude SDK | 主 agent + subagents | 子任务关系可见，无责任链 | 有限 |

**结论**：2026 年底的主流框架都能表达"谁调用谁"，CrewAI 还提供了任务级契约（`expected_output`、`guardrail`）。但没有一家把"任务责任"作为一等协议：**接受、汇报进度、交付、打回、责任转移**仍然要开发者自己在 prompt 或状态机里拼。VISION 的"责任链委派 + 平级柔性协作"仍然成立，差异在**协议层**，不在编排能力。

### 5.2 失效处理：局部韧性已补齐，组织级状态机仍空白

- **已补齐**：LangGraph 的节点/运行超时、心跳、错误处理、优雅停机；CrewAI 的 guardrail 重试和 `@human_feedback`；MAF 的 checkpoint + pending request；OpenAI 的审批中断 + `RunState`；ADK 的 resume/cancel；Pydantic 的引擎级重试；Temporal/DBOS 的 activity/step 重试。
- **仍缺**：
  - **组织级失联检测**：心跳多是"节点/步骤/activity"级，不是"这个 agent 还在不在线、该不该被上级接管"。
  - **循环打回降级**：没有"同一任务被连续打回 N 次 → 停止自动重试 → 进入降级 → 通知监督者 → 人类选择继续/交付/取消"的状态机。
  - **越权累计**：OpenAI/Claude 的 permissions、CrewAI 的 guardrail 都是工具/输出级，不是"按组织声明拦截越权并累计违规"。
  - **人工接管协议**：各家都能暂停等人工，但没有统一的接管、交接、责任归属和审计语义。

**结论**：VISION 的"失效处理"方向仍成立，但必须加限定词"**组织级**"。否则会被 LangGraph 的 fault tolerance、Temporal 的 heartbeat 直接对号入座。

### 5.3 可复现：本次调研最重要的结论

| 框架 | 持久化 | 回到历史点 | 重放是否确定性 | 是否调用真实模型 |
| --- | --- | --- | --- | --- |
| LangGraph | checkpointer / store | 能 | **否**：节点重新执行，LLM/API 再次调用，结果可能不同 | **是** |
| CrewAI | `@persist` + SQLite | 能 resume / fork | 否 | 是 |
| MAF | superstep + entry checkpoint | 能 rehydrate | 否 | 是 |
| OpenAI SDK | `RunState` | 能恢复 | 否；官方明确不保证 exactly-once | 是 |
| ADK | sessions / rewind | 能回退会话 | 否；编排确定 ≠ 模型确定 | 是 |
| Pydantic AI | 十种引擎 journal + `StepPersistence` | 能 resume / fork | 部分：已完成步骤用记录，新步骤调模型 | 部分 |
| Claude SDK | sessions + 文件 checkpoint | 能 resume / fork / 回滚文件 | 否 | 是 |
| Temporal / DBOS / Restate | event history / journal / step | 能 | **工作流代码确定，副作用在 activity/step 中可能重试** | 模型调用若在 activity 中用记录结果 |

**关键证据（原文）**：

> LangGraph 时间旅行：回放 "re-executes nodes—it doesn't just read from cache. LLM calls, API requests, and interrupts fire again and may return different results."
> https://docs.langchain.com/oss/python/langgraph/use-time-travel

> LangGraph 容错：重试 "re-runs the entire node function from the start. That gives at-least-once semantics... It does not make external side effects happen exactly once."
> https://docs.langchain.com/oss/python/langgraph/fault-tolerance

> MAF：Python 1.13.0 的 entry checkpoint "make the complete workflow run replayable"，但恢复仍是 rehydrate 后重新执行。
> https://learn.microsoft.com/en-us/agent-framework/workflows/checkpoints

> OpenAI Agents SDK：审批 "does not guarantee exactly-once execution"；崩溃恢复可能重复外部动作。
> https://openai.github.io/openai-agents-python/human_in_the_loop/

> Pydantic AI：durable engine 记录模型请求和工具调用，"a restarted run replays the completed ones from the journal and retries the one in flight"；事件是 at-least-once。
> https://ai.pydantic.dev/durable_execution/overview/

**解读**：

1. **"可恢复"已经不等于"可复现"。** 竞品的共同模式是"保存状态 → 恢复 → 继续执行"；恢复后的新步骤仍然调用真实模型。即使重放历史步骤，也只是重放**已记录的结果**，不是重新推导整次运行。
2. **"确定性"被用在三个不同层次**：工作流编排确定（ADK/Temporal）、状态恢复确定（checkpoint）、模型调用确定（几乎没有）。对外比较时必须说清是哪一个。
3. **Platoon 的 F-REC-001/002 仍是不同物种**：给定录制，不调用真实模型，重放结果与录制时一致，并可作为回归门禁的输入。本次调研没有发现任何一家提供等价能力。
4. **建议把"确定性回放"定义到可验收的粒度**：同一录制 + 同一配置 → 不产生真实模型调用 → 任务状态、交付物、打回次数、预算消耗等关键字段一致；工具副作用用录制结果替代。不要承诺日志逐字节一致，否则会被无关的时间戳/ID 反驳。

### 5.4 成本控制：可观测性普及，硬约束仍稀缺

- **已普及**：CrewAI `flow.usage_metrics`（覆盖 Crew、工具内调用、裸 LLM 调用）；LangGraph 默认接 LangSmith 的 token/cost；MAF/OpenAI 走 OpenTelemetry/tracing；Claude SDK 有 cost tracking + OTel；Pydantic AI 有 usage 和 `UsageLimits`（单 agent 级）。
- **仍缺**：
  - **组织级预算硬限额**：达到上限后停止模型调用，任务以"预算耗尽"失败并通知上级，而不是只在 dashboard 上变红。
  - **按任务/agent 归集**：trace 标签可以近似，但不是协议字段；跨 Crew/Flow/子 agent 的归集要自己拼。
  - **数据驱动模型分配**：没有发现"根据本组织历史录制的成功率、打回率、单任务成本，推荐并验证模型切换"的内置能力。

**结论**：VISION 的"预算限额 + 按情报分配模型"仍成立。对外要区分"用量可观测"（已商品化）和"预算硬约束 + 分配验证"（仍稀缺）。

### 5.5 自我改进：记忆和调优不稀缺，受门禁的进化才稀缺

- **已出现**：CrewAI 的 Memory + `crewai train`；Claude SDK 的 skills/commands/memory 自动加载；Pydantic Harness 的上下文压缩和长期记忆；DSPy 的 metric 驱动优化器；各家的 session/memory。
- **仍缺**：
  - **提案语义**：agent 提出"我要改自己的工作方式"，而不是静默地改 prompt 或记忆。
  - **回归门禁**：用历史录制回放对比，指标不变差才允许生效。
  - **版本历史/回滚**：改坏了能回到上一版，且知道改了什么。
  - **组织边界**：不能通过自我修改扩大权限、预算或汇报关系。

**结论**：VISION 的"自我改进"必须改写为"**受回归门禁和组织边界约束**的进化"。否则 CrewAI Training、Claude skills、DSPy 都可以被用来反驳"无"。

---

## 6. 对 Platoon 差异化定位的影响

### 6.1 逐行核对 VISION 差异化表

| 维度 | VISION 原表述（Platoon 列） | 2026-12 复核 | 建议 |
| --- | --- | --- | --- |
| 协作方式 | 责任链委派 + 平级柔性协作 | **仍成立**。竞品有 handoff/manager/graph/subagent，但没有责任协议。 | 保留；强调"责任刚性、协作柔性"是协议差异，不是编排能力差异。 |
| 失效处理 | 心跳、降级状态机、人工接管 | **方向成立，措辞需收窄**。节点心跳、重试、超时、暂停已被补齐；组织级失联、循环打回降级、越权累计仍空白。 | 改为"**组织级**心跳、降级状态机、人工接管"。 |
| 可复现性 | 全量录制 + 确定性回放 | **仍成立，且是最强差异点**。竞品是检查点/恢复或重放已记录步骤；LangGraph 明确重放会重新调用模型。 | 保留并加定义：**免真实模型、关键结果一致、可用于回归门禁**。 |
| 成本控制 | 预算限额 + 按情报分配模型 | **仍成立**。用量统计已普及；预算硬限额、按任务归集、数据驱动分配仍稀缺。 | 保留；区分"可观测"与"硬约束 + 分配验证"。 |
| 自我改进 | 经验沉淀 + 过回归门禁的进化 | **部分成立，需改写**。记忆/skills/training/DSPy 已存在；缺的是提案、门禁、回滚、边界。 | 改为"**受回归门禁和组织边界约束**的进化"。 |

### 6.2 新压力：harness 收敛，Platoon 要往上走一层

2026 年底的竞争格局可以分三层：

```
组织运行时（Platoon）        责任链、监督状态机、确定性回放、预算、受门禁进化
        ↑
单 agent harness             Claude Agent SDK / Pydantic AI Harness / MAF Harness Agent / OpenAI sandbox
        ↑
编排与执行框架               LangGraph / CrewAI / ADK / MAF Workflows
        ↑
durable execution            Temporal / DBOS / Restate / Pydantic engines
```

- **下层正在商品化。** 检查点、恢复、会话、记忆、上下文压缩、子 agent、审批、成本追踪，都是 harness 的标配。Platoon 如果卖"更可靠的 agent"，会正面撞上 Claude Agent SDK 和 Pydantic Harness。
- **上层仍然空着。** 没有一家把"组织"作为一等对象：汇报线、责任转移、监督状态机、组织预算、进化门禁。Platoon 的差异化不在"agent 更聪明"，而在"组织更可控"。
- **建议的叙事**："Platoon 不替代 harness，而是给 harness 一个组织。" 单 agent 的执行可靠性可以借力（未来可做 adapter），Platoon 专注组织级协议、回放和门禁。
- **不要把下层能力当卖点。** "支持 checkpoint""支持人工审批""支持记忆"都不再是差异；对外材料只保留"确定性回放""组织级监督""受门禁进化""预算硬约束"。

**Platoon 与各层最佳能力的对照**：

| 层 / 能力 | 竞品最佳 | Platoon | Platoon 状态 |
| --- | --- | --- | --- |
| 单 agent 长任务 harness | Claude Agent SDK / Pydantic AI Harness / MAF Harness Agent：sessions、memory、compaction、subagents、approvals | 不竞争；未来可作为执行层接入 | 非目标 |
| 编排 | LangGraph / CrewAI / ADK / MAF：graph、flow、handoff、subagent | 责任链委派 + 平级柔性协作 | 责任链 MVP；平级协作 V2 |
| 崩溃恢复 | 全部：checkpoint / journal / `RunState` | 检查点与恢复 | MVP |
| 回放 | 无：确定性、免真实模型的整运行回放 | 全量录制 + 确定性回放 + 回放对比 | 录制/回放 MVP；对比 V2 |
| 监督 | 节点/步骤心跳、超时、审批、暂停 | 组织级失联、反复打回降级、越权拦截、人工接管 | MVP |
| 成本 | usage metrics、trace、单 agent `UsageLimits` | 组织预算硬限额 + 按情报分配模型 | 限额/查询 MVP；情报与分配 V2 |
| 进化 | memory、skills、`crewai train`、DSPy 优化器 | 提案 + 回归门禁 + 版本回滚 + 组织边界 | V2 |
| 协议 | MIT / Apache-2.0 为主 | Apache-2.0 | 已定 |

### 6.3 仍然成立的三个支点

1. **确定性回放（F-REC-001/002）是验证一切改动的前提。** 竞品的"时间旅行/恢复/replayable"都要重新调用模型；Platoon 的"给定录制、不调用真实模型、关键结果一致"是回归门禁的硬地基。这是本次调研中**唯一没有对标物**的能力。
2. **组织级监督协议（F-SUP）没有对标物。** 节点心跳、重试、暂停都有人做；"失联判定 → 反复打回 → 降级 → 通知监督者 → 人类选择继续/交付/取消"这条状态机没有人做。
3. **受约束的进化（F-EVO）没有对标物。** 记忆、skills、training、DSPy 证明"能变好"不稀缺；稀缺的是"提案 → 历史录制回归对比 → 指标不变差才生效 → 可回滚 → 不能改权限/预算/汇报"。

### 6.4 对外表述建议

- **加限定词**：组织级监督、确定性回放、受门禁约束的进化、预算硬限额。四个词缺一个，就会被单个功能点对号入座。
- **区分"检查点"和"回放"**：检查点是"恢复现场"，回放是"不调模型、结果一致"；前者已商品化，后者仍是差异。
- **区分"记忆/调优"和"进化"**：记忆是经验沉淀，调优是参数变化，进化是"受门禁约束的自我修改"。
- **承认竞品进步**：在文档和对外材料里主动写"竞品已有检查点/审批/用量统计"，再说明差异层级；比笼统说"竞品没有"更可信，也不容易被演示打脸。

### 6.5 产品与工程建议（供负责人决定）

1. **把"确定性回放"做成可复现的基准测试**：用同一份录制跑两次，断言零模型调用、关键字段一致，并把结果作为对外证据。
2. **把"组织级"落到可演示的场景**：失联→降级→接管、连续打回→停止重试、预算耗尽→上报，各做一个端到端 demo；这比功能列表更有说服力。
3. **预留 harness adapter 的位置**：不与 Claude SDK / Pydantic Harness 竞争单 agent 执行；未来可把它们的 session/审批能力接进来，Platoon 只管组织层。
4. **保持 Apache-2.0**：与主流 MIT/Apache 生态兼容；Restate 若作为可选后端，文档中明确 BSL 限制，避免托管服务踩坑。
5. **不要依赖 AutoGen**：已归档、无安全修复；如需要微软系能力，评估 MAF（MIT）。

---

## 7. 未核实与局限

- **文档调研，不是实测。** 本文比较"官方文档宣称并提供入口"的能力，没有做 hands-on benchmark；实际行为、性能、成本可能不同。
- **ADK 子页面未逐项核实**：graph、resume、rewind、A2A 已核实入口；监督/回放/进化的细节没有逐页读完，矩阵中用 ◐/○ 保守标注。
- **MAF 跨语言差异**：entry checkpoint 是 Python 1.13.0 的行为；.NET/Go 的对应版本未逐项核实。
- **"未发现"不等于"不存在"**：实验性功能、示例代码、第三方插件可能提供本文标 ○ 的能力；本文以官方主文档为准。
- **语义边界仍需负责人确认**：
  1. "确定性回放"要求字段级一致，还是任务级一致？本文建议字段级，但具体字段清单应由 FEATURES/测试契约定义。
  2. "自我改进"是否包含记忆和调优？本文按"受门禁约束的自我修改"分析。
  3. "监督"是否必须包含组织级状态机？本文按"是"分析。
- **协议信息不是法律意见**：AutoGen 的双协议、Restate 的 BSL、Claude SDK 的商业条款，正式采用前应由法务/开源合规复核原文。
- **时间敏感**：以上结论基于 2026-12-12 的文档和版本；这些项目迭代很快，引用时应回看当日版本。

---

## 8. 来源

### 8.1 框架与 harness

- LangGraph 持久化：https://docs.langchain.com/oss/python/langgraph/persistence
- LangGraph 时间旅行：https://docs.langchain.com/oss/python/langgraph/use-time-travel
- LangGraph 容错：https://docs.langchain.com/oss/python/langgraph/fault-tolerance
- LangGraph 中断：https://docs.langchain.com/oss/python/langgraph/interrupts
- CrewAI Flows（`@persist`、resume/fork、`usage_metrics`、`@human_feedback`）：https://docs.crewai.com/en/concepts/flows
- CrewAI 训练：https://docs.crewai.com/en/concepts/training
- CrewAI 记忆：https://docs.crewai.com/en/concepts/memory
- AutoGen 仓库（归档说明）：https://github.com/microsoft/autogen
- Microsoft Agent Framework 概览：https://learn.microsoft.com/en-us/agent-framework/overview/agent-framework-overview
- Microsoft Agent Framework Checkpoints：https://learn.microsoft.com/en-us/agent-framework/workflows/checkpoints
- Microsoft Agent Framework HITL：https://learn.microsoft.com/en-us/agent-framework/workflows/human-in-the-loop
- OpenAI Agents SDK：https://openai.github.io/openai-agents-python/
- OpenAI Agents SDK HITL：https://openai.github.io/openai-agents-python/human_in_the_loop/
- OpenAI Agents SDK 多 agent：https://openai.github.io/openai-agents-python/multi_agent/
- OpenAI Agents SDK sessions：https://openai.github.io/openai-agents-python/sessions/
- Google ADK：https://google.github.io/adk-docs/
- Google ADK 2.0：https://google.github.io/adk-docs/2.0/
- Google ADK graph workflows：https://google.github.io/adk-docs/graphs/
- Google ADK resume：https://google.github.io/adk-docs/runtime/resume/
- Google ADK optimize：https://google.github.io/adk-docs/optimize/
- Pydantic AI durable execution：https://ai.pydantic.dev/durable_execution/overview/
- Pydantic AI Harness：https://pydantic.dev/docs/ai/harness/
- Claude Agent SDK：https://docs.claude.com/en/api/agent-sdk/overview
- Anthropic Commercial Terms：https://www.anthropic.com/legal/commercial-terms

### 8.2 参考层与协议

- Temporal 工作流定义：https://docs.temporal.io/workflow-definition
- DBOS 架构：https://docs.dbos.dev/architecture
- Restate：https://docs.restate.dev/
- Restate LICENSE（BSL 1.1）：https://github.com/restatedev/restate/blob/main/LICENSE
- DSPy：https://dspy.ai/
- 各项目协议与版本：GitHub REST API `https://api.github.com/repos/<owner>/<repo>`；PyPI JSON API `https://pypi.org/pypi/<package>/json`（均于 2026-12-12 读取）

---

*本文只做调研与建议，不修改 FEATURES.md、VISION.md 或任何测试契约。涉及产品语义的取舍请负责人决定。*
