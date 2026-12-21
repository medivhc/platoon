# 柔性协作场景（Given / When / Then）

> 本文件记录 `FEATURES.md` 第 9 节 `F-COLLAB-001` 平级协作请求的外部行为场景。
> 场景 ID 与 `tests/e2e/test_collab.py` 中的用例对应。

## 公共背景

除非场景另有说明，都基于标准组织：`pm`（上级是人类）、`dev`（上级是 pm）、`qa`（上级是 pm），
所有 agent 由脚本模型驱动。协作请求不创建子任务、不改变任务执行方；请求挂载在发起方当前任务的
`collaborations` 追溯列表中。超时默认由组织声明 `supervision.collab_timeout_s` 控制。

---

## 1. 平级协作请求

### F-COLLAB-001-a 对方接受协作请求

- Given 人类向 pm 下发任务，pm 正在执行该任务
- When pm 向 dev 发起 `collab_request`，dev 收到 `collab_requested` 后以 `accept` 和答复文本回应
- Then pm 收到 `collab_answered`，请求状态为 `accepted`、原因为 `null`、答复文本保留
- And pm 的任务快照 `collaborations` 中能看到这条请求的最新结果
- And 任务的执行方仍是 pm、`children` 仍为空，pm 可以继续交付并使任务成功

### F-COLLAB-001-b 对方拒绝协作请求

- Given 人类向 pm 下发任务，pm 正在执行该任务
- When pm 向 dev 发起 `collab_request`，dev 以 `reject` 和理由回应
- Then pm 收到 `collab_answered`，请求状态为 `rejected`、原因为 `declined`
- And 任务追溯链记录该拒绝结果，任务责任仍在 pm，pm 仍可继续完成任务

### F-COLLAB-001-c 超时未答复视为拒绝

- Given 组织声明把 `supervision.collab_timeout_s` 配成很短的超时
- When pm 向 dev 发起 `collab_request`，而 dev 没有答复该请求
- Then 超过超时时间后请求自动变为 `rejected`、原因为 `timeout`、答复为 `null`
- And pm 收到 `collab_answered` 观察，任务追溯链同步更新，pm 仍可继续完成任务

### F-COLLAB-001-d 可以向任意其他 agent 发起请求

- Given 同一个组织内的平级或跨部门角色
- When 一个 agent 向不是其直接下级的另一个角色发起请求
- Then 请求被接受并送达对方，不受汇报线限制
- And 向自己发起请求按 `invalid_request` 拒绝，向未定义角色发起按 `unknown_agent` 拒绝

### F-COLLAB-001-e 协作不转移任务责任也不干扰被请求方自己的任务

- Given dev 自己有一个执行中的任务
- When pm 向 dev 发起协作请求且 dev 答复接受
- Then dev 自己任务的执行方、状态、子任务与 `collaborations` 保持不变
- And 协作请求只出现在 pm 任务的追溯链里

### F-COLLAB-001-f 非法请求与非法答复不产生副作用

- Given pm 在任务中、dev 持有待答复请求
- When 出现空白 `ask`、未知对象、非法 `decision`、重复答复或当前轮次没有待答复请求
- Then 动作返回稳定的错误结果（`invalid_request` / `unknown_agent` / `invalid_state`）
- And 不创建新请求、不改变待答复请求状态，后续合法请求与答复仍可成功

### F-COLLAB-001-g 录制与回放确定性还原协作与超时

- Given 一次包含接受、拒绝与超时未答复的协作运行
- When 导出录制并回放，以及用同一录制执行对比
- Then 回放不调用模型，消息、任务状态事件与人类操作位置与录制一致
- And 任务快照的 `collaborations` 还原相同的请求状态、答复与拒绝原因，超时不会因逻辑时钟停住而丢失

### F-COLLAB-001-h 旧录制缺少协作字段仍可回放与对比

- Given 一份不含 `collaborations` 字段的旧录制
- When 回放该录制并执行对比
- Then 任务快照按空的 `collaborations` 列表归一化，不因新增字段分叉
- And 损坏的 `collaborations`（非列表、状态非法或字段类型错误）按 `invalid_recording` 拒绝

---

## 2. 按能力找人（F-COLLAB-002）

角色可以用可选的 `capabilities` 列表声明能力标签；`collab_request {capability, ask}` 不需要
指定 `to`，由系统按确定顺序选出当前可用的候选并把候选列表返回给发起方。

### F-COLLAB-002-a 按能力自动选中第一候选并记录任务追溯

- Given dev 声明能力 `review`，qa 未声明该能力
- When pm 在当前任务中执行 `collab_request {capability: "review", ask: "请评审接口"}`
- Then 动作成功，结果的 `capability` 为 `review`、`candidates` 只含 `dev`
- And dev 收到 `collab_requested`，请求快照的 `to` 为 `dev`，并出现在 pm 任务的
  `collaborations` 追溯列表里
- And dev 接受后 pm 收到 `collab_answered`，pm 仍可完成自己的任务

### F-COLLAB-002-b 空闲程度优先

- Given dev 与 qa 都声明同一能力，dev 正在执行自己的任务，qa 处于待命
- When pm 发起该能力的协作请求
- Then 结果 `candidates` 中 qa 排在 dev 前，且请求只发给 qa
- And pm、qa 与 dev 各自任务的执行方、状态与追溯链保持正确

### F-COLLAB-002-c 历史表现排序与角色名兜底

- Given 两个同能力候选都没有未结束任务，其中一个成功任务更多或累计打回更少
- When 发起该能力的协作请求
- Then 历史表现更好的候选排在前面并被选中
- And 两个候选各方面都相同时按角色名升序排序

### F-COLLAB-002-d 不可用候选与无候选不产生副作用

- Given 声明了该能力的目标处于 `suspended` 或已失联，或组织里没有其他可用候选
- When 发起该能力的协作请求
- Then 不可用目标不出现在 `candidates` 中且不被通知；没有候选时返回 `no_capable_agent`
- And `capability` 为空/非字符串、同时给出 `to` 与 `capability`、非法 `ask` 返回
  `invalid_request`，没有未结束任务返回 `invalid_state`
- And 被拒绝的调用不创建请求、不改变已有请求状态，随后合法请求仍可成功

### F-COLLAB-002-e 能力声明校验与缺省为空

- Given 角色声明的 `capabilities` 不是字符串列表、含空字符串或非字符串条目
- When 校验并启动组织
- Then 以 `invalid_org_spec` 拒绝并指出 `roles.<name>.capabilities`
- And 未声明 `capabilities` 的角色按空能力处理，不会被该能力的请求选中

### F-COLLAB-002-f 录制回放对比确定性与旧录制兼容

- Given 一次按能力发起并完成的协作运行
- When 导出录制并执行回放与对比
- Then 录制保留角色声明的 `capabilities`，回放确定性地选中同一候选并还原请求快照
- And `compare` 结果无差异；缺少 `capabilities` 的旧录制仍可按空能力回放与对比
