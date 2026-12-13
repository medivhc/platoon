# 2. 跑通第一个任务

本篇目标：用一个只有一个角色的最小组织，把目标交给该角色，看它接收、汇报、交付，最后拿到结果。
前置：[安装与自检](01-install.md)已完成。下一篇：[走完验收闭环](03-acceptance-loop.md)。

---

## 1. 先看要用的两个文件

教程示例放在 `examples/tutorial/`。

[`hello-org.yaml`](../../examples/tutorial/hello-org.yaml) 定义组织：只有一个 `dev` 角色，
直接向人类汇报，预算 10000，模型为 `scripted`。

```yaml
org: hello
roles:
  dev:
    reports_to: null      # null 表示直接向人类汇报
    budget: 10000
    model: scripted
```

[`hello-turns.yaml`](../../examples/tutorial/hello-turns.yaml) 是 `scripted` 模型的预排回合。
每个角色按顺序消费自己的回合：

```yaml
dev:
  - {action: report, progress: 正在生成 hello.txt}
  - {action: deliver, status: success, artifact: hello.txt}
```

- `report`：汇报进度，内容会进入任务快照的 `progress` 列表。
- `deliver`：交付结果。`status: success` 表示成功，`artifact` 是本次产出。

---

## 2. 校验组织声明

```bash
platoon validate examples/tutorial/hello-org.yaml
```

期望：

```text
org: hello
roles:
- dev
members: []
knowledge: []
workspace: null
```

校验通过只说明声明合法；此时还没有启动组织，也没有创建任何任务。

---

## 3. 下发并等待第一个任务

```bash
platoon run examples/tutorial/hello-org.yaml \
  --script examples/tutorial/hello-turns.yaml \
  --record-dir recordings/tutorial-hello \
  --submit "写一份 hello.txt" \
  --acceptance "文件内容为 hello" \
  --to dev \
  --wait 5 \
  --export recordings/tutorial-hello/run.json \
  --json
```

参数含义：

| 参数 | 作用 |
| --- | --- |
| `--script` | 给 `scripted` 角色提供预排回合 |
| `--record-dir` | 录制与工作副本的目录 |
| `--submit` | 启动后立即下发目标 |
| `--acceptance` | 验收标准，原样保存在任务里 |
| `--to` | 目标交给哪个角色，必须是已声明角色 |
| `--wait` | 最多等待多少秒；默认 5 秒，超时以退出码 3 返回当前快照 |
| `--export` | 退出前导出录制 |
| `--json` | 以 JSON 打印任务快照 |

期望输出：

```json
{
  "id": "t1",
  "state": "succeeded",
  "issuer": "human",
  "assignee": "dev",
  "goal": "写一份 hello.txt",
  "acceptance": "文件内容为 hello",
  "progress": [
    "正在生成 hello.txt"
  ],
  "result": {
    "artifact": "hello.txt"
  },
  "failure_reason": null,
  "rejections": 0,
  "children": []
}
```

看到 `state` 为 `succeeded`、`result.artifact` 为 `hello.txt`，第一个任务就跑通了。

---

## 4. 刚刚发生了什么

```text
human
  └─ t1 写一份 hello.txt（dev）
       ├─ report  正在生成 hello.txt
       └─ deliver hello.txt
```

1. `submit` 创建根任务 `t1`，发起者是 `human`，执行者是 `dev`，初始状态 `accepted`。
2. `dev` 开始处理，任务进入 `running`。
3. `dev` 汇报进度，`progress` 追加一条字符串。
4. `dev` 成功交付，任务进入 `succeeded`。

注意：这里没有出现 `delivered`（等待验收）状态。**人类直接下发给执行方的任务，成功交付后直接完成**；
只有 agent 发起的子任务才会先进入 `delivered`，等发起方验收。下一篇会看到这条路径。

---

## 5. 读懂任务快照

`--json` 输出的是任务快照，字段含义如下：

| 字段 | 含义 |
| --- | --- |
| `id` | 任务 ID，根任务通常是 `t1`，后续按创建顺序编号 |
| `state` | 当前状态，见下表 |
| `issuer` | 谁发起的：`human` 或角色名 |
| `assignee` | 谁负责执行 |
| `goal` | 目标描述 |
| `acceptance` | 验收标准 |
| `progress` | 按时间顺序的进度汇报 |
| `result` | 成功交付的结果；没有时为 `null` |
| `failure_reason` | 失败或取消原因；正常时为 `null` |
| `rejections` | 被打回次数 |
| `children` | 由本任务委派出的子任务 ID，按创建顺序 |

常见状态：

| 状态 | 含义 |
| --- | --- |
| `accepted` | 已分配，等待执行方开始 |
| `running` | 执行中 |
| `delivered` | 已交付，等待发起方验收（只出现在 agent 发起的任务上） |
| `succeeded` | 成功结束 |
| `failed` | 失败结束，原因在 `failure_reason` |
| `cancelled` | 被取消 |
| `awaiting_human` | 打回超过上限，等待人工接管 |

---

## 6. 换成交互式方式

去掉 `--submit`，就进入交互式 shell：

```bash
platoon run examples/tutorial/hello-org.yaml \
  --script examples/tutorial/hello-turns.yaml \
  --record-dir recordings/tutorial-hello
```

在 `platoon>` 提示符下依次输入：

```text
submit --to dev --acceptance "文件内容为 hello" 写一份 hello.txt
task t1
quit
```

`submit` 会立即返回任务 ID；`task t1` 查看当前快照。输入 `help` 可以看到全部命令，
`agents` 看角色，`tasks` 看全部任务。

---

## 7. 检查清单

- [ ] `platoon validate examples/tutorial/hello-org.yaml` 通过
- [ ] 下发命令退出码为 0
- [ ] `t1` 状态为 `succeeded`
- [ ] `progress` 里有 `正在生成 hello.txt`
- [ ] `result.artifact` 为 `hello.txt`
- [ ] 录制文件已导出到 `recordings/tutorial-hello/run.json`
- [ ] 能解释为什么这里没有 `delivered` 状态

下一步：[走完验收闭环](03-acceptance-loop.md)。
