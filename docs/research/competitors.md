# 竞品调研：现有多 agent 框架在监督、回放、进化、成本控制上的现状

> 任务：W-70。结论只来自可查证的公开文档与官方资料；每条判断后附来源链接。
> 调研日期：2026-12-10。文档会随产品迭代变化，引用的是当日版本；未直接核实的内容统一标注 **（未核实）**。
> 目的：核实 [VISION.md](../VISION.md#差异化) 中"现有框架"三行对比是否仍然成立，并给出对 Platoon 差异化定位的影响。

---

## 1. 调研方法与范围

### 1.1 方法

- 只使用官方文档、官方仓库和官方博客作为一手来源，逐条附链接。
- 区分"文档明确写到"和"从文档推断"：前者作为结论，后者标注推断并说明依据。
- 不把营销页里的形容词当作能力证据；优先引用带行为描述（配置项、API、限制条件）的文档页。
- 对"是否支持某能力"这类判断，以**官方文档是否宣称并提供可操作入口**为准；文档没写但可能有实验性实现的，标 **（未核实）**。

### 1.2 范围

按 W-70 的定义，覆盖五个维度：协作方式、失效处理、可复现（录制/回放）、成本控制、自我改进。

主调研对象（当前主流多 agent / agent 运行时框架）：

| 框架 | 定位 | 官方入口 |
| --- | --- | --- |
| LangGraph（LangChain） | 有状态的图编排 + 持久化/回放 | https://docs.langchain.com/oss/python/langgraph/persistence |
| CrewAI | 角色扮演式 Crew + 事件驱动 Flow | https://docs.crewai.com/ |
| AutoGen（Microsoft） | 多 agent 对话 + 分布式 runtime | https://microsoft.github.io/autogen/stable/ |
| Microsoft Agent Framework | AutoGen + Semantic Kernel 合并后的新一代框架 | https://learn.microsoft.com/en-us/agent-framework/overview/agent-framework-overview |
| OpenAI Agents SDK | 轻量 agents/handoffs/guardrails + tracing | https://openai.github.io/openai-agents-python/ |
| Google ADK | 图工作流 + 多 agent + 部署 | https://google.github.io/adk-docs/ |
| Pydantic AI | 类型安全 agent + 十种 durable execution 后端 | https://ai.pydantic.dev/ |

参考层（不是多 agent 框架本身，但直接决定"可复现/可靠执行"能做到什么程度）：

| 组件 | 与调研的关系 | 官方入口 |
| --- | --- | --- |
| Temporal | 持久化执行的确定性重放基准 | https://docs.temporal.io/workflow-execution |
| DBOS | 基于 Postgres 的 durable execution | https://docs.dbos.dev/architecture |
| Restate | durable runtime，含 agent 集成 | https://docs.restate.dev/ |
| DSPy | 用指标优化程序（自我改进的可参考范式） | https://dspy.ai/ |

---

## 2. 各框架概览

### 2.1 LangGraph

LangGraph 用图（节点 + 边）描述 agent 工作流，核心卖点是 **checkpointer 持久化**：每一步状态写入存储，支持人工介入、时间旅行和故障恢复。

- 持久化机制（checkpointer、thread、状态快照、人工介入、时间旅行、容错）集中写在持久化文档：https://docs.langchain.com/oss/python/langgraph/persistence
- 中断（interrupt）与恢复：节点可 `interrupt()`，恢复时**该节点从头重跑**，副作用需幂等：https://docs.langchain.com/oss/python/langgraph/interrupts
- 时间旅行：从历史检查点重放或分叉。文档明确写**回放会重新执行节点，LLM 调用/API 请求会再次发出，结果可能与原来不同**：https://docs.langchain.com/oss/python/langgraph/use-time-travel
- 容错：`RetryPolicy`、节点超时、空闲超时（`runtime.heartbeat()`）、错误处理/Saga 补偿、优雅停机、至少一次（at-least-once）语义：https://docs.langchain.com/oss/python/langgraph/fault-tolerance
- 可观测性：默认接 LangSmith（trace/评估/监控）：https://docs.langchain.com/oss/python/langgraph/observability
- 多 agent 模式（subagents、handoffs、router 等）：https://docs.langchain.com/oss/python/langchain/multi-agent

**小结**：LangGraph 是"检查点式可复现"的代表。它能回到某个状态点、能重放，但重放是**重新执行**，不是确定性重放；LLM 调用本身不保证结果一致。失效处理有节点级重试、超时、空闲心跳和补偿，但**没有组织级的心跳/降级状态机/人工接管协议**。

### 2.2 CrewAI

CrewAI 用"角色 + 任务 + 流程"建模，Crew 是团队，Flow 是事件驱动的工作流。

- 流程：`Process.sequential` 与 `Process.hierarchical`（经理 agent 规划、委派、校验）：https://docs.crewai.com/en/concepts/processes
- Agent：角色、目标、背景故事、记忆、委派能力：https://docs.crewai.com/en/concepts/agents
- Task：`expected_output`、`context` 依赖、`human_input` 人工复核、`guardrail`/`guardrails`（函数式或 LLM 式）与 `guardrail_max_retries`、结构化输出：https://docs.crewai.com/en/concepts/tasks
- Flow：start/listen/router、状态共享、持久化执行、长任务恢复：https://docs.crewai.com/en/concepts/flows
- 记忆：统一 Memory，保存时由 LLM 推断 scope/importance，召回按语义+时效+重要性打分：https://docs.crewai.com/en/concepts/memory
- 训练：`crewai train -n <迭代次数>`，用人类反馈反复优化：https://docs.crewai.com/en/concepts/training

**小结**：CrewAI 的协作是"角色扮演/SOP 式"：顺序或层级流程，经理负责拆解与验收。它有人工复核（`human_input`）和输出 guardrail，但**没有独立于业务逻辑的监督协议**（心跳、失联判定、越权拦截、状态机降级、人工接管）。Flow 有持久化/恢复，但不等于确定性回放。Training 是"用反馈调优"的早期形态，但缺少"回归门禁"式的上线约束。

### 2.3 AutoGen（Microsoft）与 Microsoft Agent Framework

AutoGen 是微软早期开源的多 agent 对话框架，有 AgentChat（高层）和 Core（分布式 runtime）两层。

- 团队与终止条件（`MaxMessageTermination`、`TextMentionTermination` 等）：https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/tutorial/termination.html
- 团队形态与选择：https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/tutorial/teams.html
- 状态保存/加载（`save_state`/`load_state`）：https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/tutorial/state.html
- 人工介入：https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/tutorial/human-in-the-loop.html
- 追踪与 OpenTelemetry：https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/tracing.html
- Core 架构（actor 模型、消息传递、分布式）：https://microsoft.github.io/autogen/stable/user-guide/core-user-guide/core-concepts/architecture.html

微软后来推出 **Microsoft Agent Framework**，明确把 AutoGen 与 Semantic Kernel 合并为统一框架：

- 概览（Agents / Harness Agent / Workflows / Integrations 四大块）：https://learn.microsoft.com/en-us/agent-framework/overview/agent-framework-overview
- 工作流概念：graph 与 functional 两种 API；**按 superstep 边界 checkpoint**；`RequestInfoExecutor` 人工介入；`as_agent()` 包装：https://learn.microsoft.com/en-us/agent-framework/concepts/workflows/

**小结**：AutoGen 的协作是自由对话 + 终止条件，失效处理主要靠终止/重试与人工介入；状态可存可载，但只是"存快照"，没有确定性回放。Microsoft Agent Framework 把 checkpoint、图工作流、可观测性做得更工程化，但文档层面仍未提供"录制后不调用真实模型、确定性重放整个多 agent 运行"的能力。

### 2.4 OpenAI Agents SDK

OpenAI Agents SDK 是轻量的 agents/handoffs/guardrails/sessions 运行时，强调 tracing。

- 总览（agents、handoffs、guardrails、sessions、HITL、tracing、sandbox agents）：https://openai.github.io/openai-agents-python/
- 多 agent 编排（agents-as-tools vs handoffs；LLM 编排 vs 代码编排；从 trace 做 eval）：https://openai.github.io/openai-agents-python/multi_agent/
- 人工介入（工具审批、`RunState` 序列化/恢复、崩溃恢复与幂等注意事项）：https://openai.github.io/openai-agents-python/human_in_the_loop/
- Tracing（traces/spans、默认可接 OpenAI dashboard、支持多种外部 processor）：https://openai.github.io/openai-agents-python/tracing/

**小结**：协作靠 handoffs（控制权转移）或 agents-as-tools（调用即子任务），本质仍是"对话/调用"驱动。HITL 用序列化 `RunState` 暂停/恢复，但官方明确提示审批**不保证副作用恰好一次**。Tracing 记录 span，可用于评估；**没有确定性回放**。

### 2.5 Google ADK

ADK 是 Google 的开源 agent 开发框架，强调图工作流、多 agent、评估与部署。

- 首页提法：多 agent 编排、graph workflows（"deterministic code + adaptive AI reasoning"）、性能评估、部署：https://google.github.io/adk-docs/

**小结**：ADK 2.0 主打 graph workflows 与确定性代码结合，工程化程度高。但"deterministic"指的是**编排逻辑确定**，不是"模型调用可确定性重放"。监督/回放/进化在首页未见组织级能力宣称 **（未核实具体子页面）**。

### 2.6 Pydantic AI

Pydantic AI 是类型安全的 agent 框架，最大特点是 **durable execution 后端可插拔**。

- Durable execution：支持 Temporal、DBOS、Prefect、Restate、Hatchet、AWS Lambda、Absurd、pgtask、Azure Durable Task、Airflow 共十种引擎；引擎 journal 模型请求与被包装的工具调用，重启后重放已完成部分、重试进行中的一步：https://ai.pydantic.dev/durable_execution/overview/
- Agent 与多 agent 用法：https://ai.pydantic.dev/agents/

**小结**：Pydantic AI 本身不解决多 agent 组织问题，但它把"可靠执行"做成了可替换的基础设施。这反过来说明：**durable execution / checkpoint 已经是行业公共能力**，不再是差异点；真正的差异点在于"回放能否不调用真实模型且结果一致"。

---

## 3. 五个维度逐一对比

### 3.1 协作方式

| 框架 | 协作模型 | 责任归属是否显式 | 是否支持平级协作 |
| --- | --- | --- | --- |
| LangGraph | 图（节点/边）+ 多 agent 模式（subagents/handoffs/router） | 边与状态可见，但"谁负责"由开发者设计，不是协议强约束 | 取决于图设计 |
| CrewAI | 顺序 / 层级流程，经理 agent 拆解与验收 | 角色/任务显式，层级流程有 manager 负责 | 有限（委派/经理模式） |
| AutoGen | 群聊/自由对话 + 终止条件 | 弱，靠对话约定 | 是（自由对话） |
| Microsoft Agent Framework | graph / functional workflow，executor 间传值 | 显式执行路径，责任靠图设计 | 取决于图 |
| OpenAI Agents SDK | handoffs（转移控制权）/ agents-as-tools（调用） | 调用关系可见，但无"责任链"语义 | 是（handoff/调用） |
| Google ADK | 多 agent 编排 + graph workflow | 由编排定义 | 取决于编排 |
| Pydantic AI | 单 agent 为主，多 agent 靠组合 | 不提供组织语义 | 无组织级概念 |

关键观察：

- 主流框架都能表达"谁调用谁"，但**没有一家把"任务责任"作为一等协议**（接受、汇报进度、交付、打回、责任转移）来约束。CrewAI 的 manager、LangGraph 的 handoff、OpenAI 的 handoff 都是**控制流**，不是**责任链**。
- VISION 中"协作靠聊天、没有明确任务边界/进度/验收/责任"的问题，在 2026 年底的这些框架里**部分被缓解**（CrewAI 的 task + expected_output + guardrail、LangGraph 的结构化状态），但**没有被统一为组织级协议**。

### 3.2 失效处理（监督、降级、人工接管）

| 框架 | 重试/超时 | 心跳/存活检测 | 循环打回检测 | 越权拦截 | 人工接管 | 组织级降级状态机 |
| --- | --- | --- | --- | --- | --- | --- |
| LangGraph | 有：`RetryPolicy`、节点超时、空闲超时、错误处理/Saga | 节点级 `runtime.heartbeat()`，非组织级 | 无专门语义 | 需自行实现 | `interrupt()` + 恢复 | 无 |
| CrewAI | guardrail 重试、`guardrail_max_retries` | 无 | 无专门语义 | 无组织级 | `human_input` 复核 | 无 |
| AutoGen | 终止条件 + 重试 | 无组织级 | 无专门语义 | 无组织级 | human-in-the-loop | 无 |
| MS Agent Framework | 图执行 + checkpoint + RequestInfoExecutor | 未在文档中宣称组织级放松 | 无专门语义 | 无组织级 | `RequestInfoExecutor` | 无 |
| OpenAI Agents SDK | 由调用方/工具体系负责 | 无组织级 | 无专门语义 | guardrails（内容/行为） | 工具审批 + `RunState` 恢复 | 无 |
| ADK | 框架级重试/超时（未逐项核实） | 未核实 | 未核实 | 未核实 | 支持人工介入（未逐项核实） | 未核实 |
| Pydantic AI | 由 durable engine 负责 | 引擎级（Temporal heartbeat 等） | 无 | 无组织级 | 无组织级协议 | 无 |

关键观察：

- **"心跳/看门狗"存在，但层级不同**。LangGraph 的 `runtime.heartbeat()` 和 Temporal 的 activity heartbeat 都是**单个步骤/活动**级别的存活信号，用来判定"这一步是否卡死"；它们不是"这个 agent 是否还在线、该不该被降级"的**组织级**信号。
- **"降级"和"人工接管"有零散能力，但没有状态机**。各家都能暂停等人工，但没有一家把"反复打回 → 停止自动重试 → 进入降级 → 通知监督者 → 人类选择继续/交付/取消"定义成协议。
- **越权拦截**：OpenAI Agents SDK 的 guardrails 主要针对输入/输出内容与行为合规；CrewAI 的 guardrail 针对 task 输出质量。它们都不是"按组织声明中的权限，拦截越权工具调用并累计违规"的机制。
- 结论：VISION "失效处理"一行的**方向仍然成立**，但必须承认**局部能力已被补齐**（重试、超时、节点心跳、人工暂停）。Platoon 的差异应从"有没有"转向"是否组织级、是否有状态机、是否可审计"。

### 3.3 可复现：录制与回放

这是本次调研最重要的发现。

| 框架 | 持久化/检查点 | 能否回到历史点 | 重放是否确定性 | 是否需调用真实模型 |
| --- | --- | --- | --- | --- |
| LangGraph | 有（checkpointer/thread） | 能（时间旅行） | **否**：回放重新执行节点，LLM/API 会再次调用，结果可能不同 | **是，会再次调用** |
| CrewAI | Flow 可持久化/恢复 | 有限 | 否 | 是 |
| AutoGen / MS Agent Framework | `save_state`/`load_state`、superstep checkpoint | 能恢复 | 否 | 是 |
| OpenAI Agents SDK | `RunState` 序列化/恢复 | 能恢复 | 否 | 是 |
| ADK | 未逐项核实 | 未核实 | 未核实 | 未核实 |
| Pydantic AI | 十种 durable engine journal | 能恢复 | **否**（重放的是 journal 里记录的结果，但新步骤仍调真实模型） | 部分（已完成步骤用记录，未完成步骤调用） |
| Temporal / DBOS / Restate | Event History / checkpoint / journal | 能恢复 | **工作流代码确定性重放，但副作用放在 activity/step 中，可能被重试** | 模型调用若在 activity 中，重放时用记录结果 |

关键证据（原文）：

> LangGraph 时间旅行文档：回放 "re-executes nodes—it doesn't just read from cache. LLM calls, API requests, and interrupts fire again and may return different results."
> 来源：https://docs.langchain.com/oss/python/langgraph/use-time-travel

> Temporal 工作流定义文档：工作流必须确定性；非确定性操作（API 调用、**LLM/AI 调用**、数据库查询）应放进 Activity，Activity 在重放路径之外执行。
> 来源：https://docs.temporal.io/workflow-definition

> DBOS：工作流函数必须确定性；非确定性操作放进 step；**step 完成后永不重执行，用 checkpoint 结果**。
> 来源：https://docs.dbos.dev/architecture

> OpenAI Agents SDK HITL：审批/恢复**不保证副作用恰好一次**（at-most/at-least once 的取舍）。
> 来源：https://openai.github.io/openai-agents-python/human_in_the_loop/

> Pydantic AI：durable engine 记录模型请求和被包装的工具调用，重启后重放已完成部分、重试进行中一步。
> 来源：https://ai.pydantic.dev/durable_execution/overview/

**解读**：

1. **"检查点/可恢复"已经是行业公共能力**：LangGraph、AutoGen、OpenAI SDK、Pydantic AI、Temporal、DBOS、Restate 都能做到进程崩溃后恢复。VISION 里"图编排有检查点"的说法准确，但**仅此而已不再稀缺**。
2. **"确定性回放整个多 agent 运行、且不调用真实模型"在调研的框架里没有发现**。LangGraph 明确说重放会再次调用 LLM 且结果可能不同；durable execution 的"确定性"是**工作流代码**的确定性，代价是把非确定性操作塞进 activity/step，且 step 可能被重试。这跟 Platoon 的 F-REC-002（给定录制，不调用真实模型，重放结果与录制时一致）**不是同一件事**。
3. 因此，VISION 差异化表中"可复现性"一行**不仅仍然成立，而且是当前最强的差异点**。但要精确表述：差异不在于"有没有录制/检查点"，而在于"**是否确定性重放、是否免真实模型、是否可用于回归门禁**"。

### 3.4 成本控制

| 框架 | 预算/限额 | 用量统计 | 按任务/agent 归集 | 模型选择是否数据驱动 |
| --- | --- | --- | --- | --- |
| LangGraph | 无内置预算语义（可观测性靠 LangSmith 统计） | LangSmith 有 token/cost 追踪 | 靠 trace 标签，非协议 | 手工（或自建路由） |
| CrewAI | 无组织级预算 | 有 usage metrics（需核实具体页） | 有限 | 手工 |
| AutoGen / MS AF | 无组织级预算 | OpenTelemetry 指标 | 靠 trace | 手工 |
| OpenAI Agents SDK | 无内置预算 | tracing 记录 usage | 靠 trace | 手工 |
| ADK | 未核实 | 评估/指标（未核实） | 未核实 | 手工 |
| Pydantic AI | `UsageLimits` 等用量控制（单 agent 级） | 有 usage | 单 agent | 手工 |
| Temporal/DBOS/Restate | 无模型成本语义 | 无 | 无 | 无 |

关键观察：

- **预算限额作为"组织级硬约束"普遍缺失**。多数框架把成本问题交给可观测性平台（LangSmith、OpenTelemetry、外部 eval），只能"事后看"，不能"事前拦"。达到上限后停止模型调用、任务以预算耗尽失败并通知上级，这套语义在调研的框架里没有对应协议。
- **模型选择普遍手工**。没有发现"根据本组织录制统计的成功率/打回率/单任务成本，推荐并验证模型切换"的内置能力。
- 结论：VISION "成本控制"一行**成立**，且竞争压力小于"协作"和"失效处理"。但要区分"用量统计/trace 成本"（已普及）和"预算硬限额 + 数据驱动分配 + 上线前验证"（仍稀缺）。

### 3.5 自我改进

| 框架 | 经验沉淀 | 自我修改提案 | 回归门禁 | 版本历史/回滚 | 边界（不改权限/预算/汇报） |
| --- | --- | --- | --- | --- | --- |
| LangGraph | 记忆/状态可持久化 | 无内置 | 无 | 无内置 | 无 |
| CrewAI | Memory + `crewai train` 反馈调优 | 无"提案"语义 | 无 | 无 | 无 |
| AutoGen / MS AF | 状态/记忆 | 无内置 | 无 | 无 | 无 |
| OpenAI Agents SDK | sessions/memory | 无内置 | 无 | 无 | 无 |
| ADK | 未核实 | 未核实 | 未核实 | 未核实 | 未核实 |
| Pydantic AI | 无（记忆靠组合） | 无 | 无 | 无 | 无 |
| DSPy | 有优化器（GEPA 等）按指标编译程序 | 是"程序优化"，非 agent 自我修改 | **有指标驱动**（编译时用 metric/trainset） | 模型/程序可保存版本 | 无组织边界概念 |

关键观察：

- **"记忆 + 用反馈调优"已经出现**（CrewAI Memory/Training、DSPy 优化器）。VISION 若把"自我改进"等价于"能记忆、能用反馈变好"，那这一行**不再完全空白**。
- 但调研的框架都缺少 **"提案 → 用历史录制做回归对比 → 指标不变差才生效 → 可回滚 → 不能越权改组织"** 这一整条**受门禁约束的进化闭环**。DSPy 的优化最接近"指标驱动"，但它优化的是单个程序/prompt，不是"在组织约束下修改自己的工作方式"。
- 因此，VISION "自我改进"一行**需要细化措辞**：差异不在"会不会记忆/调优"，而在"**进化是否受回归门禁和组织边界约束**"。这与 VISION 设计原则第 5 条（进化有边界）一致，但对比表里现在的"无 / 无 / 无"过于绝对，容易被 CrewAI Training 或 DSPy 反驳。

---

## 4. 跨框架总表

图例：● 明确支持并可按需启用；◐ 部分支持/需自建/仅局部；○ 未发现；？未核实。

| 能力 | LangGraph | CrewAI | AutoGen / MS AF | OpenAI SDK | ADK | Pydantic AI | Temporal/DBOS/Restate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 图/流程编排 | ● | ● | ● | ◐ | ● | ◐ | ○ |
| 任务责任协议（接受/进度/交付/打回） | ○ | ◐ | ○ | ○ | ○ | ○ | ○ |
| 平级协作 | ◐ | ◐ | ● | ◐ | ◐ | ○ | ○ |
| 重试/超时 | ● | ● | ● | ◐ | ？ | ● | ● |
| 节点/步骤心跳 | ● | ○ | ○ | ○ | ？ | ◐ | ● |
| 组织级失联检测 | ○ | ○ | ○ | ○ | ○ | ○ | ○ |
| 循环打回降级 | ○ | ○ | ○ | ○ | ○ | ○ | ○ |
| 越权拦截（按组织权限） | ○ | ○ | ○ | ◐ | ○ | ○ | ○ |
| 人工接管协议 | ◐ | ◐ | ◐ | ◐ | ◐ | ○ | ◐ |
| 检查点/恢复 | ● | ◐ | ● | ● | ？ | ● | ● |
| 历史点重放 | ● | ◐ | ◐ | ◐ | ？ | ● | ● |
| **确定性回放（免真实模型、结果一致）** | **○** | **○** | **○** | **○** | **？** | **○** | **○** |
| 预算硬限额 | ○ | ○ | ○ | ○ | ？ | ◐ | ○ |
| 用量/trace 统计 | ●（LangSmith） | ◐ | ●（OTel） | ● | ？ | ● | ◐ |
| 数据驱动模型分配 | ○ | ○ | ○ | ○ | ○ | ○ | ○ |
| 记忆/经验 | ◐ | ● | ◐ | ◐ | ？ | ○ | ○ |
| 自我修改提案 | ○ | ○ | ○ | ○ | ○ | ○ | ○ |
| 回归门禁 | ○ | ○ | ○ | ○ | ○ | ○ | ○ |
| 进化边界（不改权限/预算/汇报） | ○ | ○ | ○ | ○ | ○ | ○ | ○ |

---

## 5. 未核实与局限

- **Google ADK 的具体子页面未逐项核实**：首页宣称 graph workflows、评估、部署，但监督/回放/进化的细节需要读子页面。标 ？。
- **Microsoft Agent Framework 仍在新旧交替期**：AutoGen 与 Agent Framework 并存，部分能力在两套文档里表述不一；本文件分别引用，但"当前推荐版本"需负责人确认。
- **"未发现某能力"不等于"不存在"**：实验性功能、示例代码、第三方插件可能提供，本文件以官方主文档为准。特别是"自我改进"和"数据驱动模型分配"，可能有非官方实现。
- **版本与时间敏感**：以上结论基于 2026-12-10 的文档；这些项目迭代很快，引用时应回看当日版本。
- **成本数据未做实测**：本文件只比较"是否提供预算/归集/分配机制"，没有对比各框架的实际 token 开销。
- **语义边界待负责人确认**：
  1. "自我改进"是否包含"记忆 + 用反馈调优"？若包含，则 CrewAI/DSPy 已部分满足；若只指"受门禁约束的自我修改"，则仍空白。本文件按后者分析，但这是产品语义选择。
  2. "可复现"是否要求"结果逐字节一致"，还是"关键结果（成功/失败/打回次数）一致"？F-REC-002 目前写的是"任务结果与录制时一致"，建议明确到字段级。
  3. "监督"是否必须包含"组织级状态机"，还是"任何自动降级机制"都算？本文件按前者分析。

---

## 6. 对 Platoon 差异化定位的影响

### 6.1 逐行核对 VISION 差异化表

VISION 当前的对比如下（[VISION.md#差异化](../VISION.md#差异化)），本调研给出"是否仍成立"和"建议改写"：

| 维度 | VISION 原表述（Platoon 列） | 调研结论 | 建议 |
| --- | --- | --- | --- |
| 协作方式 | 责任链委派 + 平级柔性协作 | **仍成立**。主流框架有控制流（handoff/manager/graph），但没有"责任"作为一等协议。 | 保留；强调"责任刚性、协作柔性"是协议层面的差异，而非编排能力差异。 |
| 失效处理 | 心跳、降级状态机、人工接管 | **方向成立，措辞需收窄**。重试/超时/节点心跳/人工暂停已被 LangGraph、Pydantic AI、Temporal 等补齐；组织级失联、反复打回降级、越权累计、监督状态机仍空白。 | 改为"**组织级**心跳、降级状态机、人工接管"，明确层级差异。 |
| 可复现性 | 全量录制 + 确定性回放 | **仍成立且是最强差异点**。LangGraph 时间旅行明确会重新调用 LLM 且结果可能不同；durable execution 的确定性只覆盖工作流代码，副作用在 activity/step 中，可能重试。未发现"免真实模型、结果一致的整运行回放"。 | 保留并**加强证据**：点明竞品是"检查点重放"，Platoon 是"确定性回放 + 免真实模型 + 可用于回归门禁"。 |
| 成本控制 | 预算限额 + 按情报分配模型 | **仍成立**。预算硬限额、按任务/agent 归集、数据驱动分配在调研框架中普遍缺失；有的只是 trace/usage 统计。 | 保留；区分"用量可观测"（已普及）与"预算硬约束 + 分配验证"（仍稀缺）。 |
| 自我改进 | 经验沉淀 + 过回归门禁的进化 | **部分成立，需改写**。记忆与反馈调优已出现（CrewAI Memory/Training、DSPy 优化器）；缺的是"提案 + 历史录制回归门禁 + 可回滚 + 组织边界"。 | 改为"**受回归门禁和组织边界约束**的进化"，避免被"CrewAI 能 train / DSPy 能优化"直接反驳。 |

### 6.2 差异化仍然成立的三个支点

1. **确定性回放（F-REC-001/002）是当前未被满足的能力**。竞品的"可恢复/时间旅行"是控制流层面；一旦重放就要重新调用模型，结果不可比。Platoon 的"不调用真实模型、结果与录制一致"是**验证改动前提**的硬地基，也是回归门禁（F-EVO-003、F-INTEL-005）的前提。
2. **组织级监督协议（F-SUP）没有对标物**。节点心跳、重试、暂停都有人做，但"失联判定 → 反复打回 → 降级 → 通知监督者 → 人类选择继续/交付/取消"这条**状态机**在调研框架中未发现。
3. **受约束的进化（F-EVO）没有对标物**。CrewAI 的 training 和 DSPy 的优化器证明"能变好"不稀缺；稀缺的是"**用历史录制做回放对比、指标不变差才生效、可回滚、不能改权限/预算/汇报**"。

### 6.3 对 VISION 的具体建议（供负责人决定）

- **建议 1**：把差异化表最后两行（可复现性、自我改进）的"无/有"式绝对表述，改为**能力层级式**表述，避免与 CrewAI Training、DSPy、LangGraph time travel 的事实冲突。
- **建议 2**：在 VISION "问题"一节的"可复现"条目下，补一句区分："检查点恢复 ≠ 确定性回放；前者重跑会重新调用模型，后者不调用且结果一致。"
- **建议 3**：把"竞品调研"待办项（VISION 第 130 行）标记为已由本文件覆盖，**是否采纳改写由负责人拍板**，本文件不直接修改 VISION。
- **建议 4**：在对外表述中，把"监督/回放/进化/成本"四个词都加上限定词（组织级 / 确定性 / 受门禁约束 / 硬限额），否则容易被单个功能点对号入座。

---

*本文只做调研与建议，不修改 FEATURES.md、VISION.md 或任何测试契约。涉及产品语义的取舍请负责人决定。*
