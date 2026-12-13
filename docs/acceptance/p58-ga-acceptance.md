# P58 GA 验收边界加固：成员流 / 审批流 / 回放稳定性

- 分支：`p58-ga-acceptance`
- 基线：`origin/main@2793cf7`（P56 发布运维补齐已合入）
- 日期：2026-12-13
- 范围：只加固 `scripts/members_e2e.py`、`scripts/journey_e2e.py`、
  `scripts/e2e_release.py` 三条 GA 验收脚本及其 acceptance 回归，不改变 CLI/API 契约。

## 1. 边界矩阵

| 脚本 | 用户路径 | 新增边界 | 期望 |
| --- | --- | --- | --- |
| `members_e2e.py` | 成员流 | 重复邀请已存在成员 | 退出 2，`member_exists`，既有成员角色不变 |
| | | 邀请非法角色 / `--ttl 0` | 退出 2，argparse 明确提示，无 traceback |
| | | 未知成员改角色 / 非法角色值 | 退出 2，`member_not_found` / `invalid choice` |
| | | 分页越界 offset、无命中查询 | 空页但保留 `total`，`next_offset=null` |
| | | HTTP 负数 limit、越界 offset | `400 invalid_request` / `200` 空页 |
| | | 重复撤销、撤销未知 token | 退出 2，`invitation_not_pending` / `invitation_not_found` |
| `journey_e2e.py` | 审批流 | t2 状态事件 | 固定为 `accepted → running → delivered → running → delivered → succeeded` |
| | | 审批参与者 | t1 `human`、t2 `pm → dev`，仅一次 submit 人类操作 |
| | | `t2` 子集回放 | `verified=true` 且 `rejections=1`、最终产物保留 |
| | | 回放未知任务 | 退出 2，`unknown_task`，无 traceback |
| `e2e_release.py` | 回放稳定性 | 同一录制重复回放 | 两次 `tasks/messages/events/actions` 完全一致 |
| | | 缺失录制文件 | 退出 1，`cli_error`，无 traceback |
| | | 结构缺失录制（仅 `version`） | 退出 2，`invalid_recording`，指出缺少 `messages` |
| | | 空录制 | 退出 2，`invalid_recording`，指出不是合法 JSON |
| | | 未知任务过滤 | 退出 2，`unknown_task`，无 traceback |

## 2. 成员流

`scripts/members_e2e.py` 仍保持 8 个阶段（`prepare → serve → invite → accept → role →
paging → states → stop`），新增断言折叠进现有阶段，报告新增“邀请边界”“角色边界”
“分页边界”“撤销边界”四行证据：

```bash
python scripts/members_e2e.py --source \
  --report docs/acceptance/p46-members-e2e.md --json
# 8/8 阶段通过
```

关键证据：重复邀请 `member_exists` 且 bob 仍为 `admin`；非法角色/ttl 均退出 2；
未知成员 `member_not_found`；CLI/HTTP 越界 offset 返回空页且 `total=6`；重复撤销
`invitation_not_pending`、未知撤销 `invitation_not_found`。

## 3. 审批流

`scripts/journey_e2e.py` 把审批结果从“有 2 次交付、最后成功”加强为完整事件序列与参与者
核对，并在同一份录制上追加 `platoon replay --task t2` 与未知任务过滤：

```bash
python scripts/journey_e2e.py \
  --report docs/acceptance/p27-user-journey.md --json
# 5/5 阶段通过；approval.events 固定 6 项；
# replay.approval_subset = {tasks: [t2], verified: true, rejections: 1}
# replay.unknown_task = {exit_code: 2, error: unknown_task, traceback: false}
```

## 4. 回放稳定性

`scripts/e2e_release.py` 在原有确定性回放、单任务过滤、随包录制回放、同配置对比之外，
新增 5 条边界检查：

```bash
python scripts/e2e_release.py \
  --report docs/acceptance/p11-release-e2e.md --json
# 15/15 通过（--skip-runtime 为 14/14）
```

重点证据：同一录制连续回放两次，任务签名与消息/事件/人类操作计数完全一致；缺失录制
（`cli_error`，退出 1）、仅含 `version` 的录制（缺少 `messages`）、空文件（非法 JSON）
与未知任务（`unknown_task`）都返回稳定错误码，且 stderr 不出现 traceback。

## 5. 回归与验证

新增/扩展的 acceptance 回归：

- `tests/acceptance/test_e2e_release.py::test_e2e_release_covers_replay_boundaries`
- `tests/acceptance/test_acceptance_script_edges.py::test_members_e2e_writes_failure_report_when_cli_missing`
- `tests/acceptance/test_members_e2e.py`：断言四组新边界证据与报告章节
- `tests/acceptance/test_full_journey.py`：断言审批子集回放与未知任务证据

验证命令与结果：

```bash
PLATOON_PENDING=xfail pytest tests -q
# 561 passed, 4 skipped

ruff check src tests
ruff format --check src tests
mypy
python tools/check_trace.py          # MVP 49/49
python tools/check_version.py        # version: 1.1.0
python tools/check_docs.py --verify-count
```

4 个跳过项为 3 条 Windows/PowerShell 专用用例 + 1 条 `platoon.api` 已存在的自检。

## 6. 说明

- 本条分支从最新 `origin/main` 创建，不修改 `main`，也不触碰在途的 `p57-rc-rehearsal`。
- 只改验收脚本、acceptance 回归与文档；产品行为、退出码与回放格式保持不变。
- 报告：[`p46-members-e2e.md`](p46-members-e2e.md)、
  [`p27-user-journey.md`](p27-user-journey.md)、
  [`p11-release-e2e.md`](p11-release-e2e.md)。
