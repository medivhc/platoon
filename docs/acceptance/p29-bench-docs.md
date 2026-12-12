# P29 基准与文档一致性迭代验收

- 分支：`p29-bench-docs`（基于 `origin/main@8b60071`，含 W28 / W81，不修改 `main`）
- 日期：2026-12-13
- 环境：Linux 5.15 x86_64；CPU 12th Gen Intel i7-12700（20 逻辑核）；
  Python 3.12.16（uv）；pyyaml + scripted 模型
- 结论：**通过**。基准已复跑并写入 `docs/benchmarks.md`；README / 用户指南 / CHANGELOG 的
  测试计数与功能点数已对齐；新增 3 条组织角色 CLI 用户旅程。未修改 `src/` 产品行为。

## 1. 基准复跑

入口与历史基线一致：

```bash
python -m tests.bench --suite all --repeat 50
```

`docs/benchmarks.md` 第 6 节已更新为本次 `8b60071` 的实测数字（环境、spec、决策、pipeline、
端到端四组表格）。与 2026-12-12 的 `a2ec974` 基线相比：

| 场景 | 历史 | 本次 | 结论 |
| --- | ---: | ---: | --- |
| `spec/load` roles=50 | 7.14ms | 7.41ms | 噪声内 |
| `decision/build-messages` large | 19.4µs | 19.0µs | 噪声内 |
| `pipeline/snapshot-publish` warm 1000 | 0.129ms | 0.134ms | 噪声内 |
| `e2e/launch` roles=8 | 3.05ms | 3.38ms | 噪声内 |
| `e2e/task-direct` | 0.105ms | 0.391ms | **3.7× 变慢** |
| `e2e/task-pm` | 0.251ms | 1.263ms | **5.0× 变慢** |
| `e2e/task-throughput` | 0.161ms/task（约 6179 tasks/s） | 1.763ms/task（约 507 tasks/s） | **约 12× 变慢** |

为区分环境抖动与真实退化，另外在同一台机器、同一时段用 W81 合入前的 `95c1557` 复跑端到端
套件：

| 场景 | `95c1557` | `8b60071` | 变化 |
| --- | ---: | ---: | ---: |
| `task-direct` 中位 / p95 | 0.118 / 0.144ms | 0.419 / 2.772ms | 3.5× |
| `task-pm` 中位 / p95 | 0.296 / 0.331ms | 0.591 / 1.778ms | 2.0× |
| `task-throughput` 单任务中位 | 0.179ms（约 5596 tasks/s） | 1.741ms（约 575 tasks/s） | 9.7× |
| `launch` 1 / 8 角色 | 1.69 / 3.33ms | 1.81 / 3.38ms | 噪声内 |

根因与建议已写入 `docs/benchmarks.md` 6.5：W81 的 `Org.submit` / `cancel` / `takeover` /
`publish` 每次都通过 `MemberRegistry._transaction()` 全量重写 `record_dir/members.json`（审计
日志随任务增长），连续任务因此退化为约 O(N²)。本分支不修改产品行为，只记录为已知问题，
建议后续改为追加式审计日志或批量合并写盘。

## 2. 文档一致性

| 文件 | 项 | 修改前 | 修改后 |
| --- | --- | --- | --- |
| `README.md` | 全量测试 | `313 passed, 4 skipped` | `317 passed, 4 skipped` |
| `docs/USER-GUIDE.md` | 全量测试 | `313 passed, 4 skipped` | `317 passed, 4 skipped` |
| `docs/USER-GUIDE.md` | MVP 功能点 | 44 个 | 49 个 |
| `CHANGELOG.md` | 路线图功能点 | MVP 44 | MVP 49 |
| `CHANGELOG.md` | P29 变更 | — | 测试 / 文档两条 Unreleased 记录 |

功能点总数仍为 83（MVP 49、V2 27、后续 7），与 `tools/check_trace.py` 输出一致；版本仍为
`1.0.0`，三处来源一致。

## 3. 组织角色 CLI 用户旅程

新增在 `tests/acceptance/test_user_journey_pack.py`，全部通过安装后的 `platoon` 子进程与
临时 `record_dir` 工作，不 import 内部模块：

1. `test_membership_roles_and_permissions_journey`：`permissions` 权限矩阵、`members` 名册；
   member 邀请与 admin 改角色都返回 `permission_denied`（退出码 2）且不产生副作用；admin 可
   邀请普通成员，但不能邀请 owner。
2. `test_invite_accept_role_change_and_remove_journey`：邀请 → 待接受列表 → 接受 → owner 提升
   角色 → admin 移除；撤销后的邀请不能再接受（`invitation_not_pending`）。
3. `test_audit_cli_traces_membership_actions`：审计条目字段完整、`seq` 递增；可按动作、结果、
   目标与 `--limit` 过滤；member 读取审计返回 `permission_denied`。

覆盖 `F-MEMBER-001` ～ `F-MEMBER-005`。

## 4. 验证证据

```text
$ uv run --extra dev -p 3.12 pytest tests/ -q
317 passed, 4 skipped in 27.29s

$ uv run --extra dev -p 3.12 ruff check .
All checks passed!

$ uv run --extra dev -p 3.12 ruff format --check .
176 files already formatted

$ uv run --extra dev -p 3.12 mypy
Success: no issues found in 40 source files

$ uv run --extra dev -p 3.12 python tools/check_trace.py
功能点 83 个，其中 MVP 49 个；已有测试覆盖的 MVP：49/49

$ uv run --extra dev -p 3.12 python tools/check_version.py
version: 1.0.0
sources: pyproject.toml, src/platoon/__init__.py, CHANGELOG.md

$ uv run --extra dev -p 3.12 python -m build
Successfully built platoon-1.0.0.tar.gz and platoon-1.0.0-py3-none-any.whl

$ uv run --extra dev -p 3.12 python scripts/verify_release.py --json
{"ok": true, "version": "1.0.0", ...}
```

## 5. 兼容性

- 未修改 `src/`、`FEATURES.md`、CLI 行为、输出格式或退出码。
- 仅新增测试、刷新文档与基准数字；`main` 未被修改。
