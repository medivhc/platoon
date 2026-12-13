# P44 组织成员、角色权限、邀请与审计验收记录

- 分支：`p44-org-roles`
- 基线：`origin/main@17bd9d5`（P42 CLI 契约已合入）
- 对应 issue：#48（W-81 组织成员、角色权限、邀请与审计，P4）
- 功能点：`F-MEMBER-001` ～ `F-MEMBER-005`（`FEATURES.md` 第 16 节）
- 日期：2026-12-13

## 与 W-81 的关系

issue #48 的核心模型与 API（`src/platoon/membership.py`、`Org` 成员方法、CLI 子命令、
`members.json` 持久化与审计 sidecar）已经随 `w81-org-roles` 合入 main（`8b60071`）。
P44 不重复实现同一套模型，而是在该基线上补齐外部行为约定与回归用例，避免并行线产生
两份语义不同的成员实现。

## 本轮新增

### 邀请 TTL 的查询语义（F-MEMBER-003）

- `Org.invitations(status="expired")` / `platoon invitations --status expired` 无需先调用
  `accept`，即可看到 TTL 已到期的邀请；`status="pending"` 同时排除这些邀请。
- 查询只返回有效状态，不改变持久化状态；`accept` 仍以 `invitation_expired` 拒绝并落盘为
  `expired`，保证既有错误码与审计不变。
- 新增单元用例 `test_expired_invitation_is_reported_by_listing_before_accept`。

### 回归用例

- `test_F_MEMBER_001_c_legacy_org_without_members_gets_human_owner`：未声明 `members` 的旧组织
  自动拥有 owner `human`，`whoami` 与任务 `issuer` 保持兼容。
- `test_F_MEMBER_003_c_accept_requires_the_invited_identity_and_is_audited`：邀请只能由被邀请
  身份接受，越权返回 `permission_denied`，邀请保持 pending 并写 `denied` 审计。
- `test_F_MEMBER_004_c_removed_member_cannot_submit_but_history_is_kept`：移除成员后不能再用原
  身份提交任务，已提交任务与审计历史保留。
- `test_F_MEMBER_005_c_audit_supports_target_outcome_and_since_filters`：审计按目标、结果与
  `since` 查询，非法时间与 `limit` 返回 `invalid_request`。

## 验证证据

```text
$ PLATOON_PENDING=xfail python -m pytest -q
480 passed, 4 skipped

$ python -m pytest tests/unit/test_membership.py tests/e2e/test_members.py tests/cli/test_cli_members.py -q
45 passed

$ ruff check src tests tools
All checks passed!

$ ruff format --check src tests tools
101 files already formatted

$ mypy src tests/e2e/harness tools
Success: no issues found in 40 source files

$ python tools/check_trace.py
功能点 83 个，其中 MVP 49 个；已有测试覆盖的 MVP：49/49

$ python tools/check_version.py
version: 1.0.0
```

跳过项仍为既有的 3 个 Windows/PowerShell 用例与 1 个 harness 自检用例，与 P44 无关。

## 兼容性说明

- 未声明 `members` 的组织仍使用 owner `human`，旧声明、录制与回放行为不变。
- 邀请过期查询不产生新的持久化副作用；`members.json` 版本与审计 sidecar 格式未变。
- 权限矩阵、错误码与 CLI 退出码均未修改。
