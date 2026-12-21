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
