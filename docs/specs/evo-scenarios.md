# 经验沉淀场景（Given / When / Then）

> 本文描述 `FEATURES.md` 中 `F-EVO-001` 的对外可观察行为。经验沉淀由任务状态转换
> 确定性触发，不新增模型调用、不消耗预算，也不改变录制格式与版本。

## 公共背景

- 标准组织声明包含 `pm`、`dev`、`qa` 三个 scripted 角色；决策上下文场景把 `dev` 换成
  替身大模型，用来检查模型收到的消息。
- 经验按 agent 隔离，每条经验都能指回来源任务 ID；`org.experiences(agent)` 返回按沉淀
  顺序排列的列表，未知角色抛 `unknown_agent`。

## F-EVO-001-a 打回与成功都会沉淀经验

**Given** `pm` 把任务委派给 `dev`，`dev` 交付后被 `pm` 以某个原因打回，随后重做并被验收通过
**When** 查询 `org.experiences("dev")`
**Then** 先出现一条 `kind="rejection"` 的经验，带打回原因与来源子任务 ID；随后出现一条
`kind="success"` 的经验，同样带来源子任务 ID
**And** `pm` 的经验库不包含这两条经验。

## F-EVO-001-b 失败沉淀失败原因

**Given** 人类直接向 `dev` 提交任务，`dev` 交付时声明失败并给出原因
**When** 任务进入 `failed` 并查询 `org.experiences("dev")`
**Then** 出现一条 `kind="failure"` 的经验，`reason` 与 `failure_reason` 一致，`summary`
同时包含来源任务 ID 与原因。

## F-EVO-001-c 其他失败路径同样沉淀

**Given** `dev` 的预算上限小于一次花费动作的金额
**When** 任务因预算耗尽失败
**Then** `dev` 的经验库出现一条 `kind="failure"`、`reason="budget_exhausted"` 的经验
**And** 记录发生在任务状态变更的同一处状态机路径上，不依赖特定模型类型。

## F-EVO-001-d 取消不沉淀，成功交付会沉淀

**Given** 人类直接向 `dev` 提交任务，第一次成功交付，第二次在汇报进度后被取消
**When** 两次任务都结束后查询 `org.experiences("dev")`
**Then** 只有成功那次产生一条 `kind="success"` 经验，来源为对应任务 ID
**And** 被取消的任务不产生经验。

## F-EVO-001-e 经验库隔离、可查询且返回副本

**Given** `dev` 与 `qa` 各自完成过任务
**When** 分别查询 `org.experiences("dev")`、`org.experiences("qa")` 与 `org.experiences()`
**Then** 每个 agent 只看到自己的经验，全部查询按沉淀顺序包含两者
**And** 查询未知角色抛 `unknown_agent`；修改返回的列表或条目不会影响组织中的经验库。

## F-EVO-001-f 同类任务在决策上下文中参考历史经验

**Given** `dev` 使用非脚本模型，第一次执行“实现登录接口”失败，随后再次执行同一目标的任务
**When** 检查模型收到的消息
**Then** 第一次决策的上下文没有“历史经验：”段落；第二次决策的上下文中出现“历史经验：”
段落，包含失败原因、失败类型与来源任务 ID
**And** 第三次执行不同目标（无共享关键词）的任务时，上下文中不再出现该历史经验段落。

## F-EVO-001-g 决策上下文最多引用三条最近经验且不跨角色

**Given** `dev` 连续四次在同类任务上失败，随后再次执行同类任务
**When** 检查最后一次决策的消息
**Then** “历史经验：”段落只包含最近三条经验，按最近沉淀优先排列，最早一条不出现
**And** 同一目标交给 `qa` 执行时，`qa` 的决策上下文不包含 `dev` 的经验。

## F-EVO-001-h 回放与对比确定性重建同一份经验库

**Given** 一次包含失败与成功任务的运行录制
**When** 导出录制、执行 `replay` 与 `compare`
**Then** 回放得到的 `org.experiences(...)` 与原运行完全一致，回放仍不调用模型
**And** `compare` 的结果为无差异，录制格式保持 `version=1` 且不要求新增字段。

## F-EVO-001-i 交互式 shell 查询经验库

**Given** 组织中已沉淀若干经验
**When** 用户在 shell 中执行 `experiences <agent>`（可带 `--json`）
**Then** 输出该 agent 的经验列表，字段与 `org.experiences(agent)` 一致
**And** 缺少角色参数时输出 `cli_error` 用法提示，shell 不退出。


---

# 自我改进提案场景（Given / When / Then）

> 本文描述 `FEATURES.md` 中 `F-EVO-002` 的对外可观察行为。进化提案由 agent 在未结束的当前任务中
> 通过动作提出，只记录不生效，不新增模型调用、不消耗预算，也不改变录制格式与版本。

## 公共背景

- 标准组织与 `F-EVO-001` 相同：`pm`、`dev`、`qa` 三个 scripted 角色；提出提案前，该 agent 自己
  必须已经有至少一条经验可供引用。
- 提案快照字段固定为 `id` / `agent` / `version` / `field` / `content` / `rationale` / `evidence` /
  `status`；每个 agent 的版本号独立递增，提案 ID 在全组织内按创建顺序递增。

## F-EVO-002-a 基于自己的经验提出提案

**Given** `dev` 曾经有一次失败任务，经验库里有经验 `e1`
**When** `dev` 在新任务中执行 `propose_evolution {field, content, evidence, rationale}`
**Then** 返回 `action_result(ok=True)` 与提案快照，`status="proposed"`、`version=1`、`agent="dev"`，
`evidence` 与原因保留
**And** `org.evolutions("dev")` 可查询到该提案，`org.evolutions()` 包含它，`pm` / `qa` 的提案列表为空
**And** 角色的当前 `duty`、`tools`、汇报树与预算不变，提案不会立即生效

## F-EVO-002-b 版本号按 agent 独立递增、提案 ID 全组织递增

**Given** `dev` 与 `qa` 各自已有自己的经验
**When** `dev` 先后提出两份提案、`qa` 提出一份提案
**Then** 三份提案的 `id` 依次为 `p1`、`p2`、`p3`
**And** `dev` 的两份提案 `version` 依次为 `1`、`2`，`qa` 的提案 `version` 为 `1`

## F-EVO-002-c 提案库隔离、可查询且返回副本

**Given** `dev` 与 `qa` 各自提出过提案
**When** 分别查询 `org.evolutions("dev")`、`org.evolutions("qa")` 与 `org.evolutions()`
**Then** 每个 agent 只看到自己的提案，全部查询按创建顺序包含两者
**And** 修改返回的列表或条目不会影响组织中的提案库；查询未知角色抛 `unknown_agent`

## F-EVO-002-d 非法提案被拒绝且不产生副作用

**Given** `dev` 正持有未结束的任务，并有自己的经验 `e2`
**When** `dev` 依次提交非法 `field`、空白 `content`、空/重复/不存在/引用他人经验的 `evidence`、
非法 `rationale` 或缺少必需参数的 `propose_evolution`
**Then** 每次动作返回 `ok=False, error="invalid_request"`
**And** 不生成提案、不消耗提案 ID 或版本号；同一回合后续的合法提案仍成功并得到 `p1` / `version=1`

## F-EVO-002-e 没有未结束的当前任务不能提出提案

**Given** `dev` 没有自己的未结束任务，只收到一条 `collab_requested` 观察
**When** `dev` 的执行回合里提交 `propose_evolution`
**Then** 动作返回 `ok=False, error="invalid_state"`，不生成提案
**And** 同一回合仍可正常答复该协作请求

## F-EVO-002-f 非脚本模型基于上下文中的经验 ID 提出提案

**Given** `dev` 使用非脚本模型，第一次任务失败后产生经验 `e1`
**When** `dev` 执行下一次任务，模型在决策上下文中看到带经验 ID 的“历史经验：”并输出
`propose_evolution`
**Then** 系统解析动作并生成引用 `e1` 的提案，随后模型可继续交付使任务成功
**And** 决策上下文与动作协议保持稳定 JSON 契约

## F-EVO-002-g 回放与对比确定性重建提案库

**Given** 一次包含 `propose_evolution` 动作与后续成功交付的运行录制
**When** 导出录制、执行 `replay` 与 `compare`
**Then** 回放得到的 `org.evolutions(...)` 与原运行完全一致，回放不调用模型
**And** `compare` 的结果为无差异，录制格式保持 `version=1` 且没有新增提案字段

## F-EVO-002-h 交互式 shell 查询提案库

**Given** 组织中已有提案
**When** 用户在 shell 中执行 `evolutions <agent>`（可带 `--json`）
**Then** 输出该 agent 的提案列表，字段与 `org.evolutions(agent)` 一致
**And** 缺少角色参数时输出 `cli_error` 用法提示，shell 不退出
