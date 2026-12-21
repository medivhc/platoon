# P109 · 平级协作请求（F-COLLAB-001）（`p107-next`）

- 分支：`p107-next`（基于 `origin/main@ca1eb95`，由 `origin/main@786310e` rebase 到最新 `origin/main@92eb658`，文档编号顺延为 P109，独立 worktree，不直接修改 `main`）
- 日期：2026-12-21
- 类型：V2 能力补齐（`FEATURES.md` `F-COLLAB-001` 平级协作请求）
- 范围：不转移任务责任的平级协作请求动作与观察、接受/拒绝/超时拒绝、任务追溯链
  `collaborations`、组织声明 `supervision.collab_timeout_s`、录制/回放/对比兼容与旧录制归一化

## 1. 能力与契约

`F-COLLAB-001` 之前只有一句行为描述、没有实现与测试；本轮按 spec-driven TDD 先补明确
外部契约（`FEATURES.md` 与 `docs/specs/collab-scenarios.md`），再写失败 e2e，然后做最小实现：

- 发起方在未结束的当前任务中执行 `collab_request {to, ask}`：`to` 可为组织内任一其他
  agent（可跨部门，不要求直接下级），`ask` 必须是非空字符串；不创建子任务、不转移任务
  执行方与状态，成功返回 `action_result(ok=True, result={"request": <请求快照>})`。
- 请求快照字段固定为 `id`（`c1`、`c2`…）/ `task` / `from` / `to` / `ask` / `status` /
  `response` / `reason` / `timeout_s`；`status` 为 `pending` / `accepted` / `rejected`，
  拒绝原因 `declined`（对方拒绝）或 `timeout`（超时）。
- 发起任务的快照新增 `collaborations` 列表，按创建顺序记录该任务的协作请求与最新结果，
  作为任务追溯链的一部分；HTTP 契约快照与 e2e `TASK_FIELDS` 同步闭合字段。
- 被请求方收到 `collab_requested`，用 `collab_respond {decision, response?}` 接受或拒绝；
  发起方收到 `collab_answered`（超时拒绝也经同一观察送达）。`collab_respond` 只作用于触发
  当前轮次的那条请求，被拒绝方自己的任务与 `collaborations` 不受影响。
- 超时由 `supervision.collab_timeout_s`（正数秒，默认 `30.0`）控制；超时未答复自动转为
  `rejected` / `reason="timeout"` / `response=null` 并通知发起方。声明里该字段非正数或类型
  非法时按 `invalid_org_spec` 拒绝启动。
- 校验无副作用：未知目标 `unknown_agent`；请求自己、空白/非字符串 `ask`、非法 `decision`
  或非字符串 `response` 返回 `invalid_request`；无当前未结束任务、当前轮次没有待答复请求、
  请求已答复或已超时返回 `invalid_state`；失败不创建请求、不改变已有请求状态、不中断后续回合。
- 录制与回放：`collab_requested` / `collab_answered` 写入录制 `messages`；回放按录制里实际
  发生过的超时请求顺序触发超时（逻辑时钟只在空闲时推进到对应截止时间），不依赖墙钟；录制
  终点仍 `pending` 的请求不会被回放凭空判超时；旧录制缺少任务快照 `collaborations` 字段时
  按空列表归一化比较，`compare` 不因新增字段分叉；畸形 `collaborations` 按 `invalid_recording`
  拒绝。

## 2. 用例清单（`tests/e2e/test_collab.py`，13 条）

| 用例 | 验证的行为 |
| --- | --- |
| `test_F_COLLAB_001_a_peer_accepts_and_result_appears_in_task_trace` | dev 接受请求，答复写入请求与发起任务 `collaborations`；发起方仍为 pm、无子任务并成功交付 |
| `test_F_COLLAB_001_b_peer_rejection_is_recorded_and_initiator_keeps_responsibility` | dev 拒绝，`reason=declined` 与答复文本保留；pm 仍可完成任务 |
| `test_F_COLLAB_001_c_unanswered_request_times_out_as_rejected` | 压短 `collab_timeout_s`，无答复自动 `rejected/timeout/response=null`，pm 收到 `collab_answered` 并可继续 |
| `test_F_COLLAB_001_d_requests_can_target_any_other_agent` | 向非直接下级/跨角色 qa 发起请求成功，`response` 可缺省为 `null` |
| `test_F_COLLAB_001_e_collab_does_not_touch_responders_own_task` | dev 自己的执行中任务状态、执行方、子任务与 `collaborations` 均不被协作请求改动 |
| `test_F_COLLAB_001_f_invalid_request_params_are_rejected_without_side_effects` | 向自己/空白 ask/非字符串 ask 返回 `invalid_request`，未知角色 `unknown_agent`；无待答复请求答复返回 `invalid_state`，仅一条合法请求生效 |
| `test_F_COLLAB_001_g_invalid_or_duplicate_response_keeps_request_pending` | 非法 decision/非字符串 response 不消耗请求，随后合法接受成功；重复答复返回 `invalid_state` |
| `test_F_COLLAB_001_h_recording_replays_collaboration_and_timeout` | 接受、拒绝、超时混合运行导出后回放与 `compare`，消息计数、协作快照与差异均一致 |
| `test_F_COLLAB_001_i_old_recording_without_collaborations_still_replays` | 剔除 `collaborations` 的旧录制可回放并归一化为 `[]`，`compare` 无差异 |
| `test_F_COLLAB_001_j_malformed_collaborations_in_recording_are_rejected` | 非列表/未知状态的 `collaborations` 按 `invalid_recording` 拒绝 |
| `test_F_COLLAB_001_k_replay_preserves_order_of_staggered_timeouts` | 第一次超时后发起的新请求在录制/回放中的消息顺序保持 `c1 requested/answered → c2 requested/answered` |
| `test_F_COLLAB_001_l_non_positive_collab_timeout_in_spec_is_rejected` | `collab_timeout_s` 为 `0` / 负数 / 字符串 / 布尔均按 `invalid_org_spec` 拒绝 |
| `test_F_COLLAB_001_m_pending_request_at_export_does_not_time_out_on_replay` | 导出时仍 `pending` 的请求回放后保持 `pending`，不产生录制外的超时消息，`compare` 无差异 |

## 3. 实现改动

- 新增 `src/platoon/collab.py`：`CollabRequest` 快照与 `CollabTable` 状态/截止时间表；内部
  deadline 不进入对外快照。
- `spec.py` 增加 `SupervisionSpec.collab_timeout_s`（默认 `30.0`）与正数校验。
- `task.py` 任务新增 `collaborations` 追溯列表及添加/更新方法；`ids.py` 增加 `c<序号>` 生成器。
- `actions.py` 增加 `collab_request` / `collab_respond` 无副作用校验与动作执行；`errors.py`
  增加 `COLLAB_STATUSES` 与动作名；`llm.py` 更新决策协议；`agent.py` 保留触发轮次的请求 ID，
  且 `collab_requested` 不把发起方任务当成本轮任务。
- `org.py` 接入协作表、真实时钟超时检查、回放按录制超时顺序触发；`recorder.py` 增加任务
  `collaborations` 结构校验（缺省兼容旧录制）；`replay.py` / `compare.py` 归一化旧消息并传递
  录制超时顺序。
- 契约同步：`tests/contract/http_api_snapshot.json` 的 `task` 闭合字段与新增 `collaboration`
  定义、`tests/contract/conftest.py` 假组织、`tests/contract/test_http_api_contract.py` 与
  `tests/e2e/test_contract.py` 的 `TASK_FIELDS`。

## 4. 真实执行结果

定向测试（独占运行）：

```bash
export PATH=/home/appen/.local/bin:$PATH
PYTHONPATH=src .venv/bin/python -m pytest tests/e2e/test_collab.py -q
# 13 passed in 0.95s
PYTHONPATH=src .venv/bin/python -m pytest   tests/e2e/test_contract.py tests/contract tests/e2e/test_rec.py   tests/e2e/test_rec_compare.py tests/e2e/test_task_priority.py   tests/e2e/test_rec_stability.py -q
# 156 passed in 23.96s
```

反向自查一：临时把 `actions.py` 的“请求自己”校验绕过，再跑
`test_F_COLLAB_001_f_invalid_request_params_are_rejected_without_side_effects`，结果为
`1 failed`（`At index 0 diff: (True, None) != (False, 'invalid_request')`），随后恢复源码；
反向自查二：临时让 `org.py` 的 `_fire_replay_timeout` 直接返回，再跑
`test_F_COLLAB_001_h_recording_replays_collaboration_and_timeout`，结果为 `1 failed`
（`replay_diverged`：回放未到达录制终点），随后恢复源码，确认回放超时分支真实生效。

全量测试（串行独占，最终结果）：

```text
942 passed, 6 skipped，EXIT=0，948 条收集（main 基线 929 + 本轮 13 条）
```

- `python tools/check_trace.py --all`：`F-COLLAB-001` 从“尚无测试的功能点”列表消失；
  功能点 89 个，MVP 覆盖仍为 `51/51`。
- `python tools/acceptance_matrix.py --check` 与 `python tools/check_docs.py --verify-count`
  通过（验收矩阵纳入本记录并同步当前基线计数）。
