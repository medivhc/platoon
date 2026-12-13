# P66 · CLI + API 全链路产品验收

**分支**：`p66-w13-acceptance`
**基线**：`origin/main@d36f106`（v1.2.0 之后）
**日期**：2026-12-14
**范围**：成员邀请 → 接受 → 角色变更 → 审批 → 回放的 CLI 与 HTTP 全链路，按产品使用者视角
记录阻塞点、UX 摩擦与文档偏差，并直接修复可稳定复现的 P1。

## 1. 方法与证据

不使用内部单元接口，全部通过真实子进程与 HTTP 请求走查：

- CLI：`python -m platoon ...`，覆盖成员、邀请、接受、角色、审计、分页筛选、审批 shell、
  导出、回放与对比。
- HTTP：真实启动 `python -m platoon serve ... --port 0 --json`，用 `urllib` 请求
  `/health`、`/members`、`/invitations/<token>`、`/tasks`、`/approvals` 与
  `/approvals/<id>/takeover`。
- 跨进程：CLI 签发邀请 → 独立 `serve` 进程接受；`serve` 导出录制 → CLI `replay` / `compare`。

走查脚本与原始输出保存在 `/tmp/opencode/p66-walk/`：

| 文件 | 内容 |
| --- | --- |
| `http_walk.py` / `http/walk.log` | 成员、邀请页、审批 HTTP 全链路 |
| `cli_shell_walk.py` / `cli-shell/transcript.log` | 交互式 shell 的 submit → approvals → takeover → task → export → stop |
| `page_walk.py` | 邀请接受页 accepted / expired / revoked / unknown 四状态 |
| `cancel-long/run.json`、`cancel-fixed/run.json` | 审批子任务 `cancel` 修复前后的录制 |
| `timeout-stderr.txt` | `--submit --wait` 审批超时提示原始输出 |

环境：Python 3.13.18（`/tmp/p66-venv`），`PYTHONPATH=src`，基线全量
`678 passed, 4 skipped`。

`scripts/members_e2e.py --source --json` 8/8 阶段通过（prepare / serve / invite / accept /
role / audit / page / filter），报告由脚本写入 `docs/acceptance/p46-members-e2e.md`；为避免
本轮改动覆盖历史报告，提交前已还原该文件。

## 2. 覆盖矩阵

| 旅程 | CLI | HTTP | 结果 |
| --- | --- | --- | --- |
| 成员查看 | `members` 无筛选返回映射；`--role/--query/--limit/--offset` 返回 `items/total/limit/offset/next_offset` | `GET /members` 同样支持筛选与分页 | 通过；两种输出形态与文档一致 |
| 邀请与接受 | `invite` / `invitations` / `accept` / `revoke` | `GET /invitations/<token>`、`POST /invitations/<token>/accept` | 通过；浏览器表单 303，JSON 200 |
| 邀请页四状态 | `--ttl` 过期、接受、撤销、未知 token | accepted 409、expired 410、revoked 409、unknown 404；页面 200 / HTML / `no-store` | 通过 |
| 角色与审计 | `role` / `audit` / `permissions` / `remove` | `GET /members` 与审计文件 | 通过；越权 `permission_denied`、最后 owner `last_owner` 均生效 |
| 重复邀请/成员 | 已 pending → `invitation_exists`；已是成员 → `member_exists` | 同类错误信封 | 通过；本轮修正了教程中两者的混淆 |
| 生命周期边界 | `remove` 后重新邀请/接受；`revoke` 后重新邀请/接受 | 同左 | 通过 |
| 审批 CLI | shell：`submit` → `approvals` → `takeover t2 continue` → `task` → `export` → `stop` | `GET /approvals`、`POST /approvals/<id>/takeover` | 通过；根任务与子任务均进入 `succeeded` |
| 审批 HTTP | — | `POST /tasks` → `GET /approvals` → `GET /tasks/t2` → `takeover` | 通过；缺少 payload、非法 decision、终态重复接管、错误方法均返回稳定错误 |
| 多成员审批 | 成员下发任务、owner 审计 | `team-org` + `supervision` 提交 → 审批 → `continue` → 根任务成功 | 通过 |
| 导出与回放 | `export` → `replay` → `compare` | 无独立 `/replay` 路由（既有边界） | 通过；原配置无差异，替换脚本/组织可见差异 |
| 回放错误路径 | 缺失文件退出 1；损坏录制退出 2；未知 `--task` → `unknown_task` 退出 2 | — | 通过 |

## 3. 问题清单

### P0

无。未发现数据丢失、越权、默认配置下不可恢复的阻塞。

### P1（已修复）

| ID | 问题 | 复现 | 影响 | 修复 |
| --- | --- | --- | --- | --- |
| P66-01 | 人工 `takeover cancel` 审批中的子任务后，父任务永久停在 `running` | PM 委派给 dev，dev 连续交付被 PM 打回至 `awaiting_human`；`POST /approvals/t2/takeover {"decision":"cancel"}` 后 t2 为 `cancelled`，但 t1 连续 6 秒仍为 `running`，录制里也没有发给 PM 的 `task_cancelled` | 多级任务在人工取消后出现死胡同；父任务无法继续，也不能再被验收 | `Org._cancel` / `Org._takeover(cancel)` 在取消后通知发起方 agent；`accept` 对已取消子任务返回 `task_already_ended` 结果而不是抛异常 |
| P66-02 | `--submit --wait` 超时提示把用户引向一个即将退出的进程 | 提示原文建议 `takeover t2 ...` 或运行 `approvals`，但命令退出后组织与任务随即停止，用户回到 shell 已无法执行这些命令 | 用户按提示操作必然失败，且不知道需要重新用交互式 shell 启动组织 | 提示改为明确说明“请在交互式 shell 中运行 approvals / takeover”，并注明 `--submit --wait` 进程退出后不会保留任务状态；同步教程与用户指南 |

#### P66-01 证据

修复前（`cancel-long/run.json`）：

```text
takeover cancel -> t2 cancelled
t+1s root=running child=cancelled failure=None
...
t+6s root=running child=cancelled failure=None
task_events 末尾只有 t2 cancelled，没有 PM 的 task_cancelled
```

修复后（`cancel-fixed/run.json`，同一份审批回合脚本）：

```text
cancel: cancelled
root: succeeded {'artifact': 'login_v3.py'} None
child: cancelled
replay: verified=True, human_action_count=2
tasks: t1 succeeded, t2 cancelled
```

新增 e2e 回归使用“PM 收到 `task_cancelled` 后失败父任务”的脚本，断言 PM 观察到取消事件且
根任务进入 `failed`，不再停在 `running`。

#### P66-02 证据

修复前提示：

```text
approval_required: ... 用 takeover t2 continue|deliver|cancel 处理，或运行 approvals 查看列表 / GET /approvals 查询。
```

修复后提示（`timeout-stderr.txt` 同源）：

```text
approval_required: ... 请在交互式 shell 中运行 approvals 查看列表，再用 takeover t2 continue|deliver|cancel 处理；`--submit --wait` 进程退出后不会保留本次任务状态。
```

### P2（已修复或记录）

| ID | 问题 | 现状 | 处理 |
| --- | --- | --- | --- |
| P66-03 | 教程 §3.1 的 `approval_required` 示例仍是旧文案，且把单行输出拆成多行 | 与真实 stderr 不一致，用户按示例找不到 `原因：` 后的完整提示 | 已改为真实输出，并注明实际为一行 |
| P66-04 | 教程 §2.2 把“重复邀请”统一写成 `invitation_exists` | 已有 pending 邀请才是 `invitation_exists`；邀请一个已是成员的名字是 `member_exists` | 已拆分描述，并与用户指南错误码表一致 |
| P66-05 | 顶层 CLI 没有 `takeover` 命令 | 审批接管只能在 `platoon run` 的交互式 shell 中完成；`--submit --wait` 用户需要重新进入 shell | 本轮已在提示与教程中说明；P67 已新增顶层 `platoon approvals` / `platoon takeover`，补齐运行中 serve 的远程审批缺口 |
| P66-06 | 没有独立 `/replay` HTTP 路由 | 回放通过 CLI / `platoon.api.replay()` 与录制文件完成 | 属既有边界，已在验收范围与非目标中说明，不视为缺陷 |

## 4. 修复实现

- `src/platoon/org.py`
  - 新增 `_notify_cancelled_issuer`：被取消任务的发起方是 agent 时投递 `task_cancelled`。
  - `_cancel` 与 `_takeover` 的 `cancel` 分支统一调用，覆盖人类取消与审批接管取消。
- `src/platoon/actions.py`
  - `accept` 遇到本任务已被人工取消时返回 `task_already_ended` 的可处理结果，避免发起方回合
    因 `InternalError` 中断。
- `src/platoon/cli_common.py`
  - `_wait_for_state` 的 `approval_required` 提示改为指向交互式 shell，并说明进程退出后任务不保留。
- `docs/tutorial/04-members-and-approval.md`
  - 更新 `approval_required` 示例与 `cancel` 决策说明；拆分 `invitation_exists` / `member_exists`。
- `docs/tutorial/FAQ.md`、`docs/USER-GUIDE.md`、`docs/DESIGN.md`
  - 补充人工取消子任务会通知发起方、`task_cancelled` 的接收方与状态机转换。

## 5. 回归测试

新增 2 条：

- `tests/e2e/test_sup.py::test_F_SUP_003_g_cancelling_approval_unblocks_the_parent_task`
- `tests/cli/test_http_api.py::test_F_COMM_004_takeover_cancel_unblocks_the_parent_task`

加强 2 条既有断言：

- `tests/e2e/test_task.py::test_F_TASK_006_a_issuer_can_cancel_a_running_task`
  增加“发起方 PM 也收到 `task_cancelled`”。
- `tests/cli/test_cli.py::test_run_announces_when_a_task_needs_human_approval`
  增加“交互式 shell”“不会保留”提示断言。

## 6. 验证结果

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 全量测试 | `PLATOON_PENDING=xfail python -m pytest tests -q` | `680 passed, 4 skipped` |
| HTTP 审批回归 | `python -m pytest tests/cli/test_http_api.py -q` | `18 passed` |
| 审批/任务 e2e | `python -m pytest tests/e2e/test_sup.py tests/e2e/test_task.py -q` | 通过 |
| 成员 e2e 脚本 | `python scripts/members_e2e.py --source --json` | 8/8 阶段通过 |
| 修复后回放 | `platoon replay /tmp/opencode/p66-walk/cancel-fixed/run.json --json` | `verified=true`，t1 `succeeded`，t2 `cancelled` |
| 静态检查 | `ruff check .` / `ruff format --check .` / `mypy` | 通过 |
| 文档计数 | `python tools/check_docs.py --verify-count` | 通过，`680 passed / 4 skipped` |
| 可追溯性 | `python tools/check_trace.py` | MVP `50/50` |
| CLI 示例 | `python tools/check_cli_examples.py` | 通过 |
| 版本一致性 | `python tools/check_version.py` | 通过（1.2.0） |

## 7. 结论

成员邀请 → 接受 → 角色变更的 CLI/HTTP 链路没有发现新的阻塞；审批链路在人工取消子任务时
存在一个真实的父任务死锁，本轮已修复并补上 CLI/e2e 与 HTTP 双层回归。`--submit --wait`
的提示不再把用户引向已退出的进程，教程中的审批与邀请错误码也与实际行为一致。

剩余 P2 中，顶层 CLI 缺少 `takeover` 已在 P67 通过 `platoon approvals` / `platoon takeover`
补齐；无 `/replay` HTTP 路由仍为产品面扩展，而非当前链路的错误，建议后续按需求评审再决定是否新增。
