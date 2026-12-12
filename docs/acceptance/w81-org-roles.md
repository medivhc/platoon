# W-81 组织成员、角色权限、邀请与审计验收记录

- 分支：`w81-org-roles`
- 基线：`origin/main@ccd0b3e`（W-80 发布演练已合入）
- 日期：2026-12-13
- 功能点：`F-MEMBER-001` ～ `F-MEMBER-005`（`FEATURES.md` 第 16 节）

## 交付范围

### 成员声明与默认身份（F-MEMBER-001）

- 组织声明新增可选 `members` 映射：

  ```yaml
  members:
    alice:
      role: owner
      display_name: Alice
    bob:
      role: admin
    carol:
      role: member
  ```

- 成员名不能与角色名冲突；至少需要一个 `owner`。
- 省略 `members` 的旧声明自动补一个 `human` owner，既有组织、录制与命令行为不变。
- `submit` 可带 `actor`，任务快照的 `issuer` 记录实际提交成员；省略时使用第一个 owner。

### 权限矩阵（F-MEMBER-002）

| 动作 | owner | admin | member |
| --- | --- | --- | --- |
| 查看组织 / 成员 | ✓ | ✓ | ✓ |
| 邀请 / 移除非 owner / 管理邀请 | ✓ | ✓ |  |
| 修改成员角色 | ✓ |  |  |
| 组织管理与删除、创建 owner 邀请 | ✓ |  |  |
| 读取审计日志 | ✓ | ✓ |  |
| 提交 / 接管任务、发布、读写知识 | ✓ | ✓ | 提交 / 发布 / 读 |
| 取消任务 | 任意 | 任意 | 仅自己发起的 |

越权操作返回稳定错误码 `permission_denied`，不产生业务副作用，并写一条 `denied` 审计。

### 邀请、移除与角色变更（F-MEMBER-003 / 004）

- `invite` 生成不可猜测的 `inv_...` token，可指定角色与有效期；token 本身是接受凭证。
- 重复成员、重复待接受邀请、过期 token、已接受/已撤销 token 都以稳定错误码拒绝。
- 只有 owner 可以创建 owner 邀请；admin 可以管理邀请但不能修改角色或移除 owner。
- 支持 `remove` 与 `set_role`；任何操作都不能移除或降级最后一个 owner（`last_owner`）。

### 审计日志（F-MEMBER-005）

- 追加式条目包含 `seq`、`at`、`actor`、`action`、`target`、`outcome`、`detail`。
- 覆盖组织启动、成员管理、邀请、任务提交/取消/接管、频道发布。
- 可按动作、成员、目标、结果、ISO 时间和数量（最近 N 条）查询；仅 owner/admin 可读。
- 成员、邀请与审计持久化到 `record_dir/members.json`，原子替换，并用 `.lock` + `fcntl`
  在 POSIX 上串行化并发命令；再次启动会按文件指纹重新加载。

## API 与 CLI

Python API（`Org`）：

```python
org.members(actor="alice")
org.whoami(actor="alice")
org.invite_member("dave", "member", actor="bob", ttl_seconds=3600)
org.accept_invitation("inv_...", actor="dave")
org.revoke_invitation("inv_...", actor="bob")
org.remove_member("carol", actor="bob")
org.set_member_role("bob", "admin", actor="alice")
org.invitations(actor="alice", status="pending")
org.audit_log(actor="alice", action="member.invite", outcome="ok", limit=10)
org.permission_matrix(actor="alice")
```

CLI（无需启动组织）：

```bash
platoon members org.yaml --record-dir recordings --json
platoon invite org.yaml dave --role member --as alice --record-dir recordings --json
platoon accept org.yaml inv_xxx --record-dir recordings --json
platoon invitations org.yaml --status pending --record-dir recordings --json
platoon revoke org.yaml inv_xxx --as alice --record-dir recordings --json
platoon remove org.yaml carol --as bob --record-dir recordings --json
platoon role org.yaml bob admin --as alice --record-dir recordings --json
platoon audit org.yaml --as alice --action member.invite --limit 10 --json
platoon permissions org.yaml --json
```

交互式 shell 新增 `whoami`、`members`、`member`、`invite`、`invitations`、`accept`、`revoke`、
`remove`、`role`、`permissions`、`audit` 与 `su <member>`；`run --as <member>` 可直接以指定成员进入。

## 验证证据

```text
$ uv run --extra dev -p 3.13 python -m pytest -q
302 passed, 4 skipped in 15.87s

$ uv run --extra dev -p 3.11 python -m pytest \
    tests/unit/test_membership.py tests/e2e/test_members.py tests/cli/test_cli_members.py -q
34 passed in 0.77s

$ uv run --extra dev -p 3.12 python -m pytest \
    tests/unit/test_membership.py tests/e2e/test_members.py tests/cli/test_cli_members.py -q
34 passed in 0.78s

$ uv run --extra dev -p 3.13 ruff check src tests tools
All checks passed!

$ uv run --extra dev -p 3.13 ruff format --check src tests tools
94 files already formatted

$ uv run --extra dev -p 3.13 mypy src tests/e2e/harness tools
Success: no issues found in 40 source files

$ uv run --extra dev -p 3.13 python tools/check_trace.py
功能点 83 个，其中 MVP 49 个；已有测试覆盖的 MVP：49/49

$ uv run --extra dev -p 3.13 python tools/check_version.py
version: 1.0.0
sources: pyproject.toml, src/platoon/__init__.py, CHANGELOG.md
```

跳过项仍为既有的 3 个 Windows/PowerShell 用例与 1 个 harness 自检用例，与 W-81 无关。

### P28 合并后复验（2026-12-13）

`w81-org-roles` 已 rebase 到 `origin/main@4d7bfd2`（包含 P28 用户旅程硬化）。冲突集中在
`README.md`、`docs/USER-GUIDE.md` 与 `src/platoon/cli.py`，按“保留成员权限命令 + 保留
`approvals` / 审批提示 / 回放计数”的方式合并。

bench 失败根因是 `bench_pipeline` 把 `Org.record_dir` 固定到
`/tmp/platoon-bench-org-snapshot`。W-81 的 `Org` 会在该目录写入 `members.json`，遗留状态或
其他用户的文件权限会污染下一次基准，连带影响 pipeline 覆盖与 CLI 输出两个 smoke 用例。
修复方式：每次 benchmark run 使用独立的 `TemporaryDirectory`，每个样本再分配独立子目录，
并在 `tests/bench/test_bench_smoke.py` 增加“遗留损坏成员状态不影响基准”的回归用例。

```text
$ PLATOON_PENDING=xfail .venv/bin/python -m pytest -q
313 passed, 4 skipped in 25.15s

$ PLATOON_PENDING=xfail .venv/bin/python -m pytest tests/bench/test_bench_smoke.py -q
8 passed in 0.21s
```

其中两个 bench smoke 用例已专门复验：
`test_pipeline_benchmark_covers_dispatch_actions_state_and_recording` 与
`test_cli_writes_markdown_and_json_outputs` 均通过。

## 兼容性说明

- 未声明 `members` 的组织仍有 owner `human`；所有旧测试与录制回放保持通过。
- 录制中的人类操作 payload 未增加 `actor`，避免回放/对比的 payload 校验分叉。
- 回放以默认 owner 执行人类操作；审计日志会记录回放动作，但回放/对比不比较审计内容。
- `members.json` 是新状态文件；测试与示例均使用独立临时 `record_dir`，不污染仓库。
