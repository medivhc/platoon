# P110 · 经验沉淀（F-EVO-001）

- 分支：`p109-next`（基于 `origin/main@3370c8d`，由 `origin/main@92eb658` rebase 顺延编号为 P110）
- 日期：2026-12-21
- 类型：能力补齐（FEATURES.md `F-EVO-001`，此前标记为 `[V2]` 且无实现、无测试）
- 范围：确定性经验沉淀、按 agent 隔离的经验库查询、同类任务决策上下文引用、CLI shell 查询、回放/对比重建与文档同步
- 功能点：`F-EVO-001` 经验沉淀 [V2]

## 1. 能力说明

新增独立模块 `src/platoon/experience.py`（`ExperienceBook`），由任务状态转换确定性触发沉淀，
不新增模型调用、不消耗预算，也不改变录制格式与版本：

| 触发点 | 经验 `kind` | `reason` | 说明 |
| --- | --- | --- | --- |
| `TaskTable.transition(id, "succeeded")`（验收通过或成功交付给人类） | `success` | `null` | 含人工 `takeover deliver` 等成功转换 |
| `TaskTable.reject(id, reason, max_rejections=...)`（交付被打回） | `rejection` | 打回原因 | 超限降级前先沉淀该次打回 |
| `TaskTable.fail(id, reason)`（交付失败、预算耗尽、无效输出、失联、违规暂停、崩溃、模型不可用等） | `failure` | `failure_reason` | 所有失败路径都经该入口 |
| `cancel`（含组织停止时的被动取消） | — | — | 不沉淀 |

经验写入任务执行方（`assignee`）自己的经验库。每条经验包含：

- `id`：全组织按沉淀顺序递增，`e1`、`e2`…；
- `agent`：经验所属角色；
- `task`：来源任务 ID；
- `kind`：`success` / `rejection` / `failure`；
- `goal` / `acceptance`：来源任务的目标与验收标准；
- `reason`：打回或失败原因，成功为 `null`；
- `summary`：确定性中文摘要（不引入时间戳或随机内容）：
  - 成功：`任务 <task> 成功完成：<goal>`；
  - 打回 / 失败：`任务 <task> 被打回（<reason>）：<goal>` / `任务 <task> 失败（<reason>）：<goal>`，
    `reason` 缺失时写 `未说明原因`。

### 查询接口

- `org.experiences(agent=None)`：返回按沉淀顺序排列的深拷贝列表；不传 `agent` 返回全部经验；
  未知角色抛 `PlatoonError(code="unknown_agent")`。数据随 `Org._publish_snapshot()` 发布到
  快照，查询读取快照副本，线程安全；修改返回的列表或条目不会影响组织中的经验库。
- 交互式 shell 新增 `experiences <agent>`（同步 `_HELP`）：输出与 `org.experiences(agent)` 一致，
  `--json` 输出机器可读 JSON；缺少角色参数时输出 `cli_error` 用法提示且 shell 不退出。
- 本轮不新增 HTTP 路由，也不新增错误码（复用已有 `unknown_agent` 与 `cli_error`）。

### 决策上下文引用

- `AgentRunner._llm_turn` 在非脚本模型决策时按当前任务目标取该 agent 的匹配经验，传给
  `DecisionLoop.build_messages(experiences=...)`。
- 关键词：把文本转小写后，取 ASCII 字母数字词（长度至少 2）与连续汉字的二元组（单个汉字取该字
  本身）；当前任务目标与经验 `goal` 的关键词集合交集非空即视为同类任务。
- 仅匹配该 agent 自己的经验，按最近沉淀优先最多取 3 条；非空时在决策消息中追加“历史经验：”
  段落，每条形如 `- [成功|打回|失败] <summary>（来自任务 <task>）`；没有匹配经验时不添加该段落，
  消息保持原样。
- 脚本模型不读取上下文，但任务状态转换同样沉淀经验。

### 回放与对比

经验库不写入录制；回放与对比由任务状态转换确定性地重建同一份经验库。录制格式保持 `version=1`
且不要求新增字段，旧录制无需迁移。

## 2. 契约与边界

| 入口 / 场景 | 预期 |
| --- | --- |
| `org.experiences()`（新组织） | 返回 `[]`；每个已声明角色 `org.experiences(name)` 返回 `[]` |
| `org.experiences("nobody")` | 抛 `unknown_agent` |
| 经验条目字段 | 恰为 `id` / `agent` / `task` / `kind` / `goal` / `acceptance` / `reason` / `summary`，`kind` 属于 `{"success", "rejection", "failure"}` |
| 返回副本 | 修改返回列表或条目字段不改变组织内的经验库 |
| 无匹配经验的任务 | 模型消息中不含“历史经验：”段落，与旧行为一致 |
| 脚本模型 | 不读取决策上下文，但成功/打回/失败同样沉淀 |
| 录制 / 回放 / 对比 | `version == 1`；回放得到相同经验列表且不调用模型；`compare` 无差异 |

本轮只实现 `F-EVO-001` 经验沉淀及其查询、引用与重建；不实现 `F-EVO-002` ～ `F-EVO-006`
（自我改进提案、回归门禁、进化边界、版本历史与回滚、冻结进化），不新增模型调用、不改变录制
格式、HTTP 路由、错误码目录、依赖或版本号，不创建 tag。

## 3. 测试与自查

契约与场景先行：先更新 `FEATURES.md` 的 `F-EVO-001` 契约、`F-EVO-001` / `F-CLI-004` 命令清单
与 `docs/specs/evo-scenarios.md`（`F-EVO-001-a` ～ `i`），再补失败测试，确认红灯后实现。

新增用例共 10 条：

| 用例 | 场景 | 关键断言 |
| --- | --- | --- |
| `tests/e2e/test_evo_experience.py::test_F_EVO_001_a_rejection_and_success_are_recorded_with_source_task` | F-EVO-001-a | `dev` 被打回后重做验收通过，依次沉淀 `rejection` / `success`，`e1` / `e2`、来源任务 ID、原因与摘要正确，`pm` / `qa` 经验库为空 |
| `tests/e2e/test_evo_experience.py::test_F_EVO_001_b_failure_records_reason` | F-EVO-001-b | 人类直属任务交付失败后沉淀 `failure`，`reason == failure_reason` 且摘要含任务 ID 与原因 |
| `tests/e2e/test_evo_experience.py::test_F_EVO_001_c_budget_failure_also_records_experience` | F-EVO-001-c | 预算耗尽失败同样沉淀 `failure` / `budget_exhausted`，证明挂在统一状态机入口 |
| `tests/e2e/test_evo_experience.py::test_F_EVO_001_d_cancel_is_not_recorded` | F-EVO-001-d | 成功交付沉淀 `success`；汇报进度后被取消的任务不产生经验 |
| `tests/e2e/test_evo_experience.py::test_F_EVO_001_e_libraries_are_isolated_and_returned_as_copies` | F-EVO-001-e | `dev` / `qa` 经验隔离，全部查询按沉淀顺序含两者（`e1`、`e2`）；未知角色 `unknown_agent`；篡改返回值不影响组织 |
| `tests/e2e/test_evo_experience.py::test_F_EVO_001_f_matching_experience_is_injected_into_decision_context` | F-EVO-001-f | FakeLLM 断言首次无“历史经验：”；失败后再做同类任务出现历史经验（含原因与来源任务）；不同目标任务不再注入；经验库三条记录顺序正确 |
| `tests/e2e/test_evo_experience.py::test_F_EVO_001_g_context_keeps_three_recent_experiences_per_agent` | F-EVO-001-g | 连续四次失败后仅注入最近三条（`原因4 > 原因3 > 原因2`），最早一条不出现；`qa` 同类任务不引用 `dev` 经验 |
| `tests/e2e/test_evo_experience.py::test_F_EVO_001_h_replay_and_compare_rebuild_the_same_experiences` | F-EVO-001-h | 导出录制 `version == 1`；回放 `experiences()` 与原运行一致且不调用模型；`compare` 无差异 |
| `tests/e2e/test_contract.py::test_contract_org_experiences_have_the_documented_shape` | F-EVO-001 契约 | 新组织经验库为空；条目字段恰为 `EXPERIENCE_FIELDS` 且 `kind` 合法；未知角色 `unknown_agent` |
| `tests/cli/test_cli_features.py::test_shell_experiences_query_delegates_to_the_api` | F-EVO-001-i | shell `experiences dev` 输出 JSON 条目；缺参输出 `cli_error` 与 `experiences <agent>` 提示且 shell 继续可用 |

另外 `tests/e2e/harness/harness.py` 的 `OrgHandle` 协议新增 `experiences(agent=None)` 契约说明。

反向自查记录（临时修改后均用 `git checkout --` 恢复并确认工作区干净）：

- 反向自查一（禁用沉淀）：将 `TaskTable` 的经验钩子临时置空，运行
  `tests/e2e/test_evo_experience.py tests/e2e/test_contract.py::test_contract_org_experiences_have_the_documented_shape`：
  `9 failed in 0.09s`（8 条 e2e + 1 条契约形状全部失败），确认断言依赖真实状态机沉淀。
- 反向自查二（禁用注入）：将 `AgentRunner._llm_turn` 的 `experiences` 临时置空，运行
  `tests/e2e/test_evo_experience.py`：`2 failed, 6 passed in 0.12s`（`test_F_EVO_001_f/g` 失败），
  确认决策上下文引用断言打在真实注入路径上。
- 反向自查三（禁用匹配）：让 `ExperienceBook.matching` 直接返回空列表，运行
  `tests/e2e/test_evo_experience.py`：`2 failed, 6 passed in 0.11s`（`test_F_EVO_001_f/g` 失败），
  确认关键词匹配真实生效。

定向回归：

```text
PYTHONPATH=src ... python -m pytest \
  tests/e2e/test_agent.py tests/e2e/test_rec.py tests/e2e/test_rec_stability.py \
  tests/e2e/test_life_idle.py tests/e2e/test_comm_state_budget.py tests/cli -q
386 passed, 1 skipped in 26.78s
```

（新增测试与相关契约首次定向运行：`tests/e2e/test_evo_experience.py tests/e2e/test_contract.py
tests/cli/test_cli_features.py`，`40 passed in 0.72s`。）

实现位置：`src/platoon/experience.py`（经验库、关键词匹配与摘要）、`src/platoon/task.py`
（状态转换沉淀钩子）、`src/platoon/org.py`（持有经验库、快照发布与 `experiences()`）、
`src/platoon/agent.py`（决策时取匹配经验）、`src/platoon/llm.py`（“历史经验：”注入）、
`src/platoon/cli_shell.py` / `src/platoon/cli_common.py`（shell 查询与帮助）。

## 4. 文档与示例同步

- `FEATURES.md`：补全 `F-EVO-001` 对外行为契约，并在 `F-CLI-004` 查询命令清单加入
  `experiences <agent>`。
- `docs/specs/evo-scenarios.md`：新增 `F-EVO-001-a` ～ `i` 的 Given / When / Then 场景；
  `docs/specs/cli-scenarios.md` 的 shell 查询场景同步加入 `experiences <agent>`。
- `docs/USER-GUIDE.md`：`OrgHandle` 方法表加入 `experiences(agent=None)`，命令行 shell 清单加入
  `experiences`，新增 8.4 经验沉淀说明并在能力边界补充该能力，计数同步为 `952 passed, 6 skipped`。
- `README.md`、`CHANGELOG.md`、`docs/ROADMAP.md`：同步当前计数、P110 验收索引/分节与变更条目。
- `docs/acceptance/INDEX.md`：运行 `python tools/acceptance_matrix.py --write` 重新生成验收矩阵。
- `docs/CLI-REFERENCE.md`：未新增顶层子命令（`experiences` 是交互式 shell 命令），自动生成参考
  保持不变并通过 `tools/cli_reference.py --check`。

## 5. 最终验证结果（2026-12-21）

- 全量测试（独占执行）：
  `PYTHONPATH=src uv run --no-sync -p 3.12 python -m pytest tests/ -q`：
  `952 passed, 6 skipped in 105.18s (0:01:45)`（958 条收集）。
- `PYTHONPATH=src uv run --no-sync -p 3.12 python tools/check_docs.py --verify-count`：通过
  （18 个子命令，测试计数 `952 passed / 6 skipped`）。
- `python3 tools/check_cli_examples.py`：通过（18 个子命令、34 条子命令示例、9 条顶层示例）。
- `python3 tools/cli_reference.py --check`：通过。
- `python3 tools/check_trace.py --all`：功能点 89 个，MVP 覆盖 `51/51`；`F-EVO-001` 已从
  “尚无测试的功能点”列表消失（其余 25 个 `[V2]` / `[后续]` 功能点按既有基线尚无测试，
  `--all` 因此仍返回退出码 1，与 `origin/main` 基线一致）。
- `python3 tools/acceptance_matrix.py --check`：通过（146 篇记录）。
- `python3 tools/check_health.py`：通过（49 个模块，最大 `org.py` 1000 行，上限 1000）。
- 本环境未安装 `ruff` 与 `mypy`，未执行这两项检查，不伪造结果。

## 6. 边界

经验沉淀是纯确定性的任务结果索引，不调用模型、不消耗预算、不写录制新字段；不实现
`F-EVO-002` ～ `F-EVO-006` 的进化提案与回滚，也不提供 HTTP 查询端点。回放与对比按任务状态
转换重建同一份经验库；录制格式维持 `version=1`。
