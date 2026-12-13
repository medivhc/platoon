# P75 · 最大模块拆分与模块健康度检查

**分支**：`p75-refactor`（基于 `origin/main@e59a77f`）
**日期**：2026-12-14

## 背景

`src/platoon/membership.py` 是包内最大的模块（1285 行），同时包含角色权限常量、
成员/邀请数据模型、审计 JSONL 持久化、成员快照读写与 `MemberRegistry` 业务方法。
P54 已把 `cli.py` 按入口 / 解析 / 子命令 / 交互 shell 拆开，本轮沿用同一思路处理
成员模块，并补一个可执行的模块规模护栏。

## 目标

- 按职责拆分 `membership.py`，保持公开导入路径、错误码、权限矩阵、审计格式与行为不变。
- 新增模块健康度检查，覆盖单模块行数上限，并纳入默认本地验证与 CI。
- 全量测试保持全绿，文档与验收记录同步。

## 拆分结果

| 模块 | 职责 | 行数 |
| --- | --- | --- |
| `membership.py` | `MemberRegistry` 业务入口、查询/权限/邀请/成员管理、锁与快照编排 | 782 |
| `_membership_policy.py` | 角色、动作、权限矩阵、own-only 例外 | 95 |
| `_membership_model.py` | `Member` / `Invitation`、时间与状态常量、旧快照校验 | 140 |
| `_membership_audit.py` | 审计追加、读取、校验、轮转与拒绝记录 mixin | 279 |
| `_membership_store.py` | `members.json` 解析/原子写入与跨进程文件锁 | 133 |

`platoon.membership` 继续重新导出 `Member`、`Invitation`、`ROLE_*`、`ACTION_*`、
`MEMBER_ROLES`、`PERMISSION_MATRIX`、`OWN_ONLY_ACTIONS` 与 `_INVITATION_STATUSES`，
`org.py` / `spec.py` / 测试的导入路径无需修改。

## 模块健康度检查

新增 `tools/check_health.py`：

- 递归扫描 `src/platoon`，跳过 `_vendor` 与 `__pycache__`；
- 单模块默认上限 1000 行，超限时输出模块名、行数与上限并返回 1；
- 已接入 `scripts/check.sh`、`scripts/check.ps1` 与 GitHub Actions 的 Linux 测试任务；
- `tests/tools/test_check_health.py` 覆盖行数统计、超限报告、空目录与仓库当前基线。

当前最大模块为 `httpapi.py`（991 行），`membership.py` 从 1285 行降到 782 行。

## 额外修复：测试支撑模块合并回归

主线多个 P69 测试去重分支并行合并后，`tests/support` 包与 `tests/support.py`
同时存在且导出不一致：部分测试缺少 `write_spec` / `json_stdout` /
`assert_no_traceback` / `run_command` / `repo_env` 等导入，`test_http_api.py` 与
`test_cli_remote_approval.py` 的 `_serve` 也被合并成不完整的 `Popen` 调用。
本轮把 `tests.support` 统一为 `cli.py` / `io.py` / `http.py` 三个职责模块并在包入口
重新导出，删除被包遮蔽的 `tests/support.py`，恢复全部测试收集与 HTTP 服务 fixture。
该修复只影响测试代码。

## 验证

- `PYTHONPATH=src pytest tests -q`：`749 passed, 4 skipped`
- `ruff check .`
- `ruff format --check .`
- `mypy`
- `python tools/check_trace.py`
- `python tools/check_docs.py --verify-count`
- `python tools/check_health.py`
- `python tools/check_cli_examples.py`

## 非目标

- 不改变任务状态机、HTTP 路由、错误码、录制格式、成员权限矩阵或 CLI 行为。
- 不升级版本号、不创建 tag、不直接修改或推送 `main`。
