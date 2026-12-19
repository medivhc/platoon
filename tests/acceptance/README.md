# 用户视角发布验收

`tests/acceptance/` 是发布前的最后一道产品闸门：它不 import `platoon` 的内部模块，也不使用
`tests/e2e/harness`，而是像真实用户一样执行 `install.sh`、`scripts/` 下的单命令脚本或
安装后的 `platoon` 子进程。

与按功能点组织的 `tests/e2e/` 互补：

- `tests/e2e/` 验证「每个功能点是否按契约工作」；
- `tests/acceptance/` 验证「用户拿到发布包后，能不能按 README 走完一条完整路径」。

## 验收路径

| # | 用户路径 | 命令 / 操作 | 自动化用例 |
| --- | --- | --- | --- |
| 1 | 一条命令跑 demo | `./scripts/demo.sh` | `test_five_minute_demo_runs_and_replays` |
| 2 | 启动 → 发送 → 取消 → 导出 → 回放 | `./scripts/launch.sh` + `submit/cancel/export/quit` | `test_user_can_launch_send_cancel_and_replay` |
| 3 | 不跑组织，直接回放随包录制 | `platoon replay examples/demo/run.json --task t1` | `test_committed_demo_recording_replays_without_the_original_run` |
| 4 | 错误路径 | 缺失声明、非法声明、损坏录制 | `test_user_gets_actionable_errors_without_traceback` |
| 5 | 清理现场 | `./scripts/clean.sh` / `--all` | `test_clean_removes_generated_artifacts_without_touching_venv` |
| 6 | 安装 → 启动 → 回合 → 取消 → 回放 | `./install.sh` + 安装后的 `platoon run` + `submit/task/cancel/export/quit` | `test_user_installs_then_launches_turns_and_cancels` |
| 7 | HTTP 渠道 | 安装后的 `platoon serve` + `POST /tasks` + `GET /tasks/{id}` + `GET /usage` | `test_http_channel_journey` |
| 8 | 预算明细 | 安装后的 `platoon run` + `submit/usage/budget` | `test_budget_detail_journey` |
| 9 | CLI 回放闭环 | 安装后的 `platoon run --submit --export` + `platoon replay` | `test_cli_run_export_replay_journey` |
| 10 | 回放错误路径与修复 | 分叉录制、损坏 JSON、修复同一文件后重新回放 | `test_cli_replay_reports_diverged_and_invalid_then_recovers` |
| 11 | Ctrl-C 导出 | 安装后的 `platoon run --export` + `SIGINT` | `test_cli_interrupt_exports_recording_and_exits_130` |
| 12 | 启动前参数校验 | `platoon run --submit` 缺少 `--to`，不创建录制目录 | `test_cli_submit_without_to_fails_before_launch` |
| 13 | CLI 回放发布与停止 | 安装后的 `platoon run` + `publish` / `stop` + 回放 | `test_cli_replay_publish_and_stop_journey` |
| 14 | CLI 回放人工接管 | 安装后的 `platoon run` + 三次打回 + `takeover` + 回放 | `test_cli_replay_takeover_journey` |
| 15 | 完整用户旅程：安装 → 创建组织 → 下发 → 审批/返工 → 回放 | `./install.sh` + 手写 org/turns + `platoon validate` + `run --submit --export` + `replay` | `test_install_create_org_submit_approve_and_replay` |
| 16 | 成员流：邀请 → 接受页 → 角色/审计 → 分页筛选 → 过期/撤销 | `platoon serve` + `invite` + 浏览器接受页 `303` + `role`/`audit` + `members` + `revoke` | `test_members_e2e_covers_invitation_acceptance_audit_and_paging` |
| 17 | 验收脚本边界：安装失败 / CLI 入口缺失仍产出失败报告 | `journey_e2e.py --python <missing>` / `smoke_e2e.py --platoon <missing>` | `test_journey_e2e_writes_report_when_install_fails`、`test_smoke_e2e_reports_missing_platoon_without_traceback` |
| 18 | 统一 e2e 套件编排 | `make e2e` / `python scripts/e2e_suite.py --profile full` | `test_e2e_suite.py` |
| 19 | 待审批录制回放 | 安装后的 `platoon run` + `submit` → 等待审批 → `export` → `replay` | `test_cli_replay_pending_approval_journey` |
| 20 | 取消审批后的父子回放 | 安装后的 `platoon run` + `takeover cancel` → 父任务失败 → `replay` | `test_cli_replay_cancelled_approval_journey` |
| 21 | 安装后 CLI 错误路径 | `validate` 缺失/非法声明、`run` 非法脚本与 `record-dir`、`replay` 目录、远程审批连接失败/缺 payload | `test_cli_install_run_and_error_paths_journey` |
| 22 | G-INT 故障注入闭环排练 | `scripts/gint_rehearsal.py --contract-doubles`（CI）/ `--require-real`（真实二进制取证） | `tests/acceptance/test_gint_rehearsal.py` |
| 23 | I5 八跳故障注入矩阵 | `scripts/i5_fault_matrix.py --contract-doubles`（逐跳独立临时环境）/ 透传真实探针参数取证 | `tests/acceptance/test_i5_fault_matrix.py` |
| 24 | I5 故障 trace 边界与三类 trace 隔离 | `scripts/i5_fault_matrix.py` 校验 `trace_boundary`（主 trace 故障边界、修复重放 trace 隔离、重派 trace 分离） | `tests/acceptance/test_i5_trace_boundary.py` |

## 运行

```bash
pytest tests/acceptance -q
PLATOON_PENDING=xfail pytest tests/ -q   # CI 同款全量门槛
make e2e                                 # 统一套件：journey + smoke + members + release
make e2e-quick                           # 快速回归：smoke + members
```

这些用例会在临时目录里启动真实子进程，不会改写仓库里的 `recordings/`。`demo.sh` 的录制输出
通过 `PLATOON_DEMO_OUT` 指向 pytest 的临时目录。完整旅程也可以单独运行，并把报告写到 docs：

```bash
python scripts/journey_e2e.py --report docs/acceptance/p27-user-journey.md
python scripts/members_e2e.py --source --report docs/acceptance/p46-members-e2e.md
python scripts/e2e_release.py --report docs/acceptance/p11-release-e2e.md
python scripts/gint_rehearsal.py --contract-doubles --report /tmp/opencode/p86-gint-rehearsal-double.md
python scripts/gint_rehearsal.py --watchtower <watchtower> --nexus-ui <nexus-ui> --floweye <floweye> --require-real
python scripts/i5_fault_matrix.py --contract-doubles --report /tmp/opencode/p93-i5-fault-matrix.md
python scripts/i5_fault_matrix.py --contract-doubles --report /tmp/opencode/p94-i5-trace-boundary.md
```

`gint_rehearsal.py` 的自动化用例只跑 `--contract-doubles`，不依赖 Go 工具链；真实二进制证据
由维护者用 `--require-real` 单独产出，报告会逐项标注真实模式或合同替身。

最近一次 GA 验收边界加固记录在
[`docs/acceptance/p58-ga-acceptance.md`](../../docs/acceptance/p58-ga-acceptance.md)：
成员流、审批流与发布回放三条脚本都补了失败输入与重复执行断言。此前的 GA 候选回归
（安装 → 首次运行 → 三条验收脚本）见
[`docs/acceptance/p49-ga-rc.md`](../../docs/acceptance/p49-ga-rc.md)，新用户视角的安装 →
首跑 → 核心场景见 [`docs/acceptance/p50-ux-docs.md`](../../docs/acceptance/p50-ux-docs.md)。

## 发布前检查

- [ ] 二十四条验收路径全部通过
- [ ] `README.md` 的「5 分钟快速上手」命令与 `scripts/` 实际行为一致
- [ ] `examples/demo/run.json` 能被当前版本回放
- [ ] `scripts/clean.sh` 不会误删源码、`.git` 或 `examples/`
- [ ] 全套 `PLATOON_PENDING=xfail pytest tests/ -q` 全绿
