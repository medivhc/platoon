# 阶段三场景（Given / When / Then）

> 本文件记录阶段三（`w17-replay-compare`）新增的外部行为：同一份录制、不同配置下的回放对比
> （F-REC-003）。场景 ID 与 `tests/` 中的用例名对应。
> 阶段三不改变既有的录制/回放语义；`platoon replay` 仍是严格一致性回放。

## 公共背景

除非场景另有说明，都基于标准组织：`pm`（上级是人类）、`dev`（上级是 pm）、`qa`（上级是 pm），
所有 agent 由脚本模型驱动。一次基线运行：人类下发目标，pm 委派给 dev，dev 交付，pm 验收后
交付给人类，根任务成功。

---

## 1. 回放对比

### F-REC-003-a 无配置变更时对比无差异

- Given 一份完整录制
- When 用户不提供候选声明或候选模型，直接对比该录制
- Then 比较结果 `changed` 为 `false`，差异列表为空
- And 基线与候选的任务终态、预算、模型调用次数一致
- And 原录制文件不被修改

### F-REC-003-b 降低预算后对比会报告任务与预算差异

- Given 一份基线录制：pm、dev 的预算均为 10000，根任务成功
- When 用户提供候选声明，把 pm 的预算改为 0，再次对比
- Then 比较结果 `changed` 为 `true`
- And 差异指出根任务从 `succeeded` 变为 `failed`，失败原因是 `budget_exhausted`
- And 差异指出 pm 的预算限额从 10000 变为 0
- And 候选运行的模型调用次数为 0，不会为了对比偷偷调用原模型

### F-REC-003-c 替换模型输出后对比会报告结果变化

- Given 一份基线录制：pm 委派给 dev，根任务成功
- When 用户提供候选脚本模型，让 pm 直接以失败交付结束根任务
- Then 比较结果 `changed` 为 `true`
- And 差异指出根任务从 `succeeded` 变为 `failed`
- And 差异指出根任务的 `result` 与 `failure_reason` 发生变化
- And 候选模型被调用，录制中的模型回合没有被再次使用

### F-REC-003-d 损坏的录制在对比前被拒绝

- Given 一份缺少组织声明或人类操作非法的录制
- When 用户调用对比
- Then 系统抛出 `invalid_recording`，说明具体字段
- And 不启动候选运行

### F-REC-003-e 旧录制没有快照时的降级比较

- Given 一份阶段二导出的录制，没有 `tasks` / `budget` 顶层对象
- When 用户直接对比该录制
- Then 基线任务只还原 `task_events` 中的终态
- And 预算基线从 `model_calls.cost` 求和、限额从录制中的组织声明读取
- And 缺少的字段不参与比较，不把“未知”误报为“改变”

### F-REC-003-f CLI 对比输出

- Given 一份合法录制
- When 用户执行 `platoon compare <recording> --json`
- Then 退出码为 0，stdout 是包含 `changed`、`baseline`、`candidate`、`differences` 的 JSON
- When 用户提供 `--org <候选声明>`，把某个角色预算改小
- Then 退出码仍为 0，`changed` 为 `true`，差异中包含该角色预算与任务状态
- When 录制文件非法
- Then 退出码为 2，stderr 包含 `invalid_recording`，不输出 traceback
