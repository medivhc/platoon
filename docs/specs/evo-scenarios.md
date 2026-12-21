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
