# 5. 回放与对比

本篇目标：把一份录制变成可复现的证据——先原样回放，确认任务状态与人类操作位置一致；
再换脚本或组织声明做对比，观察配置变化带来的差异。全程不调用模型。
前置：[走完验收闭环](03-acceptance-loop.md)已完成。

---

## 1. 三个动作的关系

```mermaid
flowchart LR
    R[run 启动组织] -->|--export| F[(run.json 录制)]
    F -->|replay| V{verified?}
    V -->|true| A[任务状态 / 消息 / 人类操作一致]
    F -->|compare 原配置| C0[changed=false]
    F -->|compare --script/--org| C1[changed=true + differences]
```

文字版：

```text
run --export--> run.json --replay--> verified
                          \--compare--> changed + differences
```

- `run`：真实执行一次，把模型回合、消息、任务事件与人类操作位置写进录制；
- `replay`：只按录制重建运行，**不调用模型**，用 `verified` 判断是否与录制一致；
- `compare`：用同一份录制的输入，在候选配置下重新跑，输出任务、预算与模型调用差异。

```mermaid
sequenceDiagram
    participant CLI as platoon
    participant REC as 录制 run.json
    participant ORG as 候选组织
    participant MODEL as ReplayModel
    CLI->>REC: 读取 messages / task_events / model_calls / human_actions
    CLI->>ORG: 按 after_seq 注入人类操作
    ORG->>MODEL: 取录制中的模型回合
    MODEL-->>ORG: 返回录制结果（不访问真实模型）
    ORG-->>CLI: 重建任务状态
    CLI->>CLI: 对比并输出 verified / changed
```

---

## 2. 生成一份录制

```bash
platoon run examples/tutorial/rework-org.yaml \
  --script examples/tutorial/rework-turns.yaml \
  --record-dir recordings/tutorial-replay \
  --submit "交付登录功能" \
  --acceptance "可以登录" \
  --to pm \
  --wait 5 \
  --wait-state succeeded \
  --export recordings/tutorial-replay/run.json \
  --json
```

`--export` 写出录制；`--wait-state succeeded` 表示等到根任务成功再返回。录制里包含：

| 字段 | 内容 |
| --- | --- |
| `messages` | agent 之间的消息 |
| `task_events` | 任务状态变化 |
| `model_calls` | 每次模型回合的角色、输入与输出 |
| `human_actions` | 人类操作及其 `after_seq` 位置 |
| `tasks` / `budget` | 对比用的基线快照 |

---

## 3. 原样回放

```bash
platoon replay recordings/tutorial-replay/run.json --json
```

期望关键字段：

```json
{
  "org": "rework",
  "verified": true,
  "model_calls": 10,
  "message_count": 5,
  "task_event_count": 9,
  "human_action_count": 1,
  "tasks": {
    "t2": {
      "state": "succeeded",
      "rejections": 1,
      "result": {"artifact": "login_v2.py"}
    }
  }
}
```

重点看：

- `verified: true`：任务状态、消息与人类操作位置都和录制一致；
- `model_calls > 0`：回放消耗的是录制中的回合，不是真实模型调用；
- `human_action_count`：录制里的人类操作数量，回放会按 `after_seq` 注入。

只想看一个任务：

```bash
platoon replay recordings/tutorial-replay/run.json --task t2
```

`--task` 只过滤展示，不会跳过其他任务的回放校验。

---

## 4. 对比同一份录制的不同配置

### 4.1 原配置：应当无差异

```bash
platoon compare recordings/tutorial-replay/run.json --json
```

期望：

```json
{
  "org": "rework",
  "changed": false,
  "differences": [],
  "human_actions": {"recorded": 1, "applied": 1}
}
```

`human_actions.recorded == applied` 说明录制中的人类操作全部被注入。

### 4.2 换回合脚本：观察结果差异

[`examples/tutorial/replay-alt-turns.yaml`](../../examples/tutorial/replay-alt-turns.yaml)
与 `rework-turns.yaml` 结构相同，但最终产物是 `login_v2_alt.py`：

```bash
platoon compare recordings/tutorial-replay/run.json \
  --script examples/tutorial/replay-alt-turns.yaml --json
```

期望 `changed: true`，差异集中在任务结果：

```json
{
  "changed": true,
  "differences": [
    {
      "kind": "task",
      "task": "t1",
      "field": "result",
      "baseline": {"artifact": "login_v2.py"},
      "candidate": {"artifact": "login_v2_alt.py"}
    },
    {
      "kind": "task",
      "task": "t2",
      "field": "result",
      "baseline": {"artifact": "login_v2.py"},
      "candidate": {"artifact": "login_v2_alt.py"}
    }
  ]
}
```

### 4.3 换组织声明：观察配置影响

```bash
platoon compare recordings/tutorial-replay/run.json \
  --org candidate-org.yaml --json
```

候选声明可以调整角色、预算或监督参数；差异会按 `task` / `budget` / `model_calls`
分类出现在 `differences` 里。

> `compare` 的退出码 `0` 只表示“对比完成”，**不表示“没有差异”**。是否有差异看
> `changed` 与 `differences`。

---

## 5. 输出字段与退出码

| 字段 / 退出码 | 含义 |
| --- | --- |
| `verified` | 回放结果是否与录制一致 |
| `changed` | 候选运行是否与基线有差异 |
| `differences` | 差异列表，含 `kind` / `task` / `field` / `baseline` / `candidate` |
| `differences[].kind` | `task`、`budget`、`model_calls` |
| `human_actions.recorded` | 录制中的人类操作数量 |
| `human_actions.applied` | 候选运行实际注入的人类操作数量 |
| 退出码 `0` | 回放 / 对比完成 |
| 退出码 `2` | `invalid_recording`（录制损坏）或 `replay_diverged`（回放分叉） |
| 退出码 `1` | 本地 IO 错误，例如录制文件不存在（`cli_error`） |

---

## 6. 常见问题

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `invalid_recording` | 录制缺字段、版本不符或被手工改坏 | 用导出时的同版本重新 `--export` |
| `replay_diverged` | 回放状态与录制不一致 | 检查是否改过组织声明/回合脚本，重新导出 |
| `changed: true` 但看不出原因 | 差异在预算或模型调用次数 | 看 `differences[].kind`，或加 `--json` 保留完整输出 |
| `applied < recorded` | 候选运行提前失败，后续人类操作未到期 | 先看 `differences` 与退出码，确认候选配置是否有效 |
| 回放很慢 | 录制过大或调度线程繁忙 | 用 `--task` 缩小展示范围；回放仍会校验完整录制 |

回放与对比的完整字段见 [用户指南 6.3 命令行](../USER-GUIDE.md#63-命令行cli) 与
[检验与回放设计](../DESIGN.md)；录制格式错误由 `platoon replay` 的稳定错误码守护。
