# P110 · 按能力找人（F-COLLAB-002）（`p110-next`）

- 分支：`p110-next`（基于 `origin/main@3370c8d`，独立 worktree，不直接修改 `main`）
- 日期：2026-12-21
- 类型：V2 能力补齐（`FEATURES.md` `F-COLLAB-002` 按能力找人）
- 范围：角色可选 `capabilities` 能力标签声明与校验、`collab_request {capability, ask}`
  候选发现与确定性排序、`no_capable_agent` 错误码、任务 `collaborations` 追溯、录制回放对比
  与旧录制兼容

## 1. 能力与契约

`F-COLLAB-002` 此前只有一句行为描述；本轮按 spec-driven TDD 先补明确外部契约
（`FEATURES.md` 与 `docs/specs/collab-scenarios.md`），再写失败 e2e，然后做最小实现：

- 角色声明新增可选 `capabilities` 列表：默认空；非列表、空字符串、非字符串条目或重复标签
  按 `invalid_org_spec` 拒绝并指出 `roles.<name>.capabilities`。`OrgSpec.to_dict()` 只在非空时
  输出该字段，保持旧录制的组织声明形状不变。
- 发起方在未结束的当前任务中可执行 `collab_request {capability, ask}`：`capability` 必填且为
  非空字符串，`ask` 必填且为非空字符串；与显式 `to` 二选一互斥，同时给出或都未给出返回
  `invalid_request`。没有未结束的当前任务返回 `invalid_state`，被拒绝的动作不创建请求、不改变
  已有请求状态，也不中断后续回合。
- 候选必须声明该能力、不是发起方自己，且当前可用：不处于 `suspended` / `exited`，也未失联
  （包括 `hang` 后尚未被监督者标记的挂起状态）。候选按：
  1. 当前 `accepted` / `running` 任务数更少者优先；
  2. 数量相同时待命（`standby`）优先于激活（`active`）；
  3. 成功任务数（`succeeded`）多者优先；
  4. 累计打回次数（所有被分配任务 `rejections` 之和）少者优先；
  5. 失败任务数（`failed`）少者优先；
  6. 角色名升序兜底。
  排序只依赖任务表统计、agent 状态与角色声明，不依赖墙钟，保证回放确定性。
- 成功返回 `action_result(ok=True, result={"request": <请求快照>, "capability": <能力>,
  "candidates": [<按序候选角色名>]})`，只在第一候选与现有 `collab_requested` 观察之间投递，
  请求快照字段与 F-COLLAB-001 完全相同（`to` 为选中候选），并写入发起任务 `collaborations`。
  没有可用候选返回 `ok=False, error="no_capable_agent"`。
- 录制保留角色声明的非空 `capabilities`；回放与对比从同一组织声明与任务/agent 状态重建候选
  排序，确定性地选中同一候选并还原请求快照；缺少 `capabilities` 的旧录制按空能力兼容，
  畸形能力声明按 `invalid_recording` 拒绝。
- 新错误码 `no_capable_agent`（分类 `task`、退出码 `2`）同步错误码目录、
  `docs/USER-GUIDE.md` 6.6/7.3/7.4、错误提示、`tests/contract/http_api_snapshot.json` 与
  `tests/contract/cli_http_boundary_snapshot.json`；`llm.py` 动作协议同步支持
  `collab_request {capability, ask}`。

## 2. 用例清单（`tests/e2e/test_collab_capability.py`，22 条）

| 用例 | 验证的行为 |
| --- | --- |
| `test_F_COLLAB_002_a_capability_request_selects_candidate_and_records_trace` | 按能力选中 dev 并返回 `capability` / `candidates`，只通知 dev，请求进入任务追溯且 pm 保持责任 |
| `test_F_COLLAB_002_b_idle_candidate_ranks_before_busy_candidate` | dev 执行中、qa 待命时 qa 排在 dev 前并接收请求，双方任务状态与追溯链不变 |
| `test_F_COLLAB_002_c_more_successful_tasks_rank_higher` | qa 名字靠后但成功任务更多，排序压过 dev |
| `test_F_COLLAB_002_c_fewer_rejections_rank_higher` | 成功数相同时累计打回更少的 qa 压过名字靠前的 dev |
| `test_F_COLLAB_002_c_fewer_failed_tasks_rank_higher` | 成功数相同时失败更少的 qa 压过名字靠前的 dev |
| `test_F_COLLAB_002_c_role_name_breaks_ties_deterministically` | 各维度完全相同且 qa 先声明时仍按角色名升序选 dev |
| `test_F_COLLAB_002_d_suspended_candidate_is_excluded` | 违规暂停的 dev 不出现在候选且不被通知，qa 被选中 |
| `test_F_COLLAB_002_d_lost_candidate_is_excluded` | `hang` 失联的 dev 不出现在候选且不被通知，qa 被选中 |
| `test_F_COLLAB_002_d_invalid_or_uncapable_requests_have_no_side_effects` | 无候选 `no_capable_agent`，非法参数 `invalid_request`，无任务 `invalid_state`，仅合法请求生效 |
| `test_F_COLLAB_002_e_invalid_capabilities_are_rejected[...]` × 9 | 能力声明不是列表、空/空白/非字符串条目等按 `invalid_org_spec` 拒绝并指出 `roles.dev.capabilities` |
| `test_F_COLLAB_002_e_roles_without_capabilities_are_not_candidates` | 未声明或声明空能力的角色不会被选中，无候选返回 `no_capable_agent` 且无追溯记录/通知 |
| `test_F_COLLAB_002_f_recording_keeps_capabilities_and_replays_deterministically` | 录制保留非空 `capabilities`、空能力不写字段，回放还原请求快照且 `compare` 无差异 |
| `test_F_COLLAB_002_f_old_recording_without_capabilities_still_replays` | 剔除 `capabilities` 的旧录制仍可回放与对比 |
| `test_F_COLLAB_002_f_malformed_capabilities_in_recording_are_rejected` | 录制中非法 `capabilities` 按 `invalid_recording` 拒绝 |

## 3. 实现改动

- `spec.py`：`RoleSpec.capabilities` 默认空元组；新增 `_validate_capabilities` 校验非空字符串
  列表且不重复；`OrgSpec.to_dict()` 仅非空时输出字段。
- `actions.py`：`ActionContext` 增加角色能力、agent 状态与不可用集合运行期视图；
  `_collab_request` 支持 `to` / `capability` 二选一与返回候选列表；`_rank_capable_agents`
  汇出任务历史统计并按空闲程度、历史表现、角色名排序。
- `agent.py` / `org.py`：向运行时传递角色能力映射与 agent runner 引用；构造动作上下文时读取
  agent 状态、`hang` 挂起与监督者失联标记。
- `errors.py` / `error_hints.py`：新增 `ERR_NO_CAPABLE_AGENT`、错误码目录条目与可执行提示。
- `supervisor.py`：新增 `is_lost` 查询，供能力候选排除失联 agent。
- `llm.py`：决策协议说明补充按能力发起；`collab_request` 必填字段调整为 `ask`，由动作层校验
  `to` / `capability` 与参数并返回稳定 `invalid_request`。
- 测试基础设施与契约：`OrgSpec.role(..., capabilities=...)`、scripted 模型动作说明、
  `ERR_NO_CAPABLE_AGENT` 导出；两份契约快照加入 `no_capable_agent`；生成文档
  `docs/CLI-REFERENCE.md` 同步错误码计数。

## 4. 真实执行结果

定向测试：

```bash
export PATH=/home/appen/.local/bin:$PATH
PYTHONPATH=src uv run --no-sync -p 3.12 python -m pytest tests/e2e/test_collab_capability.py -q
# 22 passed in 0.36s
```

反向自查一：临时把 `_rank_capable_agents` 的历史排序分量（成功/打回/失败）置零，运行
`-k "more_successful or fewer_rejections or fewer_failed"`，结果为 `3 failed, 19 deselected`
（3 条历史排序用例均失败）；恢复源码后 22 条全绿。随后加强用例使历史更优的候选不再依赖
角色名字典序，避免排序退化被名称兜底掩盖。

反向自查二：临时绕过 `suspended` 与失联候选排除逻辑，运行 `-k "suspended or lost"`，
结果为 `2 failed, 20 deselected`（`d_suspended` 与 `d_lost` 均失败）；恢复源码后全绿。

全量测试（串行独占，最终结果）：

```text
uv sync --extra test && PYTHONPATH=src uv run --no-sync -p 3.12 python -m pytest tests/ -q
964 passed, 6 skipped
```

- 970 条收集（main 基线 942 + 本轮 22 条 e2e 用例），无 xfailed。
- `python tools/check_trace.py --all`：`F-COLLAB-002` 从“尚无测试的功能点”列表消失；
  功能点 89 个，MVP 覆盖仍为 `51/51`。
- `python tools/acceptance_matrix.py --write` 更新验收矩阵；
  `python tools/check_docs.py --verify-count` 与 `python tools/cli_reference.py --check` 通过。
