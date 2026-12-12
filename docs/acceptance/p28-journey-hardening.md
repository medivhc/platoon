# P28 用户旅程硬化：安装复跑、审批可发现性、回放消息校验

> 分支：`w28-journey-hardening`
> 基线：`main@8f94279`（P27 完整用户旅程已合入）
> 环境：Python 3.13.5，Linux
> 结论：**通过**（全量 `278 passed, 4 skipped`）

## 背景

P27 的安装 → 组织 → 下发 → 审批/返工 → 回放旅程已经跑通，但真实使用时仍有三处摩擦：

1. 重复验收或离线环境每次都要重新创建 venv、升级 pip、安装包；失败时只有底层 pip/venv 报错。
2. 任务因连续打回进入 `awaiting_human` 后，`run --submit` 只报一个 `timeout`，用户不知道
   是审批阻塞，也没有命令能一次列出所有待审批任务。
3. 回放只比对任务状态事件和人类操作位置；消息层没有在回放期间记录，也没有比对，录制里
   消息被裁剪或篡改仍可能得到 `verified: true`。

## 修复

### 1. 安装复跑：`./install.sh --reuse`

- 复用已有 `.venv`，跳过 venv 创建、pip 升级与 `pip install`，仅验证控制台/模块入口并跑 smoke。
- `--reuse` 不再要求外层系统 Python 满足 3.11+，因为实际解释器来自已安装 venv。
- 缺少 venv 或 `platoon` 入口时直接说明“先运行 `./install.sh`，或去掉 `--reuse`”。
- 安装脚本增加 `ERR` trap，失败时补充网络 / Python 版本 / pip 的重试提示。
- `--no-smoke --json` 输出增加 `reuse` 字段，便于 CI 判断是否走了复用路径。

### 2. 审批可发现性：`approvals` 与 `approval_required`

- `Org.approvals()` 返回所有 `awaiting_human` 任务快照，按任务创建顺序排列，返回深拷贝。
- 交互式 shell 新增 `approvals` 命令，支持 `--json` 输出。
- `run --submit --wait ...` 超时且存在待审批任务时，向 stderr 输出：

  ```text
  approval_required: 任务 t2 正在等待人工审批；在交互式 shell 中运行 approvals 查看，再用 takeover t2 continue|deliver|cancel。
  ```

- 若调用方显式把 `awaiting_human` 放进 `--wait-state`，不会重复提示。

### 3. 回放消息校验

- 回放期间同样通过 `Org._notify` 记录 agent 消息；导出的回放录制与原录制消息逐条一致。
- `Replayer._verify` 在任务状态事件和人类操作之外，新增 `messages` 逐条比对。
- `platoon replay --json` 增加 `message_count`、`task_event_count`、`human_action_count`，
  用户可以直接核对回放覆盖了多少证据。
- P27 旅程脚本同步断言这三个计数，避免只检查 `verified`。

## 回归测试（新增 9 条）

| 用例 | 覆盖 |
| --- | --- |
| `tests/release/test_install_release.py::test_install_script_reuses_an_existing_venv_without_reinstalling` | 首次安装后 `--reuse` 跳过 pip，入口仍为 `platoon 1.0.0` |
| `tests/release/test_install_release.py::test_install_script_reuse_without_a_venv_fails_with_an_actionable_message` | `--reuse` 缺 venv 时非 0 退出并给出可操作提示 |
| `tests/cli/test_cli.py::test_run_announces_when_a_task_needs_human_approval` | 等待超时时 stderr 包含 `approval_required`、任务 ID 与 `approvals` / `takeover` 提示 |
| `tests/cli/test_cli.py::test_approvals_command_emits_waiting_tasks` | `approvals` 命令输出待审批任务 |
| `tests/cli/test_cli.py::test_replay_command_reports_a_message_divergence` | 消息被裁剪时 `replay_diverged` 且指出 `messages` |
| `tests/cli/test_cli.py::test_replay_command_reproduces_an_exported_run`（增强） | `message_count` / `task_event_count` / `human_action_count` 与录制一致 |
| `tests/e2e/test_rec.py::test_F_REC_002_m_replay_records_the_same_messages` | 回放导出的消息与任务事件逐条一致 |
| `tests/e2e/test_rec.py::test_F_REC_002_n_replay_reports_a_message_divergence` | 消息内容被篡改时回放报分叉 |
| `tests/e2e/test_sup.py::test_F_SUP_003_e_org_lists_the_tasks_waiting_for_approval` | `Org.approvals()` 只返回待审批任务且返回深拷贝 |
| `tests/harness_selftest/test_workspace.py::test_workspace_manager_retries_a_transient_worktree_add_failure` | 并行 `git worktree add` 读到半成品元数据时重试并最终成功 |

> 表格含一条增强断言，净新增用例数为 9。

## 验收证据

```text
$ .venv/bin/python -m pytest -q
278 passed, 4 skipped in 24.81s
```

跳过项保持 P27 基线不变：3 条 Windows/PowerShell 专用用例，以及
`tests/harness_selftest/test_harness.py:88`（`platoon.api` 已存在）。

安装复跑手工验证：

```text
$ ./install.sh --venv /tmp/p28-venv --python ... --no-smoke --json
{"ok":true,"version":"1.0.0","venv":"/tmp/p28-venv","smoke":false,"reuse":false}

$ ./install.sh --venv /tmp/p28-venv --reuse --no-smoke --json
==> 复用已安装的 venv（跳过 pip 安装）
{"ok":true,"version":"1.0.0","venv":"/tmp/p28-venv","smoke":false,"reuse":true}
```

## 协调者复验与竞态加固（2026-12-13）

协调者并行验收时报告本分支 `271 passed, 6 failed`（含
`tests/cli/test_http_api.py::test_F_COMM_004_unknown_route_is_404`）。在隔离的干净
clone / venv 中无法复现：

| 验证 | 命令 | 结果 |
| --- | --- | --- |
| 干净 clone + 新建 venv（Python 3.13.5） | `uv venv && uv pip install -e '.[dev]' && PLATOON_PENDING=xfail pytest tests/ -q` | `278 passed, 4 skipped` |
| Python 3.11 | `UV_PROJECT_ENVIRONMENT=/tmp/... uv run --extra dev -p 3.11 python -m pytest tests/ -q` | `278 passed, 4 skipped` |
| 连续复跑 | 同一命令连续 20 次 | 19 次全绿；1 次在宿主机磁盘/交换空间接近耗尽时出现大量 fixture error，释放空间后未再出现 |
| 非 root 用户 | `su appen -c '... python -m pytest tests/ -q'` | `278 passed, 4 skipped` |
| HTTP 子集 | `pytest tests/cli/test_http_api.py -q` | `4 passed` |

失败报告与共享工作区的并发切换吻合：协调者用于验收的 clone 在 03:05-03:09 之间被
w28 与 w81 两个分支反复 checkout（同秒内出现两次 checkout），`src/`、`build/` 与
egg-info 会在测试运行期间被改写；`platoon serve` 子进程在 import 阶段读到半切换的
源码时，4 个共享 `server` fixture 的 HTTP 用例会一起失败。隔离工作树中同一用例稳定
通过，因此没有修改 HTTP 行为。

复验过程中另捕获到一个真实的 git 竞态：一个组织按角色并行 `git worktree add` 时，
偶尔会读到另一个 worktree 尚未写完的 `commondir`：

```text
RuntimeError: git worktree add --detach ... 失败：无法读取 .git/worktrees/mvp-dev/commondir：成功
```

`WorkspaceManager` 现在对 `worktree add` 做最多 3 次重试：失败后先移除半成品路径并
`git worktree prune`，再退避重试；仍失败才把最后一次错误抛出。新增回归测试
`tests/harness_selftest/test_workspace.py::test_workspace_manager_retries_a_transient_worktree_add_failure`
注入第一次失败，确认两个角色最终都创建成功。

## 剩余缺口

- `install.ps1` 尚未提供等价的 `--reuse`；Windows 仍走完整安装。
- 审批提示只在 `run --submit` 的等待路径输出；`serve` 渠道仍由调用方轮询任务状态。
- `approvals` 目前不包含审批原因摘要；用户仍可继续用 `task <id>` 或 `supervisor` 查看详情。
