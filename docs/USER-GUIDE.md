# Platoon 用户指南

本指南面向第一次使用 Platoon 的开发者，说明如何安装、启动、下发任务、定义组织，以及当前版本实际能做什么、还不能做什么。只想先跑起来，直接看[5 分钟快速上手](QUICKSTART.md)；想按步骤学习，看[新手教程](tutorial/README.md)。

> 重要：本文只描述**当前代码的真实行为**。MVP 的 51 个功能点已全部实现并有测试覆盖，其中 CLI 的 11 个功能点（F-CLI-001 ～ F-CLI-011）把校验、运行、查询、人工操作、录制与回放、错误码目录与远程审批固定为稳定命令契约；阶段二补齐了 CLI 回放、回放一致性校验和运行期错误恢复；阶段三补上回放对比（`platoon compare`）；阶段四补上发布脚本、示例回放与用户视角验收；1.0 统一版本与发布元数据，提供一键安装、安装后 smoke、CHANGELOG、release notes、版本一致性检查、sdist/wheel 构建、干净环境安装验证与一键端到端验收；W18 发布后迭代补充 HTTP / webhook 渠道、预算用量明细与真实干净环境安装证据。流程见[发布工程](RELEASE.md)。真实模型适配器、Zenoh 通信层等面向完整产品的能力列在[第 10 节](#10-当前能力边界)。

---

## 1. 这是什么

Platoon 把 L4 智驾中间件的工程方法（发布订阅、任务状态机、心跳与监督、录制回放、资源调度）引入多 agent 协作：你写一份**组织声明**（角色、汇报线、权限、预算），启动一个组织，再向组织下发目标。

- 概念与决策：[`docs/VISION.md`](VISION.md)
- 对外功能点（稳定 ID）：[`FEATURES.md`](../FEATURES.md)
- 内部设计：[`docs/DESIGN.md`](DESIGN.md)
- 开发方法论：[`AGENTS.md`](../AGENTS.md)

**当前提供命令行入口 `platoon`。** `pyproject.toml` 定义了 `[project.scripts]`，`platoon run <org.yaml>` 会启动组织并进入交互式 shell，也可以直接用 `--submit` 下发任务、查询状态。Python API（`platoon.api`）仍然可用，e2e 测试也继续通过它驱动。

---

## 2. 环境要求

| 项 | 要求 |
| --- | --- |
| Python | `>= 3.11`（`pyproject.toml` 的 `requires-python`） |
| 运行时依赖 | `pyyaml>=6` |
| 开发依赖 | `pytest>=8`、`ruff>=0.6`、`mypy>=1.10`、`types-PyYAML`、`pre-commit>=3` |
| 操作系统 | 任意装有 Python 的环境；使用工作区能力时需要 `git` |

如果系统里 `python` 命令不存在，改用 `python3`，或先建虚拟环境：

```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

---

## 3. 安装

在仓库根目录执行一键安装：

```bash
./install.sh
source .venv/bin/activate
```

脚本会创建 `.venv`、用 pip 安装、验证控制台与模块入口，并跑一次安装后 smoke：
`init → turn → task → replay`。需要开发依赖时：

```bash
./install.sh --dev
pre-commit install        # 可选：提交前自动跑 lint、类型检查、可追溯性检查
```

`--dev` 对仓库做可编辑安装，让 `src/platoon` 的改动立即生效，并安装测试与 lint 工具。也可以手动
执行 `pip install -e ".[dev]"`。

如果系统缺少 `python3-venv`（Debian/Ubuntu 最小系统常见），`./install.sh` 会在创建目录前直接退出，
并给出当前发行版可执行的安装命令（例如 `sudo apt update && sudo apt install python3.12-venv`），
不会继续落入误导性的网络 / pip 报错；装好系统包后重试即可。

验证安装：

```bash
python -c "import platoon; print(platoon.__version__)"
# 1.2.1
```

---

## 4. 30 秒验证

跑测试是当前最直接确认环境是否正常的方式：

```bash
pytest                                   # 本地：绿灯代表当前实现满足全部契约
PLATOON_PENDING=xfail pytest             # 与 CI 一致：将来新增的未实现用例记为 xfail
python tools/check_trace.py              # 可追溯性：每个 [MVP] 功能点是否都有测试引用
```

在当前分支上的预期结果（与本指南编写时一致）：

```text
984 passed, 6 skipped                   # 不设置 PLATOON_PENDING
984 passed, 6 skipped                   # PLATOON_PENDING=xfail
984 passed, 6 skipped                   # 不设置 PLATOON_PENDING
984 passed, 6 skipped                   # PLATOON_PENDING=xfail
984 passed, 6 skipped                   # 不设置 PLATOON_PENDING
984 passed, 6 skipped                   # PLATOON_PENDING=xfail
功能点 89 个，其中 MVP 51 个；已有测试覆盖的 MVP：51/51
```

> 所有 MVP 功能点均已实现，当前没有 xfailed 用例。`PLATOON_PENDING=xfail` 仍保留：将来新增功能、先写失败用例时，它会把 `NotImplementedError` 记为 xfail，其它失败照常让流水线变红。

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
    capabilities: ["review"]   # 可选：能力标签，用于按能力找人（F-COLLAB-002）

knowledge:
  policy/code-style:
    owner: pm
    value: "PEP 8"

supervision:
  heartbeat_timeout_s: 0.5
  max_rejections: 2
  max_violations: 2
  max_invalid_outputs: 2

rate_limit:                 # 可选：60 秒内最多 60 次变更请求
  max_requests: 60
  window_s: 60

lifecycle:                  # 可选：空闲休眠（F-LIFE-002）
  idle_timeout_s: 30        # 非负有限数，默认 0 表示任务结束立即回到待命

engine:                     # 可选：非 scripted 角色的决策交给外部执行引擎
  type: agent-runtime
  url: http://127.0.0.1:7419
  provider: openai
  token_env: AGENT_RUNTIME_TOKEN
  workspace: /path/to/agent-workspace
  trace_dir: /var/log/tracekit/agent-runtime
  timeout_s: 120

models:                     # 可选：具名模型档位（F-AGENT-002）
  strong: gpt-5             # 角色 model 写 strong 时用 gpt-5
  cheap: gpt-5-mini         # 换档只改这里一行，所有引用该档位的角色一起换
```

### 5.2 字段说明

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `org` | 是 | 组织名，非空字符串 |
| `roles` | 是 | 角色映射，不能为空 |
| `roles.<name>.reports_to` | 是 | 上级角色名，或 `null`（直接向人类汇报）；必须指向已定义角色 |
| `roles.<name>.budget` | 是 | 非负整数 |
| `roles.<name>.model` | 是 | 非空字符串。`scripted` 由传入的脚本模型驱动；声明了 `engine` 时，其它值经外部执行引擎产生决策，也可写成 `provider/model` 覆盖引擎默认 provider；既无 `engine` 又未向 `launch()` 传入 `LLMProvider` 时抛 `model_unavailable`。也可写顶层 `models` 里声明的档位名（F-AGENT-002） |
| `roles.<name>.subscribe` | 否 | 频道 key 表达式列表，默认 `[]` |
| `roles.<name>.tools` | 否 | 工具名列表，默认 `[]`；只接受 `read_file` / `write_file` / `run_tests` |
| `roles.<name>.duty` | 否 | 职责描述，字符串或 `null` |
| `roles.<name>.capabilities` | 否 | 能力标签列表，默认 `[]`；每个标签必须是非空字符串且不重复，否则 `invalid_org_spec`（指出 `roles.<name>.capabilities`）。按能力发起协作请求时只匹配声明了对应标签的其他角色（F-COLLAB-002） |
| `members` | 否 | 人类成员映射；每项含 `role`（`owner` / `admin` / `member`）与可选的 `display_name`；省略时补一个 `human` owner |
| `knowledge` | 否 | 共享知识映射，每项含 `owner`（必须是已定义角色）与 `value`（任意 YAML 值） |
| `supervision.heartbeat_timeout_s` | 否 | 心跳超时秒数，正数，默认 `0.5` |
| `supervision.max_rejections` | 否 | 打回上限，默认 `2` |
| `supervision.max_violations` | 否 | 违规上限，默认 `2` |
| `supervision.max_invalid_outputs` | 否 | 无效模型输出上限，默认 `2` |
| `supervision.collab_timeout_s` | 否 | 平级协作请求超时秒数，有限正数，默认 `30.0`；`0`、负数、布尔、非数值或 `nan` / `inf` 按 `invalid_org_spec` 拒绝；超时未答复视为拒绝（F-COLLAB-001） |
| `rate_limit.max_requests` | 否 | 每个窗口内允许的变更请求数，非负整数；`0` 或省略表示不限制 |
| `rate_limit.window_s` | 否 | 限流窗口秒数，正数，默认 `60` |
| `lifecycle.idle_timeout_s` | 否 | 空闲休眠秒数，非负有限数，默认 `0`（任务结束立即回到 `standby`）。正数时 agent 完成最后一个任务后保持 `active` 至多该秒数，到期回到 `standby` 并记录一条 `agent_slept` 监督事件；待命期间不调用模型、不消耗预算，新任务到达会自动激活 |
| `roles.<name>.idle_timeout_s` | 否 | 单角色覆盖全局空闲休眠秒数，非负有限数；省略时沿用 `lifecycle.idle_timeout_s`。`platoon validate --json` 的 `lifecycle.idle_timeout_s` 与 `lifecycle.effective_idle_timeout_s` 分别报告全局值与各角色生效值 |
| `workspace.repo` | 否 | 工作区仓库路径；相对路径按声明文件所在目录解析，支持 `~` |
| `workspace.test` | 否 | 测试命令字符串 |
| `engine.type` | 否 | 执行引擎类型，当前只支持 `agent-runtime`，默认 `agent-runtime` |
| `engine.url` | 否 | 引擎 HTTP 地址，默认 `http://127.0.0.1:7419` |
| `engine.provider` | 否 | 引擎侧模型提供方，默认 `openai` |
| `engine.token_env` | 否 | 存放 Bearer 凭据的环境变量名，默认 `AGENT_RUNTIME_TOKEN` |
| `engine.workspace` | 否 | 引擎执行工作目录；相对路径按声明文件所在目录解析，省略时用录制目录下的 `agent-runtime/` |
| `engine.trace_dir` | 否 | 引擎写出的 tracekit NDJSON 目录；省略时录制中的引擎 trace 为空 |
| `engine.timeout_s` | 否 | 单次引擎调用超时秒数，正数，默认 `120` |
| `models.<档位名>` | 否 | 具名模型档位（F-AGENT-002）：档位名 -> 模型名，两者都是非空字符串。角色 `model` 写档位名时使用档位指向的模型；换档只改这里一行。档位名不能是保留字 `scripted` |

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
- `members` 为空映射、成员名与角色名冲突、角色不是 `owner` / `admin` / `member`，或没有任何 owner；
- `knowledge.<key>.owner` 不是已定义角色；
- `workspace.repo` 不是目录、不是已有至少一个提交的 git 仓库；
- `engine` 不是映射、`type` 不是 `agent-runtime`、`url` 不是 http(s) 地址、`provider` /
  `token_env` 为空，或 `timeout_s` 不是正数；
- `models` 不是映射、档位名为空或等于保留字 `scripted`、档位对应的模型名为空；
- 声明了 `engine` 但引擎不可达、凭据环境变量缺失或无效：启动以 `model_unavailable` 失败，
  原因中给出引擎与失败细节，不会回退到其它模型。

---

## 6. 用 Python API 启动组织

公开入口在 [`src/platoon/api.py`](../src/platoon/api.py)。`launch()`、`replay()`、`load_recording()` 与
`compare()` 均已实现。

```python
from pathlib import Path
from platoon.api import launch

org = launch(
    Path("tests/e2e/fixtures/orgs/mvp.yaml"),
    model=my_scripted_model,  # 必填；scripted 角色从这里取回合
    llm=my_llm_provider,  # 非 scripted 角色用；没有非 scripted 角色时可省略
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
- 对每个非 `scripted` 的模型名调用一次 `llm.check(model)`；不可用或没有提供 `llm` 时抛
  `PlatoonError(code="model_unavailable")`，`reason` 里带模型名，且不会启动任何 agent。
- 为每个角色创建运行时（`AgentRunner`），订阅各自频道；声明了 `workspace` 时为每个 agent
  创建独立 git worktree；启动后台调度线程，所有 agent 初始为 `standby`。
- `record_dir` 必填：录制文件与工作副本放在该目录下；`org.export_recording(path)` 导出录制。

### 6.2 `OrgHandle` 方法可用性

`launch()` 返回一个 `Org`，实现 `tests/e2e/harness/harness.py` 里 `OrgHandle` 契约的一部分：

| 方法 | 当前状态 | 说明 |
| --- | --- | --- |
| `agents()` | 可用 | 返回 `{name: {role, reports_to, state, model, duty}}` |
| `tree()` | 可用 | 返回 `{name: "human", children: [...]}` 的汇报树，节点带 `state` |
| `submit(goal, acceptance, to, *, actor=None, priority=0, deadline=None)` | 可用 | 成员下发任务，返回 `task_id`；`to` 必须是已声明角色，否则 `unknown_agent`；`issuer` 记录实际成员；`priority` / `deadline` 为可选调度字段（F-BUDGET-003） |
| `task(task_id)` | 可用 | 返回任务快照（见 7.1） |
| `cancel(task_id, *, actor=None)` | 可用 | 递归取消任务及其未结束子任务；member 只能取消自己发起的任务 |
| `publish(channel, body, *, actor=None)` | 可用 | 成员向频道发布消息 |
| `received(agent)` | 可用 | 返回该 agent 收到过的 `[{channel, body}]` |
| `experiences(agent=None)` | 可用 | 返回经验库条目 `[{id, agent, task, kind, goal, acceptance, reason, summary}]`，按沉淀顺序排列；不传 agent 返回全部；未知 agent 抛 `unknown_agent`（F-EVO-001） |
| `evolutions(agent=None)` | 可用 | 返回进化提案 `[{id, agent, version, field, content, rationale, evidence, status}]`，按创建顺序排列；不传 agent 返回全部；未知 agent 抛 `unknown_agent`（F-EVO-002） |
| `kb_get(key)` | 可用 | 返回 `{value, version, owner}`；不存在抛 `kb_not_found` |
| `budget(agent=None)` | 可用 | 返回 `{used, limit}`；不传 agent 返回全组织合计；未知 agent 抛 `unknown_agent` |
| `usage(agent=None)` | 可用 | 预算与用量明细：`used/limit/remaining/model_calls/model_cost/spend/utilization` |
| `stop()` | 可用 | 幂等；取消所有未结束任务并把 agent 置为 `exited` |
| `supervisor()` | 可用 | 返回 `{state, reason, task, events}` |
| `takeover(task_id, decision, payload, *, actor=None)` | 可用 | 对 `awaiting_human` 任务执行 `continue` / `deliver` / `cancel` |
| `approvals()` | 可用 | 返回所有等待人工接管的任务快照（含 `reason` 审批原因摘要与 `actions` 可选决策），按任务创建顺序排列 |
| `violations(agent)` | 可用 | 返回违规次数 |
| `export_recording(path)` | 可用 | 在调度线程上取一致视图并导出 JSON 录制 |
| `tasks_snapshot()` | 额外 | 返回全部任务快照，CLI 的 `tasks` 命令使用 |

多成员组织额外提供：`members(actor=None)`、`members_page(actor=None, role=None, query=None, limit=None, offset=0)`、
`member(name, actor=None)`、`whoami(actor=None)`、`invitation(token)`、
`invite_member(name, role, actor=None, ttl_seconds=None)`、`accept_invitation(token, actor=None)`、
`revoke_invitation(token, actor=None)`、`remove_member(name, actor=None)`、
`set_member_role(name, role, actor=None)`、`invitations(actor=None, status=None)`、
`audit_log(actor=None, action=None, actor_filter=None, target=None, outcome=None, since=None, limit=None)`
与 `permission_matrix(actor=None)`。所有 `actor` 省略时使用第一个 owner（旧组织为 `human`）。

> 任务快照里的 `result` 在"带工作区"场景会包含可 `git apply` 的统一 diff（`change` 字段）。

`platoon.api.replay(path, model=...)` 同步返回一个已到达录制终点的 `Org`；`model` 只用于证明
回放没有调用模型。读取时会校验 `version`、三个必需列表、列表元素字段、任务状态词表以及人类操作的
动作与必需字段：版本缺失/不支持、`messages`/`task_events`/`model_calls` 缺失、消息字段缺失、
模型调用的 `observation`/`turn` 类型错误、人类操作未知或字段类型错误，都会在开始回放前以
`invalid_recording` 拒绝并指出位置；`human_actions` 缺失视为没有人类操作。人类操作的 `after_seq`
越过录制终点时立即以 `replay_diverged` 报告，不会等待超时；其它重放结果与录制分叉同样抛
`replay_diverged`。

`platoon.api.compare(path, spec=None, model=None)` 同步返回一份对比结果：用录制中的人类操作位置
重建运行，`spec` 是候选组织声明，`model` 是候选模型；两者省略时分别沿用录制中的声明与模型回合。
结果包含 `baseline` / `candidate`（任务终态、预算、模型调用次数）、`differences`、`changed` 与
`human_actions`。它不要求候选结果与录制一致，也不修改原录制；工作区/工具的外部副作用不重跑。

### 6.3 命令行（CLI）

安装后（`pip install -e .`）可以直接使用 `platoon`；未安装时也可以用 `python -m platoon`。
仓库根目录还提供发布脚本：`./scripts/launch.sh`（启动）、`./scripts/demo.sh`（跑 demo 并回放）、
`./scripts/clean.sh`（清理），详见[5 分钟快速上手](QUICKSTART.md)。

```bash
# 列出内置模板，或从“软件小队”模板生成组织声明后按需修改
platoon template --list
platoon template software-team --output org.yaml

# 校验组织声明（--json 输出机器可读摘要）
platoon validate org.yaml --json

# 启动组织并进入交互式 shell
platoon run org.yaml --script demo-turns.yaml --record-dir recordings

# 一条命令下发任务、等待结果并导出录制
platoon run org.yaml --script demo-turns.yaml \
  --submit "交付登录功能" --acceptance "可以登录" --to pm \
  --wait 5 --export run.json --json

# 不提供模型，直接确定性回放刚才的录制，并校验结果与录制一致
platoon replay run.json --json

# 只看回放后的某个任务
platoon replay run.json --task t1

# 同一份录制、原配置重跑，确认无差异
platoon compare run.json --json

# 换一份组织声明（例如把 pm 预算改小），对比结果变化
platoon compare run.json --org candidate.yaml --json

# 换一份回合脚本，模拟“换模型后再跑一次”
platoon compare run.json --script candidate-turns.yaml

# 启动 HTTP / webhook 渠道（默认只监听 127.0.0.1）
platoon serve org.yaml --script demo-turns.yaml --port 8080 --token "$PLATOON_API_TOKEN"

# 远程审批：查询运行中服务的待审批任务并执行接管
platoon approvals --url http://127.0.0.1:8080 --token "$PLATOON_API_TOKEN"
platoon takeover t2 continue "补上错误处理" --url http://127.0.0.1:8080 --token "$PLATOON_API_TOKEN"
platoon takeover t2 cancel --as bob --url http://127.0.0.1:8080 --token "$PLATOON_API_TOKEN"

# 交互式 shell 内查询用量明细
usage pm

# 组织成员与审计（不需要启动组织）
platoon members org.yaml --record-dir recordings --json
platoon invite org.yaml dave --role member --as alice --record-dir recordings --json
platoon accept org.yaml inv_xxx --record-dir recordings --json
platoon invitations org.yaml --status pending --record-dir recordings --json
platoon role org.yaml bob admin --as alice --record-dir recordings --json
platoon remove org.yaml carol --as bob --record-dir recordings --json
platoon audit org.yaml --as alice --action member.invite --outcome ok --limit 10 --json
platoon permissions org.yaml --json

# 查询稳定错误码目录（--category 过滤分类，--json 机器可读）
platoon errors
platoon errors --category member --json
```

> 成员角色、邀请/接受/撤销、改角色、越权错误码与审计查询的完整示例，见
> [6.4 组织角色与权限](#64-组织角色与权限成员--邀请--审计)。

- CLI 命令与输出对应 `FEATURES.md` 第 15 节的 F-CLI-001 ～ F-CLI-011；场景见
  [`specs/cli-scenarios.md`](specs/cli-scenarios.md)。
- `platoon --help` 按“组织与任务 / 录制与回放 / 渠道 / 远程审批 / 成员管理 / 契约”分组，并给出常用示例与退出码表；每个
  子命令的 `--help` 末尾也有可直接运行的示例。出错时 stderr 先给出稳定错误码与原因，再给出
  一行 `提示：...` 修复建议，例如非法声明会建议先运行 `platoon validate`。错误码的分类、退出码与
  HTTP 状态码可用 `platoon errors` 查询，完整表格见 [6.6](#66-错误码目录)。
- `template --list [--json]` 列出内置模板；`template <模板名> [--output PATH] [--force] [--json]`
  渲染可校验、可启动的组织声明（当前内置 `software-team`“软件小队”：`pm` / `dev` / `qa`，
  `dev` 与 `qa` 向 `pm` 汇报并带常用工具白名单）。不带 `--output` 时只把 YAML 写到 stdout；
  带 `--output` 时写入文件且不自动创建父目录，目标已存在默认拒绝并提示加 `--force` 覆盖；
  `--json` 输出稳定摘要 `template` / `org` / `roles` / `output` / `content`。缺少模板名、未知模板名
  或 `--list` 与模板名 / `--output` / `--force` 混用以退出码 `2` 拒绝并指向 `platoon template --help`；
  目标为目录、已有文件冲突或父目录不存在以退出码 `1` 的 `cli_error` + `提示：` 报告，不产生副作用。
- `--script`：给 `scripted` 角色预排回合的 YAML/JSON，格式是 `角色名: [回合, ...]`；不提供时所有角色保持 `wait`。
- `--submit` 需要配合 `--to`；参数错误会在启动组织之前失败，不会留下录制目录或工作副本。
- `--priority` 是任务优先级（整数，默认 `0`，数值越大越先执行）；`--deadline` 是 ISO 8601 截止时间（如
  `2026-12-22T08:00:00Z`），同优先级更早截止优先、无截止时间排最后、仍相同按 FIFO。交互式 shell 的
  `submit --to <role> [--acceptance <text>] [--priority <int>] [--deadline <ISO>] <goal>` 同样支持这两个选项；
  非法值在启动组织或调用前按 `invalid_request` / 参数错误拒绝，不会创建任务。
- `--wait` 是等待秒数（默认 5 秒），`--wait-state` 可重复指定要等待的状态。等待超时且任务正在
  `awaiting_human` 时，stderr 会输出 `approval_required` 提示，指出任务 ID、原因以及查看/接管命令，
  避免只看到一个裸 `timeout`。提示同时说明 `--submit --wait` 进程退出后不会保留任务状态；要继续
  接管，可进入交互式 shell 执行 `approvals` / `takeover`，或在组织由 `platoon serve` 托管时用顶层
  `platoon approvals` / `platoon takeover` 连接运行中的服务。
- `--json` 让结果以 JSON 输出，便于脚本消费；`--export` 在退出前导出录制。
- `replay` 不需要 `--script` 或模型对象：它按录制中的模型回合和人类操作位置（提交、取消、接管、
  发布、停止）重放，并自动比对消息、任务状态事件和人类操作位置；`--json` 同时输出
  `message_count` / `task_event_count` / `human_action_count` 便于核对覆盖率。输出中的
  `verified: true` 表示校验通过；不一致时以 `replay_diverged` 失败；录制结构、版本、必需列表、
  元素字段或人类操作非法时以 `invalid_recording` 失败。修复同一份录制后可直接重新回放，
  不需要重启或清理状态。
- `compare` 不要求候选运行与录制一致：省略 `--org` / `--script` 时沿用录制，输出通常为无差异；
  提供候选声明或脚本后，输出任务状态、打回次数、结果、失败原因、预算与模型调用次数差异。
  有差异仍以退出码 `0` 返回，便于脚本读取；录制非法才是 `invalid_recording`（退出码 2）。
- 交互式 shell 提供 `agents`、`tree`、`tasks`、`task <id>`、`submit`、`cancel`、`takeover`、
  `publish`、`received`、`experiences`、`evolutions`、`kb`、`budget`、`usage`、`supervisor`、`violations`、`approvals`、
  `export`、`recording`、`stop`；以及成员命令 `whoami`、`members`、`member`、`invite`、`invitations`、
  `accept`、`revoke`、`remove`、`role`、`permissions`、`audit` 和切换身份的 `su <member>`。
  `approvals` 直接列出等待人工接管的任务，在 `reason` 中给出连续打回次数与最近一次打回原因，
  并在输出末尾提示 `takeover <id> continue|deliver|cancel`；没有待审批任务时明确输出“没有等待人工审批的任务”。
  JSON 视图的每项还带 `actions`（`continue` / `deliver` / `cancel` 及是否需要 payload）；
  `run --as <member>` 可直接以指定成员进入 shell。
  输入 `help` 查看完整列表；从管道读取命令时同样可用。`stop`、`quit`、`exit` 或管道 EOF 都会先
  停止组织（未结束任务进入 `cancelled`，`failure_reason` 为 `org_stopped`），再写 `--export` 录制。
- `serve` 启动 HTTP 渠道：`POST /tasks`（或 `/webhook`）下发任务、`POST /api/redispatch`
  重派工作包、`GET /tasks/<id>` 查询任务、`GET /usage[?agent=...]` 查询用量、`GET /health`
  健康检查、`GET /approvals` 查询待审批任务、`POST /approvals/<id>/takeover` 执行人工接管、
  `GET /metrics` 查询监控指标（JSON 或 `?format=prometheus`）、`GET /dashboard` 打开浏览器监控页。`--port 0` 由系统分配端口，
  `--json` 会先输出一行 `{"event":"listening","url":...}`；设置 `--token` / `PLTN_API_TOKEN` /
  `PLATOON_API_TOKEN` 后除 `/health`、`/healthz` 与 `/version` 外都要求 Bearer 令牌。详见 8.2。
- `approvals` / `takeover` 是远程审批命令，直接连接运行中的 `platoon serve`，不需要进入交互式
  shell。`approvals [--url URL] [--token TOKEN] [--timeout SECONDS] [--json]` 列出等待人工接管的
  任务；不带 `--json` 时会输出任务 ID、状态、打回次数、原因摘要，以及 `continue` / `deliver` /
  `cancel` 三条可执行命令，并提示可用 `--as <成员>` 归因；`--json` 保持与服务端一致的原始字段。
  `takeover <id> <continue|deliver|cancel> [payload] [--as MEMBER]` 执行接管，`continue` /
  `deliver` 必须带 payload，`deliver` 的 payload 按 JSON 解析。`--as` 声明以哪个组织成员身份执行，
  服务端按该成员校验权限并写入审计；省略时使用默认 owner。服务地址默认取 `PLATOON_API_URL` 或
  `http://127.0.0.1:8080`，令牌默认取 `PLATOON_API_TOKEN`。服务端错误码原样输出并按目录映射
  退出码；连接失败为 `cli_error`（退出码 1）。

CLI 退出码是稳定契约：

| 退出码 | 含义 |
| --- | --- |
| `0` | 成功 |
| `1` | 本地/IO 错误（文件不存在、脚本读取失败等） |
| `2` | 契约错误（非法声明、模型不可用、录制非法、回放分叉等） |
| `3` | `--wait` 超时；仍会导出 `--export` 指定的录制 |
| `130` | 用户中断（`Ctrl-C`）；先导出录制、停止组织再退出 |

`compare` 的 `0` 表示“对比完成”，不表示“无差异”；是否有差异看输出中的 `changed`。

组织声明文件本身不存在或不可读时，`validate` / `run` / `serve` 与成员命令统一返回
`invalid_org_spec` 和退出码 `2`，`提示：` 会指向路径排查；`replay` / `compare` 的录制文件
不存在才是本地 IO 错误 `cli_error`（退出码 `1`），录制存在但结构损坏则是
`invalid_recording`（退出码 `2`）。

数值参数在 argparse 阶段校验：`--wait` 必须有限且非负，`--ttl` 必须有限且大于 0，`--limit`
必须是正整数，`--port` 必须在 `0-65535` 之间（`0` 表示自动分配）。非法值以退出码 `2` 失败，
不会启动组织、创建录制或留下后台线程。

非 `scripted` 角色需要模型服务：CLI 目前只内置脚本模型，接入真实模型请用 Python API 传入实现
`LLMProvider` 的对象。

### 6.4 组织角色与权限（成员 / 邀请 / 审计）

`roles` 是 **agent 岗位**（pm / dev / qa），`members` 是**人类成员**，两者互不冲突，但成员名不能
和角色名重名。省略 `members` 时，运行时会自动补一个名为 `human` 的 owner，旧组织声明、录制与既有
命令行为保持不变。

```yaml
org: docs-demo
roles:
  pm:
    reports_to: null
    budget: 1000
    model: scripted
members:
  alice:
    role: owner
    display_name: Alice
  bob:
    role: admin
  carol:
    role: member
```

组织至少要有一个 `owner`，成员角色只有 `owner` / `admin` / `member` 三种。

#### 权限矩阵

| 操作 | owner | admin | member |
| --- | --- | --- | --- |
| 查看组织 / 成员名册 | ✓ | ✓ | ✓ |
| 邀请成员、撤销邀请、移除非 owner | ✓ | ✓ | |
| 修改成员角色 | ✓ | | |
| 组织管理与删除、邀请 owner | ✓ | | |
| 读取审计日志 | ✓ | ✓ | |
| 提交 / 接管任务、发布频道、读写知识 | ✓ | ✓ | 提交 / 发布 / 读 |
| 取消任务 | 任意任务 | 任意任务 | 仅自己发起的 |

`platoon permissions` 输出机器可读矩阵；`own_only` 标出“只能操作自己资源”的动作：

```bash
$ platoon permissions org.yaml --record-dir recordings --json
{
  "roles": {
    "owner": ["audit.read", "channel.publish", "...", "task.submit", "task.takeover"],
    "admin": ["audit.read", "channel.publish", "...", "task.submit", "task.takeover"],
    "member": ["channel.publish", "kb.read", "member.list", "org.view", "task.submit"]
  },
  "own_only": ["task.cancel"]
}
```

#### 成员名册

```bash
$ platoon members org.yaml --record-dir recordings --json
{
  "alice": {"name": "alice", "role": "owner", "display_name": "Alice",
            "joined_at": "2026-12-13T08:00:00+00:00", "invited_by": null},
  "bob":   {"name": "bob", "role": "admin", "display_name": null,
            "joined_at": "2026-12-13T08:00:00+00:00", "invited_by": null},
  "carol": {"name": "carol", "role": "member", "display_name": null,
            "joined_at": "2026-12-13T08:00:00+00:00", "invited_by": null}
}
```

需要筛选或分页时，`members` 返回统一的分页信封；不带筛选/分页参数时保持上面的成员映射，
兼容既有脚本：

```bash
$ platoon members org.yaml --role member --limit 2 --offset 0 --json
{
  "items": [
    {"name": "carol", "role": "member", "...": "..."},
    {"name": "dave", "role": "member", "...": "..."}
  ],
  "total": 5,
  "limit": 2,
  "offset": 0,
  "next_offset": 2
}

$ platoon members org.yaml --query ali --json
{"items": [{"name": "alice", "...": "..."}], "total": 1,
 "limit": null, "offset": 0, "next_offset": null}
```

`--role owner|admin|member` 按角色筛选，`--query <text>` 同时匹配成员名与 `display_name`（不区分大小写），
`--limit` / `--offset` 控制分页；`next_offset` 为 `null` 表示已到末页。HTTP 渠道对应
`GET /members?role=&query=&limit=&offset=`。

成员与邀请持久化在 `<record-dir>/members.json` 快照，审计追加到
`<record-dir>/members.audit.jsonl`；下一次命令会重新加载。

#### 邀请 → 接受 → 改角色 → 移除

`invite` 生成不可猜测的 `inv_...` token，token 本身就是接受凭证，可用 `--ttl` 指定有效期秒数：

```bash
$ platoon invite org.yaml dave --role member --ttl 3600 --as bob \
    --record-dir recordings --json
{
  "token": "inv_sG13d63R5oKwkwfRM6SRlwIa",
  "name": "dave",
  "role": "member",
  "invited_by": "bob",
  "created_at": "2026-12-13T08:01:00+00:00",
  "expires_at": "2026-12-13T09:01:00+00:00",
  "status": "pending",
  "accepted_at": null,
  "revoked_by": null,
  "accept_path": "/invitations/inv_sG13d63R5oKwkwfRM6SRlwIa"
}

$ platoon invitations org.yaml --status pending --record-dir recordings --json
[{"token": "inv_sG13...", "name": "dave", "role": "member", "status": "pending", "...": "..."}]

$ platoon accept org.yaml inv_sG13d63R5oKwkwfRM6SRlwIa --record-dir recordings --json
{"name": "dave", "role": "member", "display_name": null,
 "joined_at": "2026-12-13T08:02:00+00:00", "invited_by": "bob"}

$ platoon role org.yaml dave admin --as alice --record-dir recordings --json
{"name": "dave", "role": "admin", "display_name": null,
 "joined_at": "2026-12-13T08:02:00+00:00", "invited_by": "bob"}

$ platoon remove org.yaml dave --as bob --record-dir recordings --json
{"name": "dave", "role": "admin", "display_name": null,
 "joined_at": "2026-12-13T08:02:00+00:00", "invited_by": "bob"}

$ platoon revoke org.yaml inv_... --as bob --record-dir recordings --json
{"token": "inv_...", "name": "erin", "status": "revoked", "revoked_by": "bob", "...": "..."}
```

admin 可以邀请/移除非 owner、撤销邀请，但不能修改角色或邀请 owner；member 对成员管理只能查看名册。
任何操作都不能移除或降级最后一个 owner。

#### 邀请接受页（HTTP）

`invite` 返回的 `accept_path` 可以直接拼到运行中的 HTTP 服务地址上，用浏览器完成“查看邀请 → 接受”。
`serve` 是前台阻塞进程；下面的浏览器/curl 步骤请在另一个终端执行，或把服务放到后台：

```bash
$ platoon serve org.yaml --record-dir recordings --port 8080
listening on http://127.0.0.1:8080（组织：demo）

# 浏览器打开（token 本身就是凭证，接受页无需 Bearer 令牌）
http://127.0.0.1:8080/invitations/inv_sG13d63R5oKwkwfRM6SRlwIa

# 也可以直接用 curl；Accept: application/json 返回机器可读结果
$ curl -H 'Accept: application/json' \
    http://127.0.0.1:8080/invitations/inv_sG13d63R5oKwkwfRM6SRlwIa
{"token": "inv_...", "name": "dave", "role": "member", "status": "pending", ...}

$ curl -X POST -H 'Accept: application/json' \
    http://127.0.0.1:8080/invitations/inv_sG13d63R5oKwkwfRM6SRlwIa/accept
{"name": "dave", "role": "member", "joined_at": "...", "invited_by": "bob"}
```

接受页支持四种状态：`pending` 显示“接受邀请”按钮；`accepted` / `expired` / `revoked` 显示原因和下一步建议。
表单提交成功返回 `303` 跳回接受页（浏览器看到“已接受”）；JSON 客户端直接返回成员对象。过期邀请
`POST` 返回 `410 invitation_expired`，已接受/已撤销返回 `409 invitation_not_pending`，未知 token 返回
`404 invitation_not_found`。页面响应带 `Cache-Control: no-store`，服务日志会把 URL 中的 token 脱敏为
`/invitations/<redacted>`。

> 邀请 token 等同于一次加入凭证：只通过可信渠道发送，不要贴到公开 issue 或聊天群。需要撤销时运行
> `platoon revoke org.yaml <token> --as <owner|admin>`，接受页会立即显示“已撤销”。

#### 成员流端到端验收

`scripts/members_e2e.py` 把上面的邀请、接受、改角色、审计、分页与过期/撤销串成一条可重复执行的
验收路径。脚本只通过真实 CLI 子进程和 HTTP 请求工作，默认从源码树运行并更新
[`docs/acceptance/p46-members-e2e.md`](../docs/acceptance/p46-members-e2e.md)：

```bash
python scripts/members_e2e.py --source                 # 源码树，约 3 秒
python scripts/members_e2e.py --install                # 临时 venv 执行 install.sh
python scripts/members_e2e.py --platoon .venv/bin/platoon
```

报告包含 8 个阶段、关键证据（`303` 接受、`member.role` 的 `from`/`to`、分页 `next_offset`、
`410`/`409`/`404` 状态映射）与复现命令；任意阶段失败时脚本退出 `1`，仍会落盘已完成/失败阶段。
`--json` 输出机器可读摘要，适合 CI 或发布检查单引用。

#### 越权与稳定错误码

越权命令以退出码 `2` 失败，stderr 是稳定的 `<code>: <reason>`，且不产生业务副作用：

```bash
$ platoon invite org.yaml eve --as carol --record-dir recordings --json; echo $?
permission_denied: 成员 carol（member）无权执行 member.invite
2

$ platoon role org.yaml alice member --as alice --record-dir recordings --json; echo $?
last_owner: 组织至少需要保留一个 owner
2
```

#### 审计日志

成员、邀请、任务与频道动作都会写入追加式审计日志，字段固定为
`seq` / `at` / `actor` / `action` / `target` / `outcome` / `detail`：

```bash
$ platoon audit org.yaml --as bob --record-dir recordings --json
[
  {"seq": 1, "at": "2026-12-13T08:01:00+00:00", "actor": "bob",
   "action": "member.invite", "target": "dave", "outcome": "ok",
   "detail": {"role": "member", "expires_at": "2026-12-13T09:01:00+00:00"}},
  {"seq": 2, "at": "2026-12-13T08:02:00+00:00", "actor": "dave",
   "action": "member.accept", "target": "dave", "outcome": "ok",
   "detail": {"role": "member", "invited_by": "bob"}},
  {"seq": 3, "at": "2026-12-13T08:02:00+00:00", "actor": "alice",
   "action": "member.role", "target": "dave", "outcome": "ok",
   "detail": {"from": "member", "to": "admin"}},
  {"seq": 4, "at": "2026-12-13T08:02:00+00:00", "actor": "carol",
   "action": "member.invite", "target": "eve", "outcome": "denied",
   "detail": {"role": "member", "owner": null}}
]

$ platoon audit org.yaml --as bob --action member.invite --outcome denied \
    --record-dir recordings --json
[{"seq": 4, "actor": "carol", "action": "member.invite", "target": "eve",
  "outcome": "denied", "...": "..."}]
```

过滤器：`--action` / `--actor` / `--target` / `--outcome ok|denied|rejected` / `--since <ISO>` /
`--limit N`（返回最近 N 条）。只有 owner / admin 能读审计，member 读取会得到 `permission_denied`。

角色变更单独查询：`--action member.role`。成功条目带 `detail.from` / `detail.to`；越权尝试是
`denied`，并记录 `detail.requested_role`；最后 owner 保护触发的是 `rejected`，同样记录尝试的
`from` / `to`，因此“谁在什么时候试图把谁改成什么角色”都能追溯：

```bash
$ platoon audit org.yaml --as alice --action member.role --json
[
  {"actor": "alice", "action": "member.role", "target": "dave", "outcome": "ok",
   "detail": {"from": "member", "to": "admin"}},
  {"actor": "bob", "action": "member.role", "target": "carol", "outcome": "denied",
   "detail": {"role": "admin", "owner": null, "requested_role": "owner"}},
  {"actor": "alice", "action": "member.role", "target": "alice", "outcome": "rejected",
   "detail": {"from": "owner", "to": "member"}}
]
```

#### 交互式 shell 与 Python API

`platoon run org.yaml --as alice` 以指定成员进入 shell；shell 支持 `whoami`、`members`、`member`、
`invite`、`invitations`、`accept`、`revoke`、`remove`、`role`、`permissions`、`audit` 与
`su <member>`。Python API 对应 6.2 中的 `members()` / `members_page()` / `invitation()` /
`invite_member()` / `accept_invitation()` / `set_member_role()` / `audit_log()` /
`permission_matrix()` 等。

功能点为 F-MEMBER-001 ～ F-MEMBER-005，CLI 旅程与验收证据见
[`acceptance/w81-org-roles.md`](acceptance/w81-org-roles.md)、
[`acceptance/p29-bench-docs.md`](acceptance/p29-bench-docs.md)。

### 6.5 CLI 错误提示与排查

CLI 的错误固定为两行：第一行 `<错误码>: <原因>`，第二行 `提示：<下一步动作>`。错误码是稳定契约，
提示文案可以随版本改进，脚本应匹配错误码而不是提示。`--json` 模式下 stdout 仍然只输出成功结果，
错误只写 stderr；退出码见 6.3，`3` 表示 `--wait` 超时、`130` 表示人工中断。

```bash
$ platoon run org.yaml --submit 目标
cli_error: --submit 需要同时提供 --to
提示：运行 `platoon --help` 或对应子命令的 `--help` 查看参数格式与示例。

$ platoon validate missing.yaml
invalid_org_spec: 无法读取组织声明：[Errno 2] No such file or directory: 'missing.yaml'
提示：检查组织声明路径是否存在，以及 YAML 缩进与必填字段；可先运行 `platoon validate <spec>` 预检。
```

动作层错误（agent 的委派、知识读写、工具调用）不会中断组织，而是以
`{"event": "action_result", "ok": false, "error": "<code>"}` 写入事件与录制；CLI 命令层错误则直接
打印错误码与提示。两类使用同一套错误码。

**组织、模型与录制**

| 错误码 | 常见触发 | 提示要点 |
| --- | --- | --- |
| `invalid_org_spec` | 声明缺字段、角色引用非法、文件读不到 | 检查路径、YAML 缩进与必填字段，先跑 `platoon validate <spec>` |
| `model_unavailable` | 非 scripted 模型没有 provider / 凭据，或运行期调用失败 | 改用 `scripted`，或配置模型后重试 |
| `invalid_recording` | 录制不是合法 JSON、缺字段或版本不支持 | 由当前版本重新 `--export` 录制 |
| `replay_diverged` | 回放结果或人类操作位置与录制不一致 | 用导出时的同版本与配置回放，改过声明/脚本就重新导出 |
| `file_not_found` | 工作区工具读取不存在的文件 | 检查路径，或先用 `--export` 生成文件 |
| `outside_workspace` | 工具路径越出 `workspace.repo` | 改用相对路径，避免 `..` 越界 |
| `workspace_not_configured` | 未配置 `workspace` 就调用工具 | 补上 `workspace.repo` 与 `workspace.test` |

**任务、动作与限流**

| 错误码 | 常见触发 | 提示要点 |
| --- | --- | --- |
| `unknown_agent` | `--to` 或录制里的角色未声明 | `platoon validate` 预检，或在 shell 用 `agents` 查看 |
| `unknown_task` | 查询/操作不存在的任务 ID | 在 shell 用 `tasks` 查看任务 ID |
| `not_direct_subordinate` | 委派给非直接下级（同级或上级） |
| `invalid_request` | `submit` / `delegate` / HTTP / CLI 的 `priority` 不是整数（含布尔、浮点、字符串）或 `deadline` 不是合法 ISO 8601 时间字符串 | 检查角色 `reports_to` 层级 |
| `kb_not_found` | 读取不存在的共享知识键 | 确认声明里的 `knowledge` 键名，再用 `kb <key>` |
| `kb_not_owner` | 非 owner 写入共享知识 | 由 owner 更新，或换用 owner 身份 |
| `tool_not_allowed` | agent 调用了不在 `tools` 白名单的工具 | 把工具加入声明后重启组织 |
| `invalid_state` | 对当前状态不允许的操作（如非法 `takeover`） | 用 `task <id>` 查看状态后重试 |
| `task_already_ended` | 取消/接管已进入终态的任务 | 需要继续时重新提交任务 |
| `rate_limited` | 超过组织声明的 `rate_limit` | 降低频率，或调大 `max_requests` / `window_s` 后重启 |

**成员、邀请与审计**

| 错误码 | 常见触发 | 提示要点 |
| --- | --- | --- |
| `permission_denied` | member 执行邀请、改角色、读审计等受限操作 | 换 owner/admin，或用 `platoon permissions` 查看矩阵 |
| `member_not_found` | 操作未声明的成员 | 用 `platoon members <spec>` 查看成员名 |
| `member_exists` | 邀请的成员已存在 | 用 `platoon role` 调整，或先 `remove` 再邀请 |
| `invalid_member` | 成员名非法，或声明里没有 owner | 修正成员名并至少保留一个 owner |
| `invalid_role` | 角色不是 owner/admin/member | 用 `platoon permissions` 查看允许值 |
| `last_owner` | 移除或降级唯一 owner | 先把其他成员提升为 owner |
| `invitation_not_found` | token 不存在 | 用 `platoon invitations` 查看有效 token |
| `invitation_exists` | 同一成员已有待接受邀请 | 查看 `--status pending`，或先 `revoke` |
| `invitation_not_pending` | 邀请已接受/撤销/过期 | 接受页会显示原因；需要时重新 `platoon invite` |
| `invitation_expired` | 超过 `--ttl` | 接受页显示“已过期”；重新 `platoon invite` 生成新 token |
| `invalid_membership` | `record_dir/members.json` 或 `members.audit.jsonl` 损坏/字段非法 | 检查对应文件，必要时按组织声明重建 |

**HTTP 渠道与本地错误**

| 错误码 | 常见触发 | 提示要点 |
| --- | --- | --- |
| `invalid_request` | HTTP 请求体不是合法 JSON / 字段类型错误；超过 1 MiB 时为 413 | 对照用户指南 8.2 的请求格式，或缩小请求体 |
| `unauthorized` | `serve --token` 下缺少或错误的 Bearer 令牌 | 带上 `Authorization: Bearer <token>` |
| `not_found` | HTTP 路由不存在 | 检查路径，`GET /health` 可确认服务在运行 |
| `method_not_allowed` | 路径存在但 HTTP 方法不对（如 `GET /tasks`） | 按响应 `Allow` 头改用 GET 或 POST |
| `internal_error` | 服务端未捕获异常 | 查看服务日志定位；响应不会泄露 traceback |
| `timeout` | `--wait` 时间内未到目标状态 | 增大 `--wait`，或用 `--wait-state` 选择更早状态 |
| `interrupted` | `Ctrl-C` | 已安全停止，重新运行即可 |
| `cli_error` | 参数缺失、数值非法、脚本 YAML 错误、文件/网络失败、未知 shell 命令 | 按提示修正参数或路径；网络失败检查 `--host` / `--port` |

**参数、文件与网络失败的常见提示**

| 场景 | 输出要点 |
| --- | --- |
| 缺少位置参数 | `参数错误：the following arguments are required: ...` + 对应子命令 `--help` |
| `--wait inf` / `nan` / 负数 | `参数错误：... 必须是有限数字 / 非负秒数`，不会启动组织 |
| `--ttl 0` / 负数 / `nan` / `inf` / `1e18` | `参数错误：... 必须是大于 0 的秒数`；极端有限值提示“有效期过长”，不再 traceback 或落到 HTTP 的 `invalid_request` |
| `--limit 0` / 负数 / `1e309` | `参数错误：... 必须是正整数 / 必须是整数` |
| `--since` 非 ISO 时间 | `参数错误：... 必须是 ISO 8601 时间` + `platoon audit --help` |
| `serve --port 70000` | `参数错误：端口必须在 0-65535 之间（0 表示自动分配）` |
| `serve` 端口被占用 | `cli_error: ... Address already in use` + 建议换 `--port` 或 `--port 0` |
| `serve --host` 无法解析 | `cli_error: ... Name or service not known` + 建议检查 `--host`，默认 `127.0.0.1` |
| `--script` YAML 语法错误 | `脚本 YAML 解析失败（第 X 行第 Y 列）：<problem>` + 检查缩进/冒号/括号 |
| `recording` / `--script` / `--export` 路径是目录 | `Is a directory` + 按命令提示录制、脚本或导出文件示例 |
| `--record-dir` 指向普通文件 | `File exists` + 提示换目录或移走同名文件 |
| `--record-dir` 的上级不是目录 | `Not a directory` + 提示检查 `--record-dir` / `--script` / `--export` 的上级路径 |

`serve` 创建服务时任何异常都会先停止已启动的组织，再输出一行错误与建议；不会留下后台线程或未清理的运行时。

维护约定：新增错误码时必须同时在 `src/platoon/error_hints.py` 的 `_ERROR_HINTS` 中给出可执行建议；
CLI 与 HTTP 渠道共用这份映射，`tests/cli/test_cli_error_hints.py` 会检查所有契约错误码都有提示，
并覆盖每个错误码的触发路径；
`tests/cli/test_cli_error_journey.py` 从用户视角覆盖缺参数、非法数值、文件/脚本与网络失败。

### 6.6 错误码目录

`platoon errors` 用一张稳定的目录回答“这个错误码该返回几号退出码、HTTP 渠道用什么状态码”：

```bash
$ platoon errors                 # 人类可读目录，按分类分组
$ platoon errors --category member
$ platoon errors --json          # 机器可读：{"version", "total", "errors": [...]}
```

`--json` 的每一项固定包含 `code` / `category` / `exit_code` / `http_status` / `scope` / `summary`
六个字段；`http_status` 为 `null` 表示该错误码不经过 HTTP 渠道，`scope` 为 `cli` 表示 CLI 进程自身
产生的稳定输出（超时、中断、本地错误），其余为库抛出的契约错误码。未知分类按参数错误处理，退出码为
`2`，提示指向 `platoon errors --help`。

| 错误码 | 分类 | 退出码 | HTTP 状态 |
| --- | --- | --- | --- |
| `invalid_org_spec` | `spec` | 2 | - |
| `model_unavailable` | `model` | 2 | - |
| `invalid_state` | `task` | 2 | - |
| `no_capable_agent` | `task` | 2 | - |
| `not_direct_subordinate` | `task` | 2 | - |
| `rate_limited` | `task` | 2 | 429 |
| `task_already_ended` | `task` | 2 | - |
| `unknown_agent` | `task` | 2 | 400 |
| `unknown_task` | `task` | 2 | 404 |
| `kb_not_found` | `knowledge` | 2 | - |
| `kb_not_owner` | `knowledge` | 2 | - |
| `kb_version_conflict` | `knowledge` | 2 | - |
| `file_not_found` | `tool` | 1 | - |
| `outside_workspace` | `tool` | 2 | - |
| `tool_not_allowed` | `tool` | 2 | - |
| `workspace_not_configured` | `tool` | 2 | - |
| `invalid_recording` | `recording` | 2 | - |
| `replay_diverged` | `recording` | 2 | - |
| `internal_error` | `channel` | 2 | 500 |
| `invalid_request` | `channel` | 2 | 400 |
| `method_not_allowed` | `channel` | 2 | 405 |
| `not_found` | `channel` | 2 | 404 |
| `unauthorized` | `channel` | 2 | 401 |
| `invalid_member` | `member` | 2 | 400 |
| `invalid_membership` | `member` | 2 | 400 |
| `invalid_role` | `member` | 2 | 400 |
| `invitation_exists` | `member` | 2 | 409 |
| `invitation_expired` | `member` | 2 | 410 |
| `invitation_not_found` | `member` | 2 | 404 |
| `invitation_not_pending` | `member` | 2 | 409 |
| `last_owner` | `member` | 2 | 409 |
| `member_exists` | `member` | 2 | 409 |
| `member_not_found` | `member` | 2 | 404 |
| `permission_denied` | `member` | 2 | 403 |
| `cli_error` | `cli` | 1 | - |
| `interrupted` | `cli` | 130 | - |
| `timeout` | `cli` | 3 | - |

分类含义：`spec` 组织声明、`model` 模型、`task` 任务与限流、`knowledge` 共享知识、`tool` 工具与工作区、
`recording` 录制与回放、`channel` HTTP 渠道、`member` 成员/邀请/审计、`cli` CLI 进程自身。
触发场景与修复建议见 6.5；动作层错误码出现在 `action_result.error` 与录制里，命令层错误码出现在 stderr。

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
  "priority": 0,
  "deadline": null,
  "progress": ["完成 30%"],
  "result": {"artifact": "login.py"},
  "failure_reason": null,
  "rejections": 0,
  "children": ["t2"]
}
```

`priority` 是任务优先级（整数，默认 `0`，数值越大越先执行）；`deadline` 是创建时传入的 ISO 8601
字符串或 `null`（默认 `null`），快照保留原始字符串，排序时按真实时间比较并正确处理时区偏移。
同一 agent 同时排队多个任务时，按 `priority` 降序、`deadline` 升序（无截止时间排最后）、创建顺序 FIFO
调度。`org.submit()`、`delegate` 回合、HTTP `/tasks` / `/webhook` 与 CLI `run --submit` / shell `submit`
均支持这两个可选字段；非整数或布尔 `priority`、非字符串或不可解析的 `deadline` 按 `invalid_request`
拒绝且不创建任务。

### 7.2 状态

| 状态 | 含义 |
| --- | --- |
| `accepted` | 已接受、尚未开始 |
| `running` | 执行中 |
| `delivered` | 已交付，等待发起方 agent 验收（人类/成员发起的任务不会停在这里） |
| `succeeded` | 验收通过 / 人类任务直接成功 |
| `failed` | 失败（`failure_reason` 说明原因） |
| `cancelled` | 已取消 |
| `degraded` / `awaiting_human` | 打回超限后的瞬时状态 / 等待人工接管 |

终态为 `succeeded` / `failed` / `cancelled`。

**当前允许的状态转换**（定义在 [`src/platoon/task.py`](../src/platoon/task.py)）：

```text
accepted  -> running
running   -> delivered / succeeded / failed
delivered -> running / succeeded / degraded
degraded  -> awaiting_human
awaiting_human -> running / succeeded
```

`degraded` 与 `awaiting_human` 在同一个处理步骤内完成，外部查询只会看到 `awaiting_human`。
`cancelled` 由取消逻辑直接设置。其它转换会触发内部错误 `InvalidTransition`。

### 7.3 Agent 可执行的动作

Agent 的回合来自模型。当前可执行的动作：

| 动作 | 参数 | 效果 |
| --- | --- | --- |
| `delegate` | `to, goal, acceptance, priority?, deadline?` | 向**直接下级**创建子任务；越级返回 `not_direct_subordinate`；非法调度字段返回 `invalid_request` 且不创建子任务 |
| `report` | `progress` | 追加一条进度 |
| `deliver` | `status=success` + `artifact` 等，或 `status=failure` + `reason` | 成功则置 `delivered`（发起方是 human 或组织成员时直接 `succeeded`）；失败置 `failed`；有工作区时结果带 `change` |
| `reject` | `reason` | 发起方打回已交付的任务，任务回到 `running`；超过上限转 `awaiting_human` |
| `accept` | 无 | 发起方验收，置 `succeeded` |
| `read_kb` | `key` | 读取共享知识并记录读取历史 |
| `write_kb` | `key, value, base_version?` | owner 写入，版本号 +1；非 owner 返回 `kb_not_owner`；带过期 `base_version` 返回 `kb_version_conflict` 与 `detail.current_version` |
| `call_tool` | `tool, args` | 调用被授权的 `read_file` / `write_file` / `run_tests` |
| `publish` | `channel, body` | 发布频道消息，不触发其他 agent 轮次 |
| `collab_request` | `to, ask` 或 `capability, ask` | 向组织内任一其他 agent 或按能力发起不转移责任的平级协作请求（F-COLLAB-001 / F-COLLAB-002）；成功不建子任务、不改执行方，请求进入发起任务快照的 `collaborations` 追溯列表。指定 `to` 时：`to` 是自己返回 `invalid_request`、未知角色返回 `unknown_agent`；按能力时：`to` 与 `capability` 互斥，系统按空闲程度（未结束的 `accepted`/`running` 任务更少优先，数量相同时待命优先）、历史表现（成功数多、累计打回少、失败数少）与角色名升序选出候选，返回 `{"request", "capability", "candidates"}` 并只通知第一候选；`capability` 为空或非字符串、非法 `ask` 返回 `invalid_request`，没有可用候选返回 `no_capable_agent` |
| `collab_respond` | `decision, response?` | 答复触发本轮的 `collab_requested`：`accept` 写 `accepted`，`reject` 写 `rejected`/`reason=declined`；没有待答复请求、已答复或已超时返回 `invalid_state`，非法参数返回 `invalid_request` |
| `propose_evolution` | `field, content, evidence, rationale?` | 基于自己经验库里的经验提出带版本号的自我改进提案（F-EVO-002）：`field` 为 `duty`（工作说明）或 `habit`（工具使用习惯），`evidence` 是自己的非空经验 ID 列表；只记录不生效，不改变职责/工具/汇报/预算，不消耗模型调用或预算；非法参数返回 `invalid_request`，没有未结束当前任务返回 `invalid_state` |
| `hang` | 无 | 停止存活信号，心跳超时后任务以 `assignee_lost` 失败 |
| `spend` | `amount` | 从本 agent 预算扣费；扣完即判定耗尽 |

`wait` 只是结束本轮，不产生 `action_result`。

> 人类侧不受此限制：`org.publish()` 可以直接发布消息，`org.cancel()` 可以直接取消任务。上面说的是 **agent 回合里的动作**。

### 7.4 错误码

动作被拒绝时，结果形如 `{"event": "action_result", "action": ..., "ok": false, "error": "<code>"}`。人类调用抛出的异常则带 `.code`。

| 错误码 | 何时出现 |
| --- | --- |
| `invalid_org_spec` | 组织声明非法 |
| `not_direct_subordinate` | 委派给非直接下级（同级或上级） |
| `invalid_request` | `submit` / `delegate` / HTTP / CLI 的 `priority` 不是整数（含布尔、浮点、字符串）或 `deadline` 不是合法 ISO 8601 时间字符串；或协作请求参数非法 |
| `no_capable_agent` | 按能力发起协作请求时，组织里没有声明该能力且当前可用的其他 agent |
| `kb_not_found` | 读取不存在的共享知识 |
| `kb_not_owner` | 非 owner 写入共享知识 |
| `task_already_ended` | 取消已进入终态的任务 |
| `unknown_agent` | 向未声明角色下发任务 |
| `unknown_task` | 查询/操作不存在的任务 |
| `model_unavailable` | 非 scripted 模型不可用、没有提供 `llm`，或运行期模型调用失败 |
| `tool_not_allowed` | agent 调用了未授权的工具 |
| `outside_workspace` | 工具路径越出该 agent 的工作副本 |
| `invalid_recording` | 录制不是合法 JSON、缺少 `version`、版本不支持、缺少必需列表或元素字段/人类操作非法 |
| `replay_diverged` | 回放结果与录制不一致（任务状态或人类操作位置分叉）；`compare` 的候选运行超时或异常也用它报告 |
| `rate_limited` | `submit` / `cancel` / `takeover` / `publish` 超过组织声明的 `rate_limit` 阈值，请求未生效 |

平级协作请求（F-COLLAB-001）里，未知目标返回 `unknown_agent`；请求自己、空白或非字符串 `ask`、
非法 `decision` 或非字符串 `response` 返回 `invalid_request`；没有未结束当前任务、当前轮次没有
待答复请求、请求已答复或已超时返回 `invalid_state`。被拒绝的动作不创建请求、不改变已有请求状态。

按能力找人（F-COLLAB-002）里，`to` 与 `capability` 同时给出、两者都未给出、`capability` 为空或
非字符串、非法 `ask` 返回 `invalid_request`；没有声明该能力且当前可用（非 `suspended` /
`exited`、未失联）的其他 agent 时返回 `no_capable_agent`。候选排除发起方自己，按当前
`accepted`/`running` 任务数升序、待命优先于激活、成功任务数降序、累计打回次数升序、失败任务数
升序、角色名升序排序；请求快照字段与 F-COLLAB-001 相同，`to` 为选中候选。角色声明的
`capabilities` 会写入录制，缺少该字段的旧录制按空能力兼容。
自我改进提案（F-EVO-002）里，非法 `field`、空白或非字符串 `content`、空/重复/不存在/引用他人
经验的 `evidence`、非法 `rationale` 或缺少必需参数返回 `invalid_request`；没有未结束的当前任务
返回 `invalid_state`。被拒绝的动作不生成提案、不消耗提案 ID 或版本号，也不影响同回合后续动作。

CLI 命令层错误、对应的 `提示：...` 与排查建议见 [6.5 CLI 错误提示与排查](#65-cli-错误提示与排查)；
每个错误码的分类、退出码与 HTTP 状态码见 [6.6 错误码目录](#66-错误码目录)。

### 7.5 失败原因常量

契约里定义的失败原因都会真正写入：

- `budget_exhausted`：`spend` 或模型调用把某 agent 的预算扣到 `used >= limit` 后，该 agent 名下处于 `accepted` / `running` 的任务失败；若发起方不是人类，会收到 `task_failed` 通知。此后不再为它取回合。
- `assignee_lost`：agent 执行 `hang` 后不再刷新存活信号，超过 `heartbeat_timeout_s` 判定失联。
- `agent_suspended`：违规次数超过 `max_violations` 后 agent 被暂停，进行中的任务失败。
- `invalid_output`：非 scripted 模型连续给出无效输出，超过 `max_invalid_outputs`。
- `model_unavailable`：启动检查通过后模型调用失败；当前任务失败并通知发起方，组织继续运行。
- `agent_crashed`：agent 单轮执行抛出未处理异常；当前任务失败并通知发起方，随后重启该 agent，
  组织继续运行。
- `org_stopped`：`stop()` 取消未结束任务时带上它。

---

## 8. 频道与共享知识

### 8.1 频道订阅（已实现）

频道按 `/` 分段，支持通配符：

- `*` 匹配**一段**；
- `**` 匹配**零到多段**。

例如 `org/eng/**` 能收到 `org/eng`、`org/eng/dev`、`org/eng/dev/login`。实现见 [`src/platoon/bus.py`](../src/platoon/bus.py)。

```python
org.publish("org/eng/dev/login", {"msg": "开始实现登录"})
print(org.received("dev"))  # [{"channel": "org/eng/dev/login", "body": {"msg": "..."}}]
```

- 同一 agent 对同一频道重复订阅只投递一次。
- 消息按订阅注册顺序投递。
- 当前是进程内实现，VISION 规划的 Zenoh 通信层尚未替换。

### 8.2 HTTP / webhook 渠道（已实现）

W18 新增一个标准库实现的线程化 HTTP 服务，用来把外部系统（CI、聊天机器人、工单系统）接到组织上：

```bash
PLATOON_API_TOKEN=secret platoon serve org.yaml --script turns.yaml --port 8080
```

| 请求 | 说明 |
| --- | --- |
| `GET /health` | 健康检查，返回版本、组织名与角色列表；无需鉴权 |
| `GET /healthz` | I2 标准 liveness，返回 `{ok,status,uptime,version}`；无需鉴权 |
| `GET /version` | I2 统一版本端点，返回 `{"version": "..."}`；无需鉴权 |
| `POST /tasks` | 提交 `{"goal", "acceptance", "to", "priority"?, "deadline"?}`，返回 `202` 与任务快照；`priority` 为整数（默认 `0`），`deadline` 为 ISO 8601 字符串或 `null`，非法返回 `400 invalid_request` |
| `POST /webhook` | 与 `POST /tasks` 等价的 webhook 风格入口，同样支持可选 `priority` / `deadline` |
| `POST /api/redispatch` | I3/I4 重派入口：提交 `{"work_package", "reason"?, "service"?, "detail"?, "to"?}`，生成组织任务并返回 `202`（含 `ok`、`redispatched`、`task` 与任务快照）；`work_package` 必填且非空，省略 `to` 时交给组织根角色 |
| `GET /tasks/<id>` | 查询任务；未知任务返回 `404 unknown_task`。任务处于 `awaiting_human` 时额外返回 `approval`（`reason` 与 `actions`） |
| `GET /approvals` | 列出等待人工接管的任务：`{"org", "total", "approvals": [...]}`，每项带 `reason` 与 `actions` |
| `POST /approvals/<id>/takeover` | 提交 `{"decision": "continue|deliver|cancel", "payload": ..., "actor": "member"}` 执行人工接管；`actor` 可选，省略时使用默认 owner，非法身份返回稳定错误码；`continue` / `deliver` 必须带 payload，`continue` 的 payload 必须是字符串，返回 `200` 与任务快照 |
| `GET /metrics` | 监控指标：版本、运行时长、任务状态计数、审批积压、角色状态、预算、监督状态、内置告警与 HTTP 请求观测（`requests_total`、`errors_total`、`latency_ms_p99`）；`?format=prometheus` 返回 Prometheus 文本（对应 `platoon_requests_total`、`platoon_errors_total`、`platoon_latency_ms_p99`），告警同时输出命中阈值、警告阈值与严重阈值；非法 `format` 返回 `400 invalid_request` |
| `GET /dashboard` | 浏览器监控页：任务状态、待审批（含下一步命令）、预算、告警（警告 / 严重阈值）与角色概览，每 30 秒自动刷新；动态内容经过 HTML 转义 |
| `GET /api/trace/tail?lines=200` | I2 tracekit NDJSON 尾部（1–5000 行，`text/plain`）；未开启 trace 时为空文本，配置令牌后需 Bearer |
| `GET /usage[?agent=pm]` | 预算与用量明细；未知角色返回 `400 unknown_agent` |
| `GET /budget[?agent=pm]` | `/usage` 的兼容别名 |
| `GET /members[?role=&query=&limit=&offset=]` | 成员名册分页与筛选；返回 `items` / `total` / `limit` / `offset` / `next_offset` |
| `GET /invitations/<token>` | 邀请接受页；浏览器得到 HTML，`Accept: application/json` 得到 JSON；无需 Bearer 令牌 |
| `POST /invitations/<token>/accept` | 接受邀请；HTML 表单返回 `303`，JSON 客户端返回成员对象 |

鉴权在有令牌时启用：`Authorization: Bearer <token>` 或 `X-Platoon-Token: <token>`。邀请接受页只认
URL 里的 token，不需要额外的 Bearer 令牌；`/health`、`/healthz` 与 `/version` 无需令牌；
`/members`、`/metrics`、`/api/trace/tail` 与 `/dashboard` 与任务接口一样需要令牌。
`PLTN_API_TOKEN` / `PLTN_API_URL` 为新前缀别名，历史 `PLATOON_*` 仍可用。错误统一返回
`{"error": "<code>", "reason": "...", "status": <HTTP 状态码>, "hint": "<下一步建议>"}`；
`hint` 与 CLI 的 `提示：...` 共用同一份映射，可能省略。请求体非法为 `400 invalid_request`，
请求体超过 1 MiB 为 `413 invalid_request`（`/tasks`、`/webhook`、`/api/redispatch` 与邀请接受路径一致），
令牌缺失或错误为 `401 unauthorized`（附 `WWW-Authenticate: Bearer`），超过组织 `rate_limit` 为
`429 rate_limited`，未知路由为 `404 not_found`，路径存在但方法不对为 `405 method_not_allowed`
（附 `Allow` 头），未捕获异常为 `500 internal_error`。所有方法（包括 `HEAD` / `TRACE`）都返回
同一套 JSON 错误信封；`HEAD` 只返回响应头，不返回响应体。兼容旧客户端：原有 `error` 与 `reason`
字段保持不变。邀请接受页额外使用 `410 invitation_expired`（已过期）、`409 invitation_not_pending`
（已接受/已撤销）与 `404 invitation_not_found`（token 不存在）。错误响应统一带
`Cache-Control: no-store`。

> 启动命令行内的 `PLATOON_API_TOKEN=secret` 只作用于 `platoon serve` 进程。另开终端执行
> 下面的 `curl` 或 `platoon` 命令前，先 `export PLATOON_API_TOKEN=secret`，或显式传
> `--token secret`；否则变量为空会让请求返回 `401`。

外部系统可以用同一组接口完成审批闭环：

```bash
# 1. 查看哪些任务在等待人工接管，以及每项可用的 decision
curl -s -H "Authorization: Bearer $PLATOON_API_TOKEN" \
  http://127.0.0.1:8080/approvals

# 2. 直接交付人工结果；也可以 continue（payload 为给执行方的指示）或 cancel
curl -s -X POST -H "Authorization: Bearer $PLATOON_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"decision": "deliver", "payload": {"artifact": "human.py"}}' \
  http://127.0.0.1:8080/approvals/t2/takeover
```

`decision` 非法、`continue` / `deliver` 缺少 payload 或 payload 类型不对时返回
`400 invalid_request`；任务不在 `awaiting_human` 返回 `400 invalid_state`；未知任务返回
`404 unknown_task`。

同一组操作也可以不用 `curl`，直接用远程审批命令：

```bash
# 终端 2：列出等待人工接管的任务
platoon approvals --url http://127.0.0.1:8080 --token "$PLATOON_API_TOKEN"

# 继续、人工交付或取消
platoon takeover t2 continue "补上错误处理" --url http://127.0.0.1:8080 --token "$PLATOON_API_TOKEN"
platoon takeover t2 deliver '{"artifact": "human.py"}' --url http://127.0.0.1:8080 --token "$PLATOON_API_TOKEN"
platoon takeover t2 cancel --as bob --url http://127.0.0.1:8080 --token "$PLATOON_API_TOKEN"
```

服务默认只监听 `127.0.0.1`；要暴露到网络时请显式设置 `--host` 并配置令牌。

HTTP 端点的请求/响应结构与字段枚举由
[`tests/contract/http_api_snapshot.json`](../tests/contract/http_api_snapshot.json) 和
[`tests/contract/test_http_api_contract.py`](../tests/contract/test_http_api_contract.py)
守护：快照覆盖任务、审批、用量、成员与邀请共 11 个端点；`state` / `decision` /
`role` / `invitation status` / 错误码都是闭合枚举。真实组织的“审批 → 接管 → 导出录制 →
回放”流程还会复用同一份 task schema，确保回放后的快照没有字段漂移。

### 8.3 共享知识（已实现）

- 每个键有唯一 `owner`；只有 owner 能写，写入后 `version` 自增。
- 读取返回 `{value, version, owner}`。
- 人类通过 `org.kb_get(key)` 读取；agent 通过 `read_kb` / `write_kb` 动作读写。
- 并发写入冲突检测（F-STATE-003）：`write_kb` 可带 `base_version`。条目已被他人更新到新版本时，
  写入返回 `kb_version_conflict`，并在 `action_result.detail` 给出 `{key, current_version}`；
  值和版本都不变，重读后带上新的 `base_version` 重试即可。不带 `base_version` 时保持原有覆盖语义。
- 实现见 [`src/platoon/kb.py`](../src/platoon/kb.py)。

### 8.4 经验沉淀（F-EVO-001，已实现）

- 任务状态转换确定性地向执行方（`assignee`）自己的经验库追加一条经验，不调用模型、
  不消耗预算：验收通过或成功交付给人类记 `kind="success"`；交付被打回记 `kind="rejection"`
  并带打回原因；任务失败记 `kind="failure"` 并带 `failure_reason`（交付失败、预算耗尽、
  无效输出、执行方失联、违规暂停、崩溃、模型不可用等）；取消（含组织停止时的被动取消）不沉淀。
- 每条经验包含 `id`（全组织按沉淀顺序递增，`e1`、`e2`…）、`agent`、`task`（来源任务 ID）、
  `kind`、`goal`、`acceptance`、`reason`（成功为 `null`）与确定性中文 `summary`。
- `org.experiences(agent=None)` 返回深拷贝列表；不传 agent 返回全部，未知角色抛 `unknown_agent`。
  交互式 shell 用 `experiences <agent>` 查询，加 `--json` 输出机器可读 JSON。
- 非脚本模型每次决策时，系统按当前任务目标与经验目标的关键词匹配（小写 ASCII 字母数字词
  长度至少 2，汉字取二元组、单字取本身；共享至少一个关键词即同类），按最近沉淀优先最多取
  3 条，以“历史经验：”段落注入决策上下文（含种类、摘要与来源任务 ID）；没有匹配经验时不添加
  该段落。脚本模型不读取上下文，但同样沉淀经验。
- 回放与对比由任务状态转换确定性地重建同一份经验库，录制格式保持 `version=1` 且无需新增字段；
  实现见 [`src/platoon/experience.py`](../src/platoon/experience.py)。

### 8.5 自我改进提案（F-EVO-002，已实现）

- agent 只能在**未结束的当前任务**中通过动作 `propose_evolution {field, content, evidence, rationale?}`
  提出提案：`field` 只能是 `duty`（工作说明）或 `habit`（工具使用习惯）；`content` 必须是非空
  字符串；`evidence` 是非空经验 ID 列表，每条经验必须存在、属于发起方自己且不能重复；`rationale`
  可选，省略或 `null` 记为 `null`，提供时必须是非空字符串。
- 成功返回 `action_result(ok=True, result={"proposal": ...})`，提案字段固定为
  `{id, agent, version, field, content, rationale, evidence, status}`：`id` 为全组织按创建顺序
  递增的 `p1`、`p2`…；`agent` 为发起方；`version` 按 agent 独立递增（每个 agent 从 `1` 开始）；
  `status` 固定为 `proposed`。被拒绝的动作不生成提案，也不消耗 ID 或版本号。
- 提案只记录，**不会立即生效**：不改变角色当前 `duty` / `tools`、汇报关系、权限或预算，也不
  新增模型调用或消耗预算；是否生效留给后续回归门禁（F-EVO-003）。
- `org.evolutions(agent=None)` 返回按创建顺序排列的深拷贝列表；不传 agent 返回全部，未知角色抛
  `unknown_agent`。交互式 shell 用 `evolutions <agent>` 查询，加 `--json` 输出机器可读 JSON。
- 非脚本模型决策上下文的“历史经验：”段落会同时标出经验 ID（如 `（经验 e1，来自任务 t1）`），
  模型可按统一 JSON 动作协议输出 `propose_evolution` 引用这些 ID；动作协议不新增必填解析门槛，
  参数非法时由动作执行返回稳定错误结果。
- 回放与对比由 `propose_evolution` 动作确定性重建同一份提案库，录制格式保持 `version=1` 且不写
  新字段；实现见 [`src/platoon/evolution.py`](../src/platoon/evolution.py)。

---

## 9. 编写一条 scripted e2e 用例（当前推荐的试用方式）

日常试用推荐用 CLI（见 6.3）；需要断言内部行为、验证功能点时，用 e2e 夹具启动组织，用 `ScriptedModel` 指定每个角色的回合。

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
- 每个回合的观察必然是带 `event` 字段的 dict（`task_assigned`、`task_delivered`、`task_rejected`、`task_failed`、`task_cancelled`、`instruction`、`collab_requested`、`collab_answered`、`action_result`）。完整协议见 [`tests/e2e/harness/scripted_model.py`](../tests/e2e/harness/scripted_model.py)。

运行它：

```bash
pytest tests/e2e/test_my_flow.py -v
python tools/check_trace.py      # 确认你引用的功能点 ID 真实存在
```

---

## 10. 当前能力边界

下表是当前代码的真实状态（1.2.0 正式发布）。完整测试全绿：
**984 passed / 6 skipped**（不设置 `PLATOON_PENDING` 也全绿，没有 xfailed；跳过项为 Windows 专用脚本用例、无 PowerShell 时的语法解析用例与 API 已存在的自检）。
**984 passed / 6 skipped**（不设置 `PLATOON_PENDING` 也全绿，没有 xfailed；跳过项为 Windows 专用脚本用例、无 PowerShell 时的语法解析用例与 API 已存在的自检）。
**984 passed / 6 skipped**（不设置 `PLATOON_PENDING` 也全绿，没有 xfailed；跳过项为 Windows 专用脚本用例、无 PowerShell 时的语法解析用例与 API 已存在的自检）。

### 已实现

- 组织声明加载与校验（含汇报环检测、工具白名单、工作区仓库检查）
- 启动组织、查询 agent 列表与汇报树、优雅停止（幂等）
- 人类下发任务、查询任务、递归取消任务
- 任务状态机与快照：委派、进度、交付、验收、打回、降级、等待人工接管；任务优先级与截止时间
  （`priority` / `deadline`，F-BUDGET-003）按优先级降序、同级真实截止时间升序、FIFO 调度排队任务
- 平级协作请求（F-COLLAB-001）：`collab_request` / `collab_respond` 向任一其他 agent 请求协助，
  不转移任务责任、不创建子任务；接受/拒绝/超时拒绝（`supervision.collab_timeout_s`）结果记录在
  发起任务快照的 `collaborations` 追溯列表中，录制回放与旧录制兼容
- 按能力找人（F-COLLAB-002）：角色可声明可选 `capabilities` 标签，`collab_request {capability, ask}`
  按空闲程度、历史表现与角色名确定性排序可用候选并只通知第一候选，返回候选列表；无候选返回
  `no_capable_agent`，录制保留能力声明并确定性重放，旧录制按空能力兼容
- scripted 模型与真实 LLM 决策循环：岗位职责、上下文构建、JSON 解析、无效输出重试、
  按调用计费、预算压线时丢弃本次输出；具名模型档位（`models`，F-AGENT-002）让多个角色
  共用一份模型配置，换档只改声明一处
- 工作区：每个 agent 独立 git worktree、路径越界拦截、读写文件、跑测试、交付时导出可
  `git apply` 的统一 diff
- 内置工具：`read_file` / `write_file` / `run_tests`，未授权调用会被拦截并计违规
- 共享知识读写（单一写入者、版本号、并发写入冲突检测 `base_version` / `kb_version_conflict`）
- 频道发布订阅与 `*` / `**` 通配匹配
- 预算：`spend` 与模型调用扣费、耗尽即失败任务并通知、`org.budget()` 按 agent / 全组织查询，
  `org.usage()` 提供剩余、模型调用次数/成本、显式 spend 与利用率明细
- HTTP / webhook 渠道：`platoon serve` 提供任务提交与查询、`POST /api/redispatch` 重派、
  健康检查、用量查询、可选令牌鉴权、限流与稳定 HTTP 错误码
- 监督者：心跳失联、违规计数与暂停、打回超限降级、人工接管、监督状态与事件
- 录制：消息、任务状态、模型调用、人类操作位置；导出 JSON、`load_recording()`、录制结构校验
- 确定性回放：不调用模型，按录制回合重建同一结果；按 `after_seq` 还原人类操作位置，
  并逐项校验任务状态事件与人类操作位置，分叉时报告第一个差异点
- 回放对比：同一份录制可在候选组织声明或候选模型下重跑，输出任务状态、打回次数、结果、
  失败原因、预算与模型调用次数差异；不修改原录制
- 运行期错误恢复：模型调用失败时任务以 `model_unavailable` 失败并通知发起方，组织继续运行
- GA 加固：外部变更请求限流（`rate_limit` / `rate_limited`）、agent 单轮崩溃捕获与自动重启
  （`agent_crashed` + `agent_restarted` 事件）、调度线程异常兜底
- 发布与运维：`scripts/release-drill.sh` 是 `scripts/rehearse_release.py` 的 Shell 入口，
  一条命令完成 vet → test → build/打包 → 安装/冒烟并输出带产物 SHA-256 的发布检查单；
  两者都支持 quick / standard / full、`--only` / `--skip` / `--report` / `--json`；失败与超时
  保留输出尾部，POSIX 超时会终止整个子进程组，`scripts/rolling_upgrade.py` 逐节点升级、
  健康检查、失败自动回滚与手动回滚；发布后的健康、审批积压、预算与任务失败可通过内置
  `/metrics` 与 `/dashboard` 直接查看，完整指标与告警线见 [发布后监控指标](OPS.md)
- agent 生命周期：`standby` ↔ `active`，暂停 `suspended`，停止后 `exited`；可选
  `lifecycle.idle_timeout_s` / 角色级 `idle_timeout_s` 控制任务结束后保持 `active` 的空闲
  时长，到期转入 `standby` 并记录 `agent_slept`，休眠不消耗模型调用与预算（F-LIFE-002）
- 多成员组织：`members` 声明、owner/admin/member 权限矩阵、`inv_...` token 邀请/接受/撤销、
  浏览器邀请接受页、成员列表分页与筛选、成员移除与角色变更、最后 owner 保护、按成员记录任务
  发起者，以及持久化审计日志（`record_dir/members.json` 快照 + `members.audit.jsonl` 追加日志，
  重启与并发命令安全；角色变更可按 `member.role` 查询）
- 经验沉淀（F-EVO-001）：任务成功、被打回或失败时向执行方经验库追加带来源任务 ID 的确定性
  条目，取消不沉淀；`org.experiences(agent)` 与 shell `experiences <agent>` 可查询任一角色；
  同类任务在非脚本模型决策上下文中引用最近最多 3 条匹配经验，回放/对比可确定性重建
- 自我改进提案（F-EVO-002）：agent 在未结束的当前任务中引用自己的经验提出带版本号的
  `duty` / `habit` 修改提案，`org.evolutions(agent)` 与 shell `evolutions <agent>` 可查询任一
  角色提案；提案只记录不生效，不改变职责/工具/汇报/预算，不新增模型调用，回放/对比可重建
- 组织模板：`platoon template` 列出内置模板（“软件小队” `software-team`：`pm` / `dev` / `qa`），
  或生成可直接 `platoon validate` / `platoon run` 的确定性组织声明；支持 stdout、`--output`
  写文件、已有文件 `--force` 覆盖保护与 `--json` 稳定摘要（F-ORG-005）
- CLI：`platoon template`、`platoon validate`、`platoon run`、`platoon replay`、`platoon compare`、`platoon serve`、
  `platoon approvals` / `platoon takeover` 远程审批、成员命令 `members` / `invitations` / `invite` /
  `accept` / `revoke` / `remove` / `role` / `audit` / `permissions`、交互式 shell、
  `--submit` / `--wait` / `--export` / `--json`，以及稳定退出码和 `Ctrl-C` 优雅收尾

### 尚未实现（面向完整产品的后续工作）

- 具体真实模型服务的适配器：`LLMProvider` 接口与决策循环已就绪，但仓库内不绑定某家云服务；
  需要按负责人选定的模型服务实现 `check()` / `complete()`（含密钥管理），见阶段 5 的 W-50。
- Zenoh 通信层替换：当前仍是进程内实现，替换前后 e2e 必须全绿（W-52）。
- CLI 的对话式建组织等更高级交互；模板生成已由 F-ORG-005（`platoon template`）实现，
  现有 CLI 行为已收口为 F-CLI-001 ～ F-CLI-011（W-53、P33、P67），新增 CLI 功能点仍需先改 `FEATURES.md` 确认。
- V2 / 后续功能点：部门广播与摘要汇总（F-COMM-002/003）、
  组织进化的后续能力（回归门禁、进化边界、版本回滚与冻结，F-EVO-003..006）与模型分配等。
  回放对比（F-REC-003）已由阶段三实现；它只比较纯组织行为，工作区/工具副作用仍不重跑。
- 平级协作请求（F-COLLAB-001）已由 P109 实现；按能力找人、临时小组、开放任务认领、
  协作不越权（F-COLLAB-002..005）等其余协作能力仍待后续。

---

## 11. 常用命令速查

```bash
# 安装
pip install -e ".[dev]"
pre-commit install

# 测试
pytest                              # 全部；当前应全绿
PLATOON_PENDING=xfail pytest        # 与 CI 一致；将来新增的未实现用例记为 xfail
pytest -m mvp                       # 只跑 MVP
pytest -k F_TASK_005                # 只跑某个功能点
pytest tests/harness_selftest       # 只验证测试基础设施
pytest tests/e2e/test_task.py -v    # 只跑任务模块

# 可追溯性与进度
python tools/check_trace.py         # 默认检查 [MVP]
python tools/check_trace.py --all   # 检查全部功能点
pytest -rx --junitxml=report.xml
python tools/ci_summary.py report.xml   # 生成按模块统计的实现进度

# 性能基准（启动、任务延迟、CLI 冷启动、50 路并发吞吐）
python tools/bench.py --all --repeat 30 --agents 1 3 8 --sessions 50 --rounds 10
python -m tests.bench --suite all --repeat 10 --json --output /tmp/bench.json
python tools/bench_gate.py --current /tmp/bench.json --write-baseline /tmp/bench-baseline.json
python tools/bench_gate.py --current /tmp/bench.json \
  --baseline /tmp/bench-baseline.json --max-ratio 1.25 --report /tmp/bench-gate.md

# Lint 与类型检查
ruff check .
ruff format --check .
mypy
```

---

## 12. FAQ

**Q：启动时报 `model_unavailable: 模型不可用：xxx`？**
A：组织声明里出现了非 `scripted` 的模型名。请向 `launch()` 传入实现了 `LLMProvider`（`check()` / `complete()`）的 `llm`，或把该角色改成 `model: scripted`。CLI 目前只内置脚本模型。

**Q：为什么本地 `pytest` 有一堆失败，CI 却是绿的？**
A：旧流程里 CI 设置了 `PLATOON_PENDING=xfail`，只把"因未实现而失败"的用例记为 xfail。现在 MVP 已全部实现，本地和 CI 都应当全绿；`PLATOON_PENDING=xfail` 保留给将来先写失败用例的 TDD 流程。

**Q：`invalid_org_spec` 怎么定位是哪一行错了？**
A：捕获 `PlatoonError`，读 `.location`（字段路径）和 `.reason`（原因），例如 `roles.dev.reports_to` / `引用了未定义的角色 qa`。

**Q：预算怎么配置、怎么查、耗尽会怎样？**
A：角色的 `budget` 字段是上限。agent 回合里的 `spend` 动作扣费；`used >= limit` 即判定耗尽，该 agent 名下 `accepted` / `running` 的任务会以 `budget_exhausted` 失败并通知发起方，之后不再为它取回合。用 `org.budget("dev")` 查单个 agent、`org.budget()` 查全组织；需要剩余、模型调用次数/成本、显式 spend 与利用率时用 `org.usage("dev")`，CLI 对应 `usage dev`，HTTP 对应 `GET /usage?agent=dev`。

**Q：外部系统怎么通过 HTTP 触发任务？**
A：运行 `platoon serve org.yaml --script turns.yaml --port 8080`，然后 `POST /tasks`（或 `/webhook`）提交 `{"goal", "acceptance", "to"}`（可选 `priority` / `deadline`），用 `GET /tasks/<id>` 跟踪状态，`GET /usage` 查询用量；需要人工接管时用 `GET /approvals` 查询、`POST /approvals/<id>/takeover` 执行。生产环境请设置 `--token` 或 `PLATOON_API_TOKEN`；服务默认只监听 `127.0.0.1`。详见 8.2。

**Q：`org.supervisor()` 返回什么？**
A：返回 `{state, reason, task, events}`。有任务打回超限时 `state` 为 `awaiting_human`，`task` 指出任务，`reason` 说明原因；`events` 记录 `agent_lost`、`agent_suspended`、`task_degraded`、`agent_crashed`、`agent_restarted`、`scheduler_panic` 等监督事件（崩溃/panic 事件带 `reason`）。`org.violations(agent)` 返回该 agent 的累计违规次数。

**Q：人类下发的任务交付后，为什么不用 `accept` 就变成 `succeeded`？**
A：`deliver` 成功时，如果发起方是 `human` 或组织成员（成员名不在 agent 角色中），系统直接把任务置为 `succeeded`，因为没有对应的"人类 agent"来发 `accept`。由 agent 发起的子任务则先进入 `delivered`，等待发起方 `accept` 或 `reject`。如果人类在审批中直接 `takeover` 交付了子任务，系统会通知发起方 agent，父任务可以继续推进；`takeover ... cancel` 同样会把 `task_cancelled` 发给发起方 agent，避免父任务永久停在 `running`。

**Q：任务能委派给同级或上级吗？**
A：不能。只能委派给**直接下级**，否则 `action_result` 返回 `not_direct_subordinate`，且不会创建子任务。

**Q：`received()` 为什么是空的？**
A：只有订阅了匹配频道的 agent 才会收到消息。检查角色的 `subscribe` 表达式与发布用的 channel 是否匹配（`*` 一段、`**` 零到多段）。

**Q：有没有 CLI 或 `python -m platoon`？**
A：有。安装后使用 `platoon`，未安装时用 `python -m platoon`；`platoon validate` 校验声明，`platoon run` 启动组织，详见 6.3。

**Q：`replay()` / `load_recording()` 能用吗？**
A：能。`org.export_recording(path)` 导出 JSON 录制，`platoon.api.load_recording(path)` 读取并校验，
`platoon.api.replay(path, model=...)` 同步重放到录制终点；回放不会调用传入的模型。回放结束会自动
校验任务状态与人类操作位置，不一致抛 `replay_diverged`。命令行等价入口是 `platoon replay run.json`。

**Q：能比较“改了配置/换了模型”之后的结果吗？**
A：能。`platoon.api.compare(path, spec=..., model=...)` 或 `platoon compare run.json --org candidate.yaml`
会用同一份录制的输入重跑，输出任务、预算与模型调用次数差异。省略候选声明/模型时沿用录制，
通常得到 `changed: false`。比较成功即使有差异也返回退出码 0，原录制不会被修改。

**Q：运行中模型服务突然不可用，整个组织会挂掉吗？**
A：不会。启动检查通过后 `complete()` 仍可能失败；此时当前任务以 `model_unavailable` 失败并通知
发起方，调度线程和组织继续运行，可以接受或查询其他任务。不会静默重试或换模型。

---

## 13. 相关文档

- [`README.md`](../README.md)：项目简介与开发方式
- [`FEATURES.md`](../FEATURES.md)：全部功能点与范围（MVP / V2 / 后续）
- [`docs/VISION.md`](VISION.md)：问题、洞察、目标用户、路线图、已定决策
- [`docs/DESIGN.md`](DESIGN.md)：内部设计、任务状态机、调度、监督
- [`docs/CLI-REFERENCE.md`](CLI-REFERENCE.md)：17 个子命令的位置参数、选项、可选值、默认值与退出码（由 `tools/cli_reference.py` 生成并校验）
- [`docs/acceptance/INDEX.md`](acceptance/INDEX.md)：全部验收记录的分支、基线、日期与摘要索引
- [`docs/benchmarks.md`](benchmarks.md)：启动与任务延迟基准、复现方式与回归观察
- [`docs/acceptance/p3-cli.md`](acceptance/p3-cli.md)：P3 CLI 产品化验收清单
- [`docs/acceptance/p3-stage2.md`](acceptance/p3-stage2.md)：阶段二产品闭环验收清单
- [`docs/specs/stage2-scenarios.md`](specs/stage2-scenarios.md)：阶段二 Given/When/Then 场景
- [`tests/e2e/README.md`](../tests/e2e/README.md)：e2e 测试边界与规则
- [`AGENTS.md`](../AGENTS.md)：开发方法论与协作约定
- [`docs/coordinator/README.md`](coordinator/README.md)：多节点并行开发时的协调手册
