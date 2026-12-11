# Platoon 用户指南

本指南面向第一次使用 Platoon 的开发者，说明如何安装、启动、下发任务、定义组织，以及当前版本实际能做什么、还不能做什么。

> 重要：本文只描述**当前代码的真实行为**。Platoon 仍处于 MVP 骨架阶段，部分能力尚未实现，遇到底层 `NotImplementedError` 属于正常现象。能力边界见[第 10 节](#10-当前能力边界)。

---

## 1. 这是什么

Platoon 把 L4 智驾中间件的工程方法（发布订阅、任务状态机、心跳与监督、录制回放、资源调度）引入多 agent 协作：你写一份**组织声明**（角色、汇报线、权限、预算），启动一个组织，再向组织下发目标。

- 概念与决策：[`docs/VISION.md`](VISION.md)
- 对外功能点（稳定 ID）：[`FEATURES.md`](../FEATURES.md)
- 内部设计：[`docs/DESIGN.md`](DESIGN.md)
- 开发方法论：[`AGENTS.md`](../AGENTS.md)

**当前没有命令行入口。** `pyproject.toml` 未定义 `[project.scripts]`，一切都通过 Python API（`platoon.api`）或测试夹具驱动。VISION 里设想的"一条命令启动组织"尚未实现。

---

## 2. 环境要求

| 项 | 要求 |
| --- | --- |
| Python | `>= 3.11`（`pyproject.toml` 的 `requires-python`） |
| 运行时依赖 | `pyyaml>=6` |
| 开发依赖 | `pytest>=8`、`ruff>=0.6`、`mypy>=1.10`、`types-PyYAML`、`pre-commit>=3` |
| 操作系统 | 任意装有 Python 的环境；工作区相关能力（尚未实现）需要 `git` |

如果系统里 `python` 命令不存在，改用 `python3`，或先建虚拟环境：

```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

---

## 3. 安装

在仓库根目录执行：

```bash
pip install -e ".[dev]"
pre-commit install        # 可选：提交前自动跑 lint、类型检查、可追溯性检查
```

`-e`（可编辑安装）让 `src/platoon` 的改动立即生效；`[dev]` 一并安装测试与 lint 工具。

验证安装：

```bash
python -c "import platoon; print(platoon.__version__)"
# 0.0.1
```

---

## 4. 30 秒验证

跑测试是当前最直接确认环境是否正常的方式：

```bash
pytest                                   # 本地：未实现的用例会显示为失败（红灯）
PLATOON_PENDING=xfail pytest             # 与 CI 一致：把“未实现”记为 xfail，其它失败照常失败
python tools/check_trace.py              # 可追溯性：每个 [MVP] 功能点是否都有测试引用
```

在当前 `main` 上的预期结果（与本指南编写时一致）：

```text
43 passed, 1 skipped, 30 xfailed        # PLATOON_PENDING=xfail
功能点 64 个，其中 MVP 32 个；已有测试覆盖的 MVP：32/32
```

> 区分"未实现"和"失败"：设置 `PLATOON_PENDING=xfail` 时，只有 `NotImplementedError`（以及 `platoon.api` 缺失）会被记为 xfail；其它任何失败仍然让流水线变红。本地做 TDD 时不要设置该变量，红灯会照常显示。

---

## 5. 定义组织：组织声明（YAML）

组织声明是 Platoon 对用户暴露的核心契约。它由 [`src/platoon/spec.py`](../src/platoon/spec.py) 读取并校验，示例见 [`tests/e2e/fixtures/orgs/mvp.yaml`](../tests/e2e/fixtures/orgs/mvp.yaml)。

### 5.1 完整示例

```yaml
org: mvp

roles:
  pm:
    reports_to: null            # null 表示直接向人类汇报
    subscribe: ["org/eng/**"]
    tools: []
    budget: 10000
    model: scripted
    duty: "拆解目标、验收结果"     # 可选
  dev:
    reports_to: pm
    subscribe: ["org/eng/dev/**"]
    tools: [read_file, write_file]
    budget: 10000
    model: scripted
  qa:
    reports_to: pm
    subscribe: ["org/eng/qa/**"]
    tools: [read_file, run_tests]
    budget: 10000
    model: scripted

knowledge:
  policy/code-style:
    owner: pm
    value: "PEP 8"

supervision:
  heartbeat_timeout_s: 0.5
  max_rejections: 2
  max_violations: 2
  max_invalid_outputs: 2
```

### 5.2 字段说明

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `org` | 是 | 组织名，非空字符串 |
| `roles` | 是 | 角色映射，不能为空 |
| `roles.<name>.reports_to` | 是 | 上级角色名，或 `null`（直接向人类汇报）；必须指向已定义角色 |
| `roles.<name>.budget` | 是 | 非负整数 |
| `roles.<name>.model` | 是 | 非空字符串。**当前只支持 `scripted`**，其它值会让 `launch()` 抛 `NotImplementedError` |
| `roles.<name>.subscribe` | 否 | 频道 key 表达式列表，默认 `[]` |
| `roles.<name>.tools` | 否 | 工具名列表，默认 `[]`；只接受 `read_file` / `write_file` / `run_tests` |
| `roles.<name>.duty` | 否 | 职责描述，字符串或 `null` |
| `knowledge` | 否 | 共享知识映射，每项含 `owner`（必须是已定义角色）与 `value`（任意 YAML 值） |
| `supervision.heartbeat_timeout_s` | 否 | 心跳超时秒数，正数，默认 `0.5` |
| `supervision.max_rejections` | 否 | 打回上限，默认 `2` |
| `supervision.max_violations` | 否 | 违规上限，默认 `2` |
| `supervision.max_invalid_outputs` | 否 | 无效模型输出上限，默认 `2` |
| `workspace.repo` | 否 | 工作区仓库路径；相对路径按声明文件所在目录解析，支持 `~` |
| `workspace.test` | 否 | 测试命令字符串 |

### 5.3 校验规则与错误

声明非法时抛出 `platoon.errors.PlatoonError`，满足：

- `.code == "invalid_org_spec"`
- `.location` 指出出错字段（如 `roles.dev.reports_to`）
- `.reason` 给出人类可读原因

会触发校验失败的常见情况：

- 顶层不是映射；`org` 为空；`roles` 为空或缺失必填字段；
- `reports_to` 指向未定义角色，或汇报关系成环（错误里会打印 `a -> b -> a`）；
- `budget` 为负数或布尔值；`model` 为空；
- `tools` 含未知工具名；
- `knowledge.<key>.owner` 不是已定义角色；
- `workspace.repo` 不是目录、不是已有至少一个提交的 git 仓库。

---

## 6. 用 Python API 启动组织

公开入口在 [`src/platoon/api.py`](../src/platoon/api.py)。当前可用的是 `launch()`；`replay()` 与 `load_recording()` 仍是未实现的占位。

```python
from pathlib import Path
from platoon.api import launch

org = launch(
    Path("tests/e2e/fixtures/orgs/mvp.yaml"),
    model=my_scripted_model,     # 必填；scripted 角色从这里取回合
    llm=None,                    # 非 scripted 角色用，当前路径尚未实现
    record_dir=Path("recordings"),
)

try:
    task_id = org.submit("交付登录功能", "可以登录", to="pm")
    print(org.task(task_id))
finally:
    org.stop()
```

### 6.1 `launch()` 的真实行为

- 读取并校验组织声明；失败抛 `invalid_org_spec`。
- 若存在 `model` 不是 `scripted` 的角色，**直接抛 `NotImplementedError`**（`非 scripted 模型尚未实现：<模型名>`）。因此当前 `model_unavailable` 错误码尚未真正产生。
- 为每个角色创建运行时（`AgentRunner`），订阅各自频道，启动后台调度线程，所有 agent 初始为 `standby`。
- `record_dir` 为必填关键字参数；目前只保存路径，录制导出尚未实现。

### 6.2 `OrgHandle` 方法可用性

`launch()` 返回一个 `Org`，实现 `tests/e2e/harness/harness.py` 里 `OrgHandle` 契约的一部分：

| 方法 | 当前状态 | 说明 |
| --- | --- | --- |
| `agents()` | 可用 | 返回 `{name: {role, reports_to, state, model, duty}}` |
| `tree()` | 可用 | 返回 `{name: "human", children: [...]}` 的汇报树，节点带 `state` |
| `submit(goal, acceptance, to)` | 可用 | 人类下发任务，返回 `task_id`；`to` 必须是已声明角色，否则 `unknown_agent` |
| `task(task_id)` | 可用 | 返回任务快照（见 7.1） |
| `cancel(task_id)` | 可用 | 递归取消任务及其未结束子任务 |
| `publish(channel, body)` | 可用 | 人类向频道发布消息 |
| `received(agent)` | 可用 | 返回该 agent 收到过的 `[{channel, body}]` |
| `kb_get(key)` | 可用 | 返回 `{value, version, owner}`；不存在抛 `kb_not_found` |
| `budget(agent=None)` | 可用 | 返回 `{used, limit}`；不传 agent 返回全组织合计；未知 agent 抛 `unknown_agent` |
| `stop()` | 可用 | 幂等；取消所有未结束任务并把 agent 置为 `exited` |
| `supervisor()` | 未实现 | 抛 `NotImplementedError` |
| `takeover(...)` | 未实现 | 抛 `NotImplementedError` |
| `violations(agent)` | 未实现 | 抛 `NotImplementedError` |
| `export_recording(path)` | 未实现 | 抛 `NotImplementedError` |

> 任务快照里的 `result` 在"带工作区"场景应包含可 `git apply` 的统一 diff，但这依赖尚未实现的工作区能力，当前不会出现 `change` 字段。

---

## 7. 任务模型

### 7.1 任务快照字段

`org.task(task_id)` 返回：

```json
{
  "id": "t1",
  "state": "accepted",
  "issuer": "human",
  "assignee": "pm",
  "goal": "交付登录功能",
  "acceptance": "可以登录",
  "progress": ["完成 30%"],
  "result": {"artifact": "login.py"},
  "failure_reason": null,
  "rejections": 0,
  "children": ["t2"]
}
```

### 7.2 状态

| 状态 | 含义 |
| --- | --- |
| `accepted` | 已接受、尚未开始 |
| `running` | 执行中 |
| `delivered` | 已交付，等待发起方验收 |
| `succeeded` | 验收通过 / 人类任务直接成功 |
| `failed` | 失败（`failure_reason` 说明原因） |
| `cancelled` | 已取消 |
| `degraded` / `awaiting_human` | 降级 / 等待人工接管（监督能力，尚未实现） |

终态为 `succeeded` / `failed` / `cancelled`。

**当前允许的状态转换**（定义在 [`src/platoon/task.py`](../src/platoon/task.py)）：

```text
accepted  -> running
running   -> delivered / succeeded / failed
delivered -> running / succeeded
```

`cancelled` 由取消逻辑直接设置。其它转换会触发内部错误 `InvalidTransition`。

### 7.3 Agent 可执行的动作

Agent 的回合来自模型。当前 **scripted 模型**可执行的动作里，真正被实现的是：

| 动作 | 参数 | 效果 |
| --- | --- | --- |
| `delegate` | `to, goal, acceptance` | 向**直接下级**创建子任务；越级返回 `not_direct_subordinate` |
| `report` | `progress` | 追加一条进度 |
| `deliver` | `status=success` + `artifact` 等，或 `status=failure` + `reason` | 成功则置 `delivered`（发起方是 human 时直接 `succeeded`）；失败置 `failed` |
| `reject` | `reason` | 发起方打回已交付的任务，任务回到 `running` |
| `accept` | 无 | 发起方验收，置 `succeeded` |
| `read_kb` | `key` | 读取共享知识并记录读取历史 |
| `write_kb` | `key, value` | owner 写入，版本号 +1；非 owner 返回 `kb_not_owner` |
| `spend` | `amount` | 从本 agent 预算扣费；扣完即判定耗尽 |

尚未实现、调用会抛 `NotImplementedError` 的动作：`call_tool`、`publish`、`hang`。`wait` 只是结束本轮，不产生 `action_result`。

> 人类侧不受此限制：`org.publish()` 可以直接发布消息，`org.cancel()` 可以直接取消任务。上面说的是 **agent 回合里的动作**。

### 7.4 错误码

动作被拒绝时，结果形如 `{"event": "action_result", "action": ..., "ok": false, "error": "<code>"}`。人类调用抛出的异常则带 `.code`。

| 错误码 | 何时出现 |
| --- | --- |
| `invalid_org_spec` | 组织声明非法 |
| `not_direct_subordinate` | 委派给非直接下级（同级或上级） |
| `kb_not_found` | 读取不存在的共享知识 |
| `kb_not_owner` | 非 owner 写入共享知识 |
| `task_already_ended` | 取消已进入终态的任务 |
| `unknown_agent` | 向未声明角色下发任务 |
| `unknown_task` | 查询/操作不存在的任务 |
| `model_unavailable` | 契约已定义，但当前非 scripted 路径先抛 `NotImplementedError` |
| `tool_not_allowed` | 契约已定义，工具调用尚未实现 |
| `outside_workspace` | 契约已定义，工作区尚未实现 |

### 7.5 失败原因常量

契约里定义了 `budget_exhausted`、`assignee_lost`、`agent_suspended`、`org_stopped`、`invalid_output`。当前会真正写入了两个：

- `budget_exhausted`：`spend` 把某 agent 的预算扣到 `used >= limit` 后，该 agent 名下处于 `accepted` / `running` 的任务失败；若发起方不是人类，会收到 `task_failed` 通知。此后不再为它取回合。
- `org_stopped`：`stop()` 取消未结束任务时带上它。

其余原因依赖尚未实现的监督与真实模型循环。

---

## 8. 频道与共享知识

### 8.1 频道订阅（已实现）

频道按 `/` 分段，支持通配符：

- `*` 匹配**一段**；
- `**` 匹配**零到多段**。

例如 `org/eng/**` 能收到 `org/eng`、`org/eng/dev`、`org/eng/dev/login`。实现见 [`src/platoon/bus.py`](../src/platoon/bus.py)。

```python
org.publish("org/eng/dev/login", {"msg": "开始实现登录"})
print(org.received("dev"))   # [{"channel": "org/eng/dev/login", "body": {"msg": "..."}}]
```

- 同一 agent 对同一频道重复订阅只投递一次。
- 消息按订阅注册顺序投递。
- 当前是进程内实现，VISION 规划的 Zenoh 通信层尚未替换。

### 8.2 共享知识（已实现）

- 每个键有唯一 `owner`；只有 owner 能写，写入后 `version` 自增。
- 读取返回 `{value, version, owner}`。
- 人类通过 `org.kb_get(key)` 读取；agent 通过 `read_kb` / `write_kb` 动作读写。
- 实现见 [`src/platoon/kb.py`](../src/platoon/kb.py)。

---

## 9. 编写一条 scripted e2e 用例（当前推荐的试用方式）

当前没有 CLI，也没有打包好的模型实现。最贴近真实用法的路径是：用测试夹具启动组织，用 `ScriptedModel` 指定每个角色的回合。

`pytest` 夹具（`tests/e2e/conftest.py`）已经提供 `launch`、`model`、`spec`、`llm`、`workspace`、`record_dir`。

```python
# tests/e2e/test_my_flow.py
from __future__ import annotations

import pytest

from tests.e2e.flows import ACCEPT, GOAL, delegate_to_dev, deliver_ok
from tests.e2e.harness import turn

pytestmark = pytest.mark.mvp


@pytest.mark.feature("F-TASK-004")
def test_human_goal_reaches_success(launch, model):
    org = launch()

    # pm 把目标委派给 dev；dev 交付；pm 验收
    _, child = delegate_to_dev(
        org,
        model,
        dev=[deliver_ok("login.py")],
        pm_after=[turn("accept")],
    )

    task = org.wait_task(child["id"], "succeeded")
    assert task["result"]["artifact"] == "login.py"
```

要点：

- 用例名以场景/功能点开头，并加 `@pytest.mark.feature("F-XXX-000")` 与 `mvp` / `v2` / `later` 之一。
- 等待一律用 `org.wait_task` / `wait_child` / `wait_agent` / `wait_until`，不要写固定 `sleep`。
- 断言"不会发生"用 `stays`。
- `ScriptedModel.script(role, *turns)` 为每个角色排队回合；`WAIT` 表示结束本轮等待下一事件。
- 每个回合的观察必然是带 `event` 字段的 dict（`task_assigned`、`task_delivered`、`task_rejected`、`task_failed`、`task_cancelled`、`instruction`、`action_result`）。完整协议见 [`tests/e2e/harness/scripted_model.py`](../tests/e2e/harness/scripted_model.py)。

运行它：

```bash
pytest tests/e2e/test_my_flow.py -v
python tools/check_trace.py      # 确认你引用的功能点 ID 真实存在
```

---

## 10. 当前能力边界

下表是本指南编写时（分支基于 `origin/main`，最近提交 `7b560b7`）的真实状态。以 `PLATOON_PENDING=xfail pytest` 的结果为准：**43 passed / 1 skipped / 30 xfailed**。

### 已实现

- 组织声明加载与校验（含汇报环检测、工具白名单、工作区仓库检查）
- 启动组织、查询 agent 列表与汇报树、优雅停止（幂等）
- 人类下发任务、查询任务、递归取消任务
- scripted agent 的 `delegate` / `report` / `deliver` / `reject` / `accept`
- 任务状态机与快照
- 共享知识读写（单一写入者、版本号）
- 频道发布订阅与 `*` / `**` 通配匹配
- 预算：`spend` 扣费、耗尽即失败任务并通知、`org.budget()` 按 agent / 全组织查询
- agent 生命周期：`standby` ↔ `active`，停止后 `exited`

### 尚未实现（调用会抛 `NotImplementedError`）

- 非 `scripted` 模型（真实 LLM 决策循环、上下文构建、输出解析、重试、按调用计费）
- `call_tool` / `publish` / `hang` 三个 agent 动作
- 工作区：git worktree、路径越界约束、读写文件、跑测试、导出 diff
- 监督者：心跳失联、违规计数、打回超限降级、人工接管、监督状态
- 录制、导出、确定性回放、`load_recording`
- CLI、模板生成、对话生成组织等 V2/后续能力

---

## 11. 常用命令速查

```bash
# 安装
pip install -e ".[dev]"
pre-commit install

# 测试
pytest                              # 全部；本地未实现项显示为失败
PLATOON_PENDING=xfail pytest        # 与 CI 一致；未实现记为 xfail
pytest -m mvp                       # 只跑 MVP
pytest -k F_TASK_005                # 只跑某个功能点
pytest tests/harness_selftest       # 只验证测试基础设施
pytest tests/e2e/test_task.py -v    # 只跑任务模块

# 可追溯性与进度
python tools/check_trace.py         # 默认检查 [MVP]
python tools/check_trace.py --all   # 检查全部功能点
pytest -rx --junitxml=report.xml
python tools/ci_summary.py report.xml   # 生成按模块统计的实现进度

# Lint 与类型检查
ruff check .
ruff format --check .
mypy
```

---

## 12. FAQ

**Q：启动时报 `NotImplementedError: 非 scripted 模型尚未实现：xxx`？**
A：当前只支持 `model: scripted`。请把组织声明里各角色的 `model` 设为 `scripted`，或等待真实模型接入。

**Q：为什么本地 `pytest` 有一堆失败，CI 却是绿的？**
A：CI 设置了 `PLATOON_PENDING=xfail`，只把"因未实现而失败"的用例记为 xfail。本地不设该变量，红灯照常显示，方便 TDD。想复现 CI：`PLATOON_PENDING=xfail pytest`。

**Q：`invalid_org_spec` 怎么定位是哪一行错了？**
A：捕获 `PlatoonError`，读 `.location`（字段路径）和 `.reason`（原因），例如 `roles.dev.reports_to` / `引用了未定义的角色 qa`。

**Q：预算怎么配置、怎么查、耗尽会怎样？**
A：角色的 `budget` 字段是上限。agent 回合里的 `spend` 动作扣费；`used >= limit` 即判定耗尽，该 agent 名下 `accepted` / `running` 的任务会以 `budget_exhausted` 失败并通知发起方，之后不再为它取回合。用 `org.budget("dev")` 查单个 agent、`org.budget()` 查全组织。

**Q：为什么 `org.supervisor()` / `org.violations()` 也抛 `NotImplementedError`？**
A：监督（心跳失联、违规计数、降级、人工接管）是 MVP 里尚未落地的模块，契约已定义、实现未完成。它们对应的用例目前是 xfail。

**Q：人类下发的任务交付后，为什么不用 `accept` 就变成 `succeeded`？**
A：`deliver` 成功时，如果发起方是 `human`，系统直接把任务置为 `succeeded`，因为没有"人类 agent"来发 `accept`。由 agent 发起的子任务则先进入 `delivered`，等待发起方 `accept` 或 `reject`。

**Q：任务能委派给同级或上级吗？**
A：不能。只能委派给**直接下级**，否则 `action_result` 返回 `not_direct_subordinate`，且不会创建子任务。

**Q：`received()` 为什么是空的？**
A：只有订阅了匹配频道的 agent 才会收到消息。检查角色的 `subscribe` 表达式与发布用的 channel 是否匹配（`*` 一段、`**` 零到多段）。

**Q：有没有 CLI 或 `python -m platoon`？**
A：目前没有。`pyproject.toml` 未定义命令行入口，也没有 `__main__`。请通过 Python API 或 e2e 测试夹具驱动。

**Q：`replay()` / `load_recording()` 能用吗？**
A：不能，当前抛 `NotImplementedError`。录制与回放整条链路尚未实现。

---

## 13. 相关文档

- [`README.md`](../README.md)：项目简介与开发方式
- [`FEATURES.md`](../FEATURES.md)：全部功能点与范围（MVP / V2 / 后续）
- [`docs/VISION.md`](VISION.md)：问题、洞察、目标用户、路线图、已定决策
- [`docs/DESIGN.md`](DESIGN.md)：内部设计、任务状态机、调度、监督
- [`tests/e2e/README.md`](../tests/e2e/README.md)：e2e 测试边界与规则
- [`AGENTS.md`](../AGENTS.md)：开发方法论与协作约定
- [`docs/coordinator/README.md`](coordinator/README.md)：多节点并行开发时的协调手册
