# Agent 生命周期场景（Given / When / Then）

> 本文描述 `FEATURES.md` 中 `F-LIFE-001` 与 `F-LIFE-002` 的对外可观察行为。
> `F-LIFE-002` 的可选配置为顶层 `lifecycle.idle_timeout_s` 与单角色覆盖
> `roles.<name>.idle_timeout_s`，默认 `0` 与旧行为一致：任务结束立即回到待命。

## 公共背景

- 标准组织声明包含 `pm`、`dev`、`qa` 三个 scripted 角色；除非场景另有说明，
  `lifecycle.idle_timeout_s` 省略（等价于 `0`）。
- 等待状态使用轮询，不使用固定睡眠；时间阈值在测试中按既有的测试时间缩放执行。

## F-LIFE-002-a 收到任务自动激活

**Given** 已启动的组织中 `dev` 处于 `standby`
**When** 人类直接向 `dev` 提交一个任务，`dev` 的脚本回合为交付成功
**Then** 任务执行期间 `dev` 的状态为 `active`，待命时间不会阻止任务启动
**And** 未配置空闲时间（`idle_timeout_s` 为 `0`）时，任务结束后立即回到 `standby`。

## F-LIFE-002-b 空闲计时到期后休眠

**Given** 声明配置 `lifecycle.idle_timeout_s` 为正数
**When** `dev` 完成唯一任务且没有其他接受中/执行中的任务
**Then** `dev` 先保持 `active`，超过阈值后转为 `standby`
**And** 监督事件中出现一条 `agent_slept`，其 `agent` 为 `dev`、`task` 为 `null`，且同一段空闲不重复记录。

## F-LIFE-002-c 休眠期间不消耗模型预算、新任务可唤醒

**Given** `dev` 已因空闲回到 `standby`
**When** 组织在一段休眠窗口内没有事件，随后又向 `dev` 提交新任务
**Then** 休眠窗口内 `dev` 的模型调用次数与预算用量保持不变
**And** 新任务到达后 `dev` 重新变为 `active`、完成任务后再次按阈值休眠，模型调用次数随真实回合增加。

## F-LIFE-002-d 单角色覆盖全局休眠时间

**Given** 顶层 `lifecycle.idle_timeout_s` 为正数，且 `dev` 配置了更短的角色级
`roles.dev.idle_timeout_s`，`qa` 未覆盖
**When** `dev` 与 `qa` 都完成任务进入空闲
**Then** `dev` 先于 `qa` 回到 `standby`，而 `qa` 此时仍保持 `active`
**And** 最终 `qa` 按全局时间回到 `standby`；`platoon validate --json` 的
`lifecycle.effective_idle_timeout_s` 报告两者各自生效的秒数。

## F-LIFE-002-e 暂停与退出状态不被空闲计时改写

**Given** 某个 agent 因违规超过上限进入 `suspended`，或组织已停止使所有 agent 进入 `exited`
**When** 等待超过空闲阈值
**Then** 这些 agent 的状态保持 `suspended` / `exited`，不会被改成 `standby`
**And** 不出现为这些状态记录的 `agent_slept` 事件。

## F-LIFE-002-f 非法休眠配置被拒绝

**Given** 组织声明把 `lifecycle` 写成非映射，或把 `lifecycle.idle_timeout_s` /
`roles.<name>.idle_timeout_s` 写成负数、非有限数（`nan` / `inf`）、布尔或非数值字符串
**When** 校验或启动组织
**Then** 以 `invalid_org_spec` 失败并在 `location` 指出出错字段
**And** 不启动任何 agent、不调用模型。

## F-LIFE-002-g 录制保留配置与旧录制兼容

**Given** 一份配置了正数 `lifecycle.idle_timeout_s` 或角色覆盖的运行录制
**When** 导出录制并执行回放 / 对比
**Then** 录制保留已配置的 `lifecycle` 与角色覆盖字段，回放成功且对比无差异
**And** 删除这些字段模拟旧录制后仍可按默认 `0` 回放，任务结果与人类操作位置一致。
