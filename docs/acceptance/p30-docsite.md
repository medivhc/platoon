# P30 文档站迭代验收

- 分支：`p30-docsite`（基于 `origin/main@a9b544e`，含 W-80 / W-81，不修改 `main`）
- 日期：2026-12-13
- 环境：Linux x86_64；Python 3.13.5（仓库 `.venv`）；pytest 9.2.0
- 结论：**通过**。文档型变更，未修改 `src/` 产品行为；用户指南新增「组织角色与权限」章节，
  README / 用户指南的测试计数与功能点数已对齐当前 `main`，全量用例保持全绿。

## 1. 交付范围

| 文件 | 变更 |
| --- | --- |
| `docs/USER-GUIDE.md` | 新增 `6.4 组织角色与权限（成员 / 邀请 / 审计）`：成员声明、权限矩阵、邀请/接受/改角色/移除、越权错误码、审计查询的示例命令与真实输出 |
| `docs/USER-GUIDE.md` | `6.3` 增加指向 `6.4` 的入口；测试计数 `317 → 322`、`278 → 322` |
| `README.md` | 测试计数同步为 `322 passed, 4 skipped`；文档索引新增 P30 验收记录 |
| `CHANGELOG.md` | `Unreleased / 文档` 增加 P30 记录 |
| `docs/acceptance/p30-docsite.md` | 本验收记录 |

不涉及 `FEATURES.md`、`src/platoon/`、`tests/` 的行为改动；`6.4` 的命令与输出取自对
`members` 示例组织的真实 CLI 调用（临时 `record_dir`，token 以 `inv_...` 省略）。

## 2. 组织角色章节内容

`6.4` 涵盖 `F-MEMBER-001` ～ `F-MEMBER-005` 的用户可见行为：

- 成员声明 `members`（`owner` / `admin` / `member`，可选 `display_name`），省略时补 `human` owner。
- 权限矩阵：查看、邀请/撤销/移除非 owner、改角色、组织管理、读取审计、提交/接管/发布/知识、
  以及 member「仅取消自己任务」（`own_only: task.cancel`）。
- 命令与输出：`permissions`、`members`、`invite`、`invitations`、`accept`、`role`、`remove`、
  `revoke`、`audit`；越权返回退出码 `2` 与稳定错误码 `permission_denied` / `last_owner`。
- 审计字段 `seq` / `at` / `actor` / `action` / `target` / `outcome` / `detail` 与
  `--action` / `--actor` / `--target` / `--outcome` / `--since` / `--limit` 过滤。
- 交互式 shell 成员命令与 `--as` / `su` 身份切换；Python API 见用户指南 6.2。

## 3. 文档一致性

| 文件 | 项 | 修改前 | 修改后 |
| --- | --- | --- | --- |
| `README.md` | 全量测试 | `317 passed, 4 skipped` | `322 passed, 4 skipped` |
| `docs/USER-GUIDE.md` | 全量测试 | `317 passed, 4 skipped` | `322 passed, 4 skipped` |
| `docs/USER-GUIDE.md` | 第 10 节全量测试 | `278 passed / 4 skipped` | `322 passed / 4 skipped` |
| `docs/USER-GUIDE.md` | 组织角色章节 | 无独立章节（仅 6.3 命令清单） | 新增 `6.4` |
| `CHANGELOG.md` | P30 变更 | — | `Unreleased / 文档` 一条 |

功能点总数仍为 83（MVP 49、V2 27、后续 7），版本仍为 `1.0.0`。

## 4. 验证证据

```text
$ PYTHONPATH=src .venv/bin/python -m pytest tests -q
322 passed, 4 skipped in 33.66s

$ PYTHONPATH=src .venv/bin/python -m pytest \
    tests/platform/test_platform_docs.py tests/release/test_release_metadata.py -q
11 passed

$ PYTHONPATH=src .venv/bin/python tools/check_version.py
version: 1.0.0
sources: pyproject.toml, src/platoon/__init__.py, CHANGELOG.md

$ PYTHONPATH=src .venv/bin/python tools/check_trace.py
功能点 83 个，其中 MVP 49 个；已有测试覆盖的 MVP：49/49
```

跳过项仍是既有的 4 个：3 个 Windows + PowerShell 专用脚本用例、1 个 harness 自检用例。
