# 阶段二场景（Given / When / Then）

> 本文件记录阶段二（`p3-product-loop`，后续在 `w16-replay-err` 补强）新增或收紧的外部行为。
> 场景 ID 与 `tests/` 中的用例名对应。
> 阶段二不新增任务状态机语义，只补齐回放保真、错误恢复与 CLI 产品闭环。

## 公共背景

除非场景另有说明，都基于标准组织：`pm`（上级是人类）、`dev`（上级是 pm）、`qa`（上级是 pm），
所有 agent 由脚本模型驱动，打回上限 2 次。

---

## 1. 录制与回放

### F-REC-002-c 回放取消发生在录制中的位置

- Given 一次运行：人类提交目标，pm 把任务委派给 dev，dev 交付后等待验收
- When 人类在 dev 交付后取消根任务，随后导出录制
- Then 根任务与 dev 子任务都进入"已取消"
- And 回放该录制时，取消发生在录制记录的输入边界，而不是回放开始时
- And 回放后的任务状态与录制一致，人类操作位置（`after_seq`）与原录制逐项一致

### F-REC-002-d 回放人工接管发生在录制中的位置

- Given 一次运行：pm 连续打回 dev 三次，子任务进入"等待人工接管"
- When 人类选择继续并给出指示，dev 重做后 pm 验收并交付给人类
- Then 根任务成功，子任务打回次数为 3
- And 回放该录制时，人工接管在中段正确位置注入，回放结果与录制一致
- And 回放记录的人类操作位置与原录制逐项一致

### F-REC-002-e 损坏的录制被明确拒绝

- Given 一份缺少组织声明的录制文件
- When 用户调用回放
- Then 系统抛出 `invalid_recording`，说明缺少组织声明
- And 不启动回放、不调用模型

### F-REC-002-f 回放分叉被定位

- Given 一份合法录制
- When 录制的任务状态事件被篡改，导致重放结果与录制不一致
- Then 系统抛出 `replay_diverged`
- And 错误原因指出第一个分叉发生在 `task_events` 的第几项

### F-REC-002-h 回放发布发生在录制中的位置

- Given 一次运行：人类在任务进行中向频道发布消息
- When 回放该录制
- Then 发布发生在录制记录的输入边界
- And 回放后 agent 收到的频道消息与录制时一致
- And 回放记录的人类操作位置与原录制逐项一致

### F-REC-002-i 回放停止发生在录制中的位置

- Given 一次运行：人类在任务进行中停止组织
- When 回放该录制
- Then 停止发生在录制记录的输入边界
- And 未结束任务进入 `cancelled`，agent 进入 `exited`
- And 回放记录的人类操作位置与原录制逐项一致

### F-REC-002-j 损坏的人类操作被拒绝

- Given 一份录制，其中的人类操作缺少必需字段、payload 类型错误或使用了未知动作
- When 用户调用回放
- Then 系统抛出 `invalid_recording`，说明第几项人类操作、哪个字段有问题
- And 不启动回放、不调用模型

### F-REC-002-k 未知任务状态被拒绝

- Given 一份录制的 `task_events` 中出现了格式不认识的任务状态
- When 用户调用回放
- Then 系统抛出 `invalid_recording`，并指出该状态
- And 不执行回放

### F-REC-002-l 越过录制终点的人类操作被立即报告

- Given 一份录制，其中的人类操作 `after_seq` 大于录制终点的输入序号
- When 用户调用回放
- Then 系统立即抛出 `replay_diverged`，指出越界的 `after_seq`
- And 不等待回放超时

### F-REC-002-m 损坏的 JSON 文件被拒绝

- Given 一份不是合法 JSON 的录制文件
- When 用户调用回放
- Then 系统抛出 `invalid_recording`，原因包含 JSON 解析失败
- And 不输出 traceback、不启动回放

### F-REC-002-n 版本缺失或不支持被拒绝

- Given 一份录制，缺少 `version`，或版本为 `0` / `2` / 字符串 / 布尔值
- When 用户调用回放
- Then 系统抛出 `invalid_recording`，指出缺失或不受支持的版本
- And 不把缺失版本静默当作当前版本

### F-REC-002-o 必需列表缺失被拒绝

- Given 一份录制，缺少 `messages`、`task_events` 或 `model_calls`
- When 用户调用回放
- Then 系统抛出 `invalid_recording`，指出缺少的列表
- And 不进入回放

### F-REC-002-p 录制元素字段损坏被拒绝

- Given 一份录制的 `messages` 元素缺少来源/目标/事件，或 `model_calls` 的
  `observation` / `turn` / `cost` 类型错误
- When 用户调用回放
- Then 系统抛出 `invalid_recording`，指出具体列表与元素
- And 不把类型错误降级为 `replay_diverged` 或静默跳过

### F-REC-002-q 修复录制后可以恢复回放

- Given 一份原本可回放的录制被注入损坏内容
- When 用户先回放失败，再把同一文件修复为原始内容
- Then 第二次回放成功，任务状态与原始录制一致
- And 不需要重启进程或清理回放临时目录

### F-REC-002-s 损坏的任务快照被拒绝

- Given 一份录制的任务快照状态未知、打回次数不是非负整数，或失败原因不是字符串 / null
- When 用户调用回放或对比
- Then 系统抛出 `invalid_recording`，指出具体任务与字段
- And 不在回放或对比过程中降级为 `replay_diverged` 或未捕获的 Python 异常

### F-REC-002-t 损坏的预算元数据被拒绝

- Given 一份录制的预算 `agents` 不是对象、账本形状错误，或 `used` / `limit` 不是非负整数
- When 用户调用回放或对比
- Then 系统抛出 `invalid_recording`，指出具体预算路径
- And 不把损坏的数值静默当作 0，也不在对比时抛出未捕获的异常

---

## 2. Agent 运行时

### F-AGENT-001-c 运行期模型故障可恢复

- Given 组织启动时模型检查通过
- When 运行中模型服务突然不可用，dev 的下一次决策失败
- Then dev 当前任务以 `model_unavailable` 失败
- And 发起方 pm 收到 `task_failed` 通知
- And 调度线程与组织继续运行，人类仍能提交并查询新任务

---

## 3. CLI 产品闭环

### P3-CLI-01 运行、导出、回放一条路径

- Given 一份组织声明与脚本回合文件
- When 用户执行 `platoon run ... --submit ... --export run.json`
- Then 任务成功，录制写入 `run.json`
- When 用户执行 `platoon replay run.json --json`
- Then 退出码为 0，输出 `verified: true`，任务最终状态与运行结果一致

### P3-CLI-02 回放损坏录制

- Given 一份缺少组织声明的录制
- When 用户执行 `platoon replay broken.json`
- Then 退出码为 2，stderr 含 `invalid_recording`

### P3-CLI-03 启动前校验参数

- Given 用户执行 `platoon run ... --submit <goal>` 但没有提供 `--to`
- When 命令开始执行
- Then 在启动组织之前以退出码 2 失败
- And 不创建录制目录或工作副本

### P3-CLI-04 人工中断

- Given 组织已启动并正在交互式等待输入
- When 用户按下 `Ctrl-C`
- Then 若指定了 `--export`，先导出录制
- And 组织被优雅停止
- And 进程以退出码 130 结束

### P3-CLI-05 回放分叉与修复

- Given 一份由 `platoon run --submit ... --export` 导出的合法录制
- When 篡改 `task_events` 后执行 `platoon replay`
- Then 退出码为 2，stderr 以 `replay_diverged` 开头并指出 `task_events`
- When 把同一文件改成非法 JSON 后执行 `platoon replay`
- Then 退出码为 2，stderr 以 `invalid_recording` 开头且没有 traceback
- When 把同一文件恢复为原始内容后再次执行 `platoon replay`
- Then 退出码为 0，输出 `verified: true`
- And 不需要重启进程或清理临时目录

### P3-CLI-06 已安装 CLI 回放人类操作位置

- Given 用户通过已安装的 `platoon` 跑出包含发布与停止的录制
- When 执行 `platoon replay <recording> --json`
- Then 退出码为 0，输出 `verified: true`
- And 发布与停止按录制中的 `after_seq` 注入，停止后的任务状态为 `cancelled`
- Given 另一份录制在任务等待人工接管时执行了 `takeover ... continue`
- When 执行 `platoon replay`
- Then 回放结果与原运行一致，打回次数与最终任务状态都相同

### P3-CLI-07 CLI 回放语义损坏与恢复

- Given 一份缺少 `version` 或 `model_calls` 元素字段损坏的录制
- When 执行 `platoon replay`
- Then 退出码为 2，stderr 含 `invalid_recording` 并指出具体字段，且没有 traceback
- When 把同一文件修复为原始内容后再次执行 `platoon replay`
- Then 退出码为 0，输出 `verified: true`
- Given 一份追加了 `after_seq` 越过录制终点的人类操作的录制
- When 执行 `platoon replay`
- Then 退出码为 2，stderr 含 `replay_diverged` 并指出越界的 `after_seq`
- Given 用户用 `--task` 指定一个不存在的任务
- When 回放已完成
- Then 退出码为 2，stderr 含 `unknown_task`，且没有 traceback
