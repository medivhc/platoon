# P111 · 自我改进提案（F-EVO-002）

- 分支：`p111-next`（基于 `origin/main@428f0e0`）
- 日期：2026-12-21
- 类型：能力补齐（FEATURES.md `F-EVO-002`，此前标记为 `[V2]` 且无实现、无测试）
- 范围：基于自身经验的带版本号自我改进提案、参数校验与无副作用拒绝、按 agent 隔离的提案库查询、LLM 上下文经验 ID 与动作协议、CLI shell 查询、回放/对比重建与文档同步
- 功能点：`F-EVO-002` 自我改进提案 [V2]

## 1. 能力说明

新增独立模块 `src/platoon/evolution.py`（`EvolutionBook`）。agent 在未结束的当前任务中执行
`propose_evolution {field, content, evidence, rationale?}`，引用自己经验库里的经验提出对自身
工作方式（工作说明、工具使用习惯）的修改提案；提案只记录不生效，不新增模型调用、不消耗预算，
也不改变录制格式与版本：

| 字段 / 参数 | 契约 |
| --- | --- |
| `field` | 只能是 `duty`（工作说明）或 `habit`（工具使用习惯） |
| `content` | 必须是非空字符串 |
| `evidence` | 非空经验 ID 列表；每条经验必须存在、属于发起方自己，且不允许重复 |
| `rationale` | 可选；省略或 `null` 记为 `null`，提供时必须是非空字符串 |
| 提案快照 | 固定 `{id, agent, version, field, content, rationale, evidence, status}` |
| `id` | 全组织按创建顺序递增的 `p1`、`p2`… |
| `agent` | 发起方角色 |
| `version` | 按 agent 独立递增的正整数（每个 agent 第一份为 `1`） |
| `status` | 固定为 `proposed` |

行为约束：

- 没有未结束的当前任务（包括只收到协作请求 `collab_requested` 的回合）返回
  `action_result(ok=False, error="invalid_state")`，不生成提案。
- `field` 非法、`content` 为空或非字符串、`evidence` 非列表/为空/含重复/含不存在或非本人的经验
  ID、`rationale` 类型或内容非法、缺少必需参数返回 `ok=False, error="invalid_request"`；被拒绝的
  动作不生成提案、不消耗提案 ID 或版本号，也不中断同回合后续动作。
- 成功返回 `action_result(ok=True, result={"proposal": <提案快照>})`；提案不改变角色当前
  `duty` / `tools`、汇报关系、权限与预算，不新增模型调用或消耗预算、违规次数；是否生效由后续
  回归门禁（F-EVO-003）决定。

### 查询接口

- `org.evolutions(agent=None)`：返回按创建顺序排列的深拷贝列表；不传 `agent` 返回全部提案，传
  `agent` 只返回该 agent 的提案；未知角色抛 `PlatoonError(code="unknown_agent")`。数据随
  `Org._publish_snapshot()` 发布到快照，查询读取快照副本，修改返回列表或条目不会影响提案库。
- 交互式 shell 新增 `evolutions <agent>`（同步 `_HELP`）：输出与 `org.evolutions(agent)` 一致，
  `--json` 输出机器可读 JSON；缺少角色参数时输出 `cli_error` 用法提示且 shell 不退出。
- 本轮不新增 HTTP 路由，也不新增错误码（复用已有 `unknown_agent`、`invalid_request`、
  `invalid_state` 与 `cli_error`）。

### 决策上下文与动作协议

- `DecisionLoop._PROTOCOL` 加入 `propose_evolution` 动作说明；解析器不把它列为硬性必填字段的
  解析门槛，缺失参数由动作执行返回稳定的 `invalid_request` 动作结果。
- `DecisionLoop.build_messages` 的“历史经验：”段落为每条经验同时标出 ID，形如
  `- [失败] <summary>（经验 e1，来自任务 t1）`；非脚本模型可据此引用上下文里的经验 ID 发起提案。
- 脚本模型按既有回合协议直接输出 `propose_evolution`，不读取上下文但同样生成提案。

### 回放与对比

提案不写入录制；`ACTION_NAMES` 与录制校验接受 `propose_evolution`，录制格式保持 `version=1`
且不要求新增字段。回放与对比由动作执行确定性重建同一份提案库，旧录制无需迁移。

## 2. 契约与边界

| 入口 / 场景 | 预期 |
| --- | --- |
| `org.evolutions()`（新组织） | 返回 `[]`；每个已声明角色 `org.evolutions(name)` 返回 `[]` |
| `org.evolutions("nobody")` | 抛 `unknown_agent` |
| 提案条目字段 | 恰为 `id` / `agent` / `version` / `field` / `content` / `rationale` / `evidence` / `status`；`field ∈ {"duty", "habit"}`，`status == "proposed"` |
| 返回副本 | 修改返回列表或条目字段不改变组织内的提案库 |
| 无当前任务 | `propose_evolution` 返回 `invalid_state`，不生成提案；同回合仍可答复协作请求 |
| 非法参数 | 返回 `invalid_request`，不生成提案、不消耗 ID/版本号 |
| 提案只记录 | `agents()` 中角色 `duty` 与原有字段不变；budget/usage 不增加；不新增模型调用 |
| 录制 / 回放 / 对比 | `version == 1`；回放得到相同提案列表且不调用模型；`compare` 无差异 |

本轮只实现 `F-EVO-002` 自我改进提案及其查询、决策上下文引用与重建；不实现 `F-EVO-003` ～ `F-EVO-006`
（回归门禁、进化边界、版本历史与回滚、冻结进化），不改变角色当前职责/工具/汇报/权限/预算，不新增
模型调用、不改变录制格式、HTTP 路由、错误码目录、依赖或版本号，不创建 tag。

## 3. 测试与自查

契约与场景先行：先更新 `FEATURES.md` 的 `F-EVO-002` 契约与 `F-CLI-004` 命令清单、`docs/specs/cli-scenarios.md`
及 `docs/specs/evo-scenarios.md`（`F-EVO-002-a` ～ `h`），再补失败测试（先红：`9 failed`）后实现。

新增用例共 9 条：

| 用例 | 场景 | 关键断言 |
| --- | --- | --- |
| `tests/e2e/test_evo_proposal.py::test_F_EVO_002_a_agent_proposes_from_own_experience` | F-EVO-002-a | `dev` 失败沉淀 `e1` 后在新任务中提案成功；返回完整快照 `p1` / `version=1` / `proposed`；`pm`/`qa` 提案为空；角色 `duty`、字段集合与 budget/usage 不变 |
| `tests/e2e/test_evo_proposal.py::test_F_EVO_002_b_versions_are_per_agent_with_global_ids` | F-EVO-002-b | `dev` 连续两份提案 `(p1,1)`、`(p2,2)`，`qa` 一份 `(p3,1)`；全组织 ID 按创建顺序排列；可选 rationale 与多条 evidence 保留 |
| `tests/e2e/test_evo_proposal.py::test_F_EVO_002_c_library_is_isolated_and_returned_as_copies` | F-EVO-002-c | `dev` / `qa` 提案隔离，全部查询按顺序含两者；篡改返回值不影响提案库；未知角色 `unknown_agent` |
| `tests/e2e/test_evo_proposal.py::test_F_EVO_002_d_invalid_proposals_are_rejected_without_side_effects` | F-EVO-002-d | 非法 `field`、空白 content、空/重复/不存在/引用他人经验的 evidence、非法或空白 rationale、缺少 evidence 共 9 次均返回 `invalid_request`；同回合合法提案仍得到 `p1` / `version=1` |
| `tests/e2e/test_evo_proposal.py::test_F_EVO_002_e_proposal_requires_unfinished_current_task` | F-EVO-002-e | 只收到 `collab_requested`、没有当前任务的回合里提案返回 `invalid_state` 且不生成提案；同回合 `collab_respond` 仍可接受请求 |
| `tests/e2e/test_evo_proposal.py::test_F_EVO_002_f_llm_proposes_from_experience_id_in_context` | F-EVO-002-f | FakeLLM 3 次决策；第二次上下文“历史经验：”含经验 ID `e1`；第三次上下文含 `propose_evolution` 动作协议；提案引用 `e1` 成功且任务完成 |
| `tests/e2e/test_evo_proposal.py::test_F_EVO_002_g_replay_and_compare_rebuild_the_same_proposals` | F-EVO-002-g | 导出录制 `version == 1` 且无 `evolutions` 字段；回放 `evolutions()` 与原运行一致且不调用模型；`compare` 无差异 |
| `tests/e2e/test_contract.py::test_contract_org_evolutions_have_the_documented_shape` | F-EVO-002 契约 | 新组织提案库为空；未知角色 `unknown_agent`；提案条目字段恰为 `EVOLUTION_FIELDS`，`field` / `status` 属于闭合集合；全部查询含该提案 |
| `tests/cli/test_cli_features.py::test_F_EVO_002_h_shell_evolutions_query_delegates_to_the_api` | F-EVO-002-h | shell `evolutions dev` 输出提案 JSON；缺参输出 `cli_error` 与 `evolutions <agent>` 提示且 shell 继续可用 |

另外 `tests/e2e/harness/harness.py` 的 `OrgHandle` 协议新增 `evolutions(agent=None)` 契约说明，
`tests/e2e/harness/scripted_model.py` 动作词表与参数说明新增 `propose_evolution`，与
`src/platoon/errors.py::ACTION_NAMES` 的一致性自检保持通过。

反向自查记录（临时修改后均恢复源码并确认工作区干净）：

- 反向自查一（绕过经验归属校验）：临时跳过“经验必须属于发起方”判断后，运行
  `tests/e2e/test_evo_proposal.py`：`1 failed, 6 passed in 0.43s`（`test_F_EVO_002_d` 在引用他人经验
  的提案意外成功处失败），确认跨 agent 引用拦截真实生效。
- 反向自查二（去掉上下文经验 ID）：临时从“历史经验：”段落移除经验 ID 后，运行
  `tests/e2e/test_evo_proposal.py`：`1 failed, 6 passed in 0.21s`（`test_F_EVO_002_f` 在 `assert "e1" in
  second_prompt` 处失败），确认 LLM 上下文引用经验 ID 真实生效。

定向回归：

```text
PYTHONPATH=src ... python -m pytest   tests/e2e/test_evo_proposal.py tests/e2e/test_evo_experience.py tests/e2e/test_contract.py   tests/cli/test_cli_features.py tests/harness_selftest/test_harness.py tests/tools/test_check_health.py -q
78 passed, 1 skipped in 1.51s
```

实现位置：`src/platoon/evolution.py`（`EvolutionBook`、校验与提案快照）、`src/platoon/actions.py`
（`propose_evolution` 动作执行）、`src/platoon/agent.py`（传递经验与提案库）、`src/platoon/org.py`
（持有提案库、快照发布、`evolutions()` 与运行接线）、`src/platoon/org_support.py`（从 `org.py`
拆出的事件与命名工具，使主模块保持健康上限）、`src/platoon/llm.py`（动作协议与经验 ID 注入）、
`src/platoon/errors.py`（动作词表）、`src/platoon/cli_shell.py` / `src/platoon/cli_common.py`
（shell 查询与帮助）。

## 4. 文档与示例同步

- `FEATURES.md`：补全 `F-EVO-002` 对外行为契约，并在 `F-CLI-004` 查询命令清单加入
  `evolutions <agent>`。
- `docs/specs/evo-scenarios.md`：追加 `F-EVO-002-a` ～ `h` 的 Given / When / Then 场景；
  `docs/specs/cli-scenarios.md` 的 shell 查询场景同步加入 `evolutions <agent>`。
- `docs/USER-GUIDE.md`：`OrgHandle` 方法表加入 `evolutions(agent=None)`，shell 清单加入
  `evolutions`，动作表加入 `propose_evolution`，新增 8.5 自我改进提案说明并在能力边界补充
  该能力，计数同步为 `961 passed, 6 skipped`。
- `README.md`、`CHANGELOG.md`、`docs/ROADMAP.md`：同步当前计数、P111 验收索引/分节与变更条目。
- `docs/acceptance/INDEX.md`：运行 `python tools/acceptance_matrix.py --write` 重新生成验收矩阵。
- `docs/CLI-REFERENCE.md`：未新增顶层子命令（`evolutions` 是交互式 shell 命令），自动生成参考
  保持不变并通过 `tools/cli_reference.py --check`。

## 5. 最终验证结果（2026-12-21）

- 全量测试（独占执行）：
  `PYTHONPATH=src uv run --no-sync -p 3.12 python -m pytest tests/ -q`：
  `961 passed, 6 skipped in 117.14s (0:01:57)`（967 条收集）。
- `PYTHONPATH=src uv run --no-sync -p 3.12 python tools/check_docs.py --verify-count`：通过
  （18 个子命令，测试计数 `961 passed / 6 skipped`）。
- `python3 tools/check_cli_examples.py`：通过（18 个子命令、34 条子命令示例、9 条顶层示例）。
- `python3 tools/cli_reference.py --check`：通过。
- `python3 tools/check_trace.py --all`：功能点 89 个，MVP 覆盖 `51/51`；`F-EVO-002` 已从
  “尚无测试的功能点”列表消失（其余 23 个 `[V2]` / `[后续]` 功能点按既有基线尚无测试，
  `--all` 因此仍返回退出码 1，与 `origin/main` 基线一致）。
- `python3 tools/acceptance_matrix.py --check`：通过（147 篇记录）。
- `python3 tools/check_health.py`：通过（51 个模块，最大 `org.py` 979 行，上限 1000）。
- 本环境未安装 `ruff` 与 `mypy`，未执行这两项检查，不伪造结果。

## 6. 边界

自我改进提案是纯确定性的记录动作，不调用模型、不消耗预算、不写录制新字段，也不立即改变角色
的工作说明、工具使用习惯、权限、预算或汇报关系；不实现 `F-EVO-003` ～ `F-EVO-006` 的回归门禁、
进化边界、版本历史回滚与冻结进化，也不提供 HTTP 查询端点。回放与对比按动作执行重建同一份
提案库；录制格式维持 `version=1`。
