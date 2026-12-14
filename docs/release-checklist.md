# Platoon 发布检查清单（v1.2.1 与后续候选）

> 最近复验：2026-12-14，分支 `p76-ops-ux`（基于 `origin/main@c906eb6`）
> 验收环境：Linux x86_64；Python 3.13.5；pytest 9.2.0
> 结论：**通过**。v1.2.1 版本一致性、告警两级阈值、审批 UX、成员身份接管、文档计数与
> CLI 示例全部通过；全量测试 `771 passed, 4 skipped`。完整证据见
> [`docs/acceptance/p76-ops-ux.md`](acceptance/p76-ops-ux.md)。
>
> 历史记录：P70（`761 passed`）、P63（`632 passed`）、P59（`598 passed`）、W-82（`340 passed`）、W-80（`319 passed`）、W-80 初版（`268 passed`）、P25、P18、P15 与 p12 的数字
> 保留为历史快照，不再代表当前 main；最新数字以本节 P76 与第 0 节为准。

## P76 v1.2.1 运维深化复验（2026-12-14）

| # | 检查项 | 命令 / 位置 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| P76.1 | 版本一致性 | `python tools/check_version.py` | `version: 1.2.1`，三处一致 | 通过 |
| P76.2 | 告警两级阈值 | `pytest tests/unit/test_alerts.py tests/cli/test_http_api.py` | JSON、Prometheus 与面板同时提供警告 / 严重阈值 | 通过 |
| P76.3 | 审批 UX | `pytest tests/cli/test_cli_remote_approval.py tests/cli/test_http_api.py` | 人类可读下一步命令、`--as` 提示与面板命令列通过 | 通过 |
| P76.4 | 文档计数 | `python tools/check_docs.py --verify-count` | `771 passed / 4 skipped` | 通过 |
| P76.5 | CLI 示例 | `python tools/check_cli_examples.py` | 17 个子命令、32 条子命令示例、8 条顶层示例 | 通过 |
| P76.6 | 模块健康度 | `python tools/check_health.py` | 删除重复渲染模块后最大模块低于 1000 行 | 通过 |
| P76.7 | 全量测试 | `PYTHONPATH=src python -m pytest -q` | `771 passed, 4 skipped` | 通过 |

## P70 v1.2.1 复验（2026-12-14）

| # | 检查项 | 命令 / 位置 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| P70.1 | 版本一致性 | `python tools/check_version.py` | `version: 1.2.1`，三处一致 | 通过 |
| P70.2 | 指标告警 | `pytest tests/unit/test_alerts.py tests/e2e/test_monitoring.py` | 阈值、升级、样本不足与摘要边界通过 | 通过 |
| P70.3 | HTTP 告警与面板 | `pytest tests/cli/test_http_api.py` | JSON `alerts`、Prometheus 指标与告警区块通过 | 通过 |
| P70.4 | 成员身份接管 | `pytest tests/cli/test_http_api.py tests/cli/test_cli_remote_approval.py` | `actor` / `--as`、越权与审计通过 | 通过 |
| P70.5 | 文档计数 | `python tools/check_docs.py --verify-count` | `761 passed / 4 skipped` | 通过 |
| P70.6 | CLI 示例 | `python tools/check_cli_examples.py` | 17 个子命令、32 条子命令示例、8 条顶层示例 | 通过 |
| P70.7 | 全量测试 | `PYTHONPATH=src python -m pytest -q` | `761 passed, 4 skipped` | 通过 |

## P63 发布加固复验（2026-12-13）

| # | 检查项 | 命令 / 位置 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| P63.1 | POSIX 安装入口 | `bash install.sh --help`、`docs/RELEASE.md`、`docs/tutorial/01-install.md` | 文档使用的 `--venv/--python/--dev/--reuse/--wheel/--no-smoke/--report/--json` 均由脚本实现；wheel 示例统一为 `1.2.0` | 通过 |
| P63.2 | Windows 安装入口 | `install.ps1`、安装教程 | `-Venv/-Python/-Dev/-Wheel/-NoSmoke/-Report/-Json` 与教程一致；脚本未提供 `-Reuse`，教程已明确标注该边界 | 通过 |
| P63.3 | 升级路径 | `python scripts/rolling_upgrade.py --help`、`docs/ROLLING-UPGRADE.md` | 文档覆盖 `upgrade`，使用的参数均由 CLI 实现；示例版本更新为 `1.2.0` | 通过 |
| P63.4 | 回滚路径 | `docs/ROLLING-UPGRADE.md` 第 5 节、`tests/release/test_rolling_upgrade.py` | 文档覆盖 `rollback` / `status`，与脚本子命令和回归入口一致 | 通过 |
| P63.5 | 文档引用的脚本存在 | `tests/release/test_release_checklist_scripts.py` | RELEASE / ROLLING-UPGRADE / 检查单引用的 `scripts/*`、`tools/*` 全部存在 | 通过 |
| P63.6 | P61 基准与 P62 守卫整合 | `pytest tests/bench/test_bench_thresholds.py -q` | 9 条 P61 关键路径均有阈值且保留 ≥2× 余量；新增闭区间、冷启动、参数匹配、重复/非有限阈值 5 条边界用例 | 通过 |
| P63.7 | 全量测试 | `PYTHONPATH=src python -m pytest tests -q` | `632 passed, 4 skipped` | 通过 |

安装/升级/回滚的自动一致性由 `tests/release/test_release_checklist_scripts.py` 守住：
从脚本 `--help` 读取真实选项，与 RELEASE、ROLLING-UPGRADE 和本检查单中的命令对照；
任一文档引用未实现选项或已删除脚本都会让默认 `pytest` 失败。

```bash
# 升级 / 手动回滚 / 状态检查：参数以 rolling_upgrade.py --help 为准
python scripts/rolling_upgrade.py upgrade --root <部署目录> --version <新版本> --wheel <wheel> --json
python scripts/rolling_upgrade.py rollback --root <部署目录> --json
python scripts/rolling_upgrade.py status --root <部署目录> --json
```

## 0. P59 v1.2.0 正式发布复验（2026-12-13）

| # | 检查项 | 命令 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 0.1 | 版本一致性 | `PYTHONPATH=src python tools/check_version.py` | `version: 1.2.0`，三处一致 | 通过 |
| 0.2 | 全量测试 | `PYTHONPATH=src python -m pytest tests -q` | `598 passed, 4 skipped` | 通过 |
| 0.3 | 可追溯性 | `python tools/check_trace.py` | 功能点 84，MVP 50/50 | 通过 |
| 0.4 | 文档一致性 | `python tools/check_docs.py --verify-count` | 通过，598 passed / 4 skipped | 通过 |
| 0.5 | 构建 | `python -m build` | sdist + wheel `1.2.0` | 通过 |
| 0.6 | sdist 产物校验 | `python scripts/verify_artifact.py --artifact dist/platoon-1.2.0.tar.gz` | 8/8 检查通过 | 通过 |
| 0.7 | 干净 venv 安装 | `python scripts/verify_release.py --json` | 5/5 检查通过，`platoon 1.2.0` | 通过 |
| 0.8 | README 安装指引 | 与 `install.sh` / `docs/RELEASE.md` / release notes 对照 | 命令、解释器探测与 smoke 一致 | 通过 |

说明：4 个跳过项仍为 3 条 Windows/PowerShell 专用用例和 1 条“`platoon.api` 已存在”的自检。

## 0.1 W-82 GA v3 候选复验结果（2026-12-13，rebase 后）

| # | 检查项 | 命令 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 0.1 | 全量测试（rebase 后 3.12） | `PLATOON_PENDING=xfail uv run --extra dev -p 3.12 python -m pytest tests/ -q` | `340 passed, 4 skipped` | 通过 |
| 0.2 | 组织角色 E2E | `pytest -q tests/acceptance/test_user_journey_pack.py -k member_submit` | `1 passed` | 通过 |
| 0.3 | 回放成员身份回归 | `pytest -q tests/e2e/test_rec.py -k submitting_member` | `1 passed` | 通过 |
| 0.4 | 版本一致性 | `python tools/check_version.py` | `version: 1.0.0`，三处一致 | 通过 |
| 0.5 | 可追溯性 | `python tools/check_trace.py` | 83 个功能点，MVP 49/49 | 通过 |
| 0.6 | 完整发布演练（W-82 原始复验） | `python scripts/rehearse_release.py --profile full --json` | 11/11 通过，退出码 0 | 通过 |

说明：4 个跳过项仍为 3 条 Windows/PowerShell 专用用例和 1 条“`platoon.api` 已存在”的自检。
发布号 `0.9.0` 与仓库当前 `1.0.0` 的口径需负责人确认，详见
[`docs/coordinator/w82-ga-v3-candidates.md`](coordinator/w82-ga-v3-candidates.md)。

## 0.2 P31 Shell 一键发布演练（已合入 main，2026-12-13）

| # | 检查项 | 命令 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 0.1 | Shell 入口完整演练 | `scripts/release-drill.sh --profile full --report /tmp/opencode/p31-release-drill.md` | 11/11 通过，退出码 0 | 通过 |
| 0.2 | 全量测试 | `PLATOON_PENDING=xfail .venv/bin/python -m pytest -q` | `327 passed, 4 skipped` | 通过 |
| 0.3 | Shell 入口守护 | `pytest tests/release/test_release_drill_script.py -q` | `5 passed` | 通过 |
| 0.4 | 检查单产物 | `dist/` 下 wheel + sdist | 2 个产物，SHA-256 已写入检查单 | 通过 |
| 0.5 | dry-run 不落盘 | `scripts/release-drill.sh --dry-run` | 只打印计划，不生成默认检查单 | 通过 |

## 0.3 W-80 一键发布演练结果（历史记录，2026-12-13 主线续作）

| # | 检查项 | 命令 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 0.1 | 完整发布演练 | `python scripts/rehearse_release.py --report /tmp/opencode/w80-release-drill.md --json` | 11/11 通过，退出码 0 | 通过 |
| 0.2 | 全量测试（3.11） | `uv run --extra dev -p 3.11 python -m pytest -q` | `319 passed, 4 skipped` | 通过 |
| 0.3 | 全量测试（3.12） | `uv run --extra dev -p 3.12 python -m pytest -q` | `319 passed, 4 skipped` | 通过 |
| 0.4 | 全量测试（3.13） | `uv run --extra dev -p 3.13 python -m pytest -q` | `319 passed, 4 skipped` | 通过 |
| 0.5 | 演练脚本守护 | `pytest tests/release/test_release_rehearsal.py -q` | `16 passed` | 通过 |
| 0.6 | 计划与筛选 | `--list` / `--only version,trace` / `--skip e2e` | 11 个计划步骤；子集按序执行 | 通过 |
| 0.7 | 失败路径 | 伪造解释器退出 7、0.2s 超时、`--fail-fast` | `failed` / `timeout` / `skipped` 均保留证据；超时终止整个进程组 | 通过 |
| 0.8 | 启动错误 | 缺失解释器、缺失 `bash`、命令构造失败 | `error` 保留错误说明，CLI 返回 1 | 通过 |
| 0.9 | 报告产物 | `--report` / `--json` | Markdown 步骤表、失败尾部、工作树状态与 JSON 摘要 | 通过 |

说明：完整演练的顺序为 `version → trace → lint → format → types → tests → build → wheel →
smoke → install → e2e`；`install` 在 POSIX 上创建临时 venv，不污染仓库 `.venv`。演练会移除
`PLATOON_PENDING`，因此未实现用例不会被记成 xfail。4 个跳过项仍是 3 条 Windows/PowerShell
专用用例和 1 条“`platoon.api` 已存在”的自检。POSIX 上缺少演练依赖不再静默跳过，而是明确失败。

## 0.4 P25 发布候选复验结果（历史记录，2026-12-13）

| # | 检查项 | 命令 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 0.1 | 全量测试（3.13） | `.venv/bin/python -m pytest -q` | `257 passed, 4 skipped` | 通过 |
| 0.2 | Lint | `.venv/bin/ruff check .` | `All checks passed!` | 通过 |
| 0.3 | 格式 | `.venv/bin/ruff format --check .` | `162 files already formatted` | 通过 |
| 0.4 | 类型检查 | `.venv/bin/mypy` | `Success: no issues found in 39 source files` | 通过 |
| 0.5 | 可追溯性 | `.venv/bin/python tools/check_trace.py` | 78 个功能点，MVP 44/44 | 通过 |
| 0.6 | 版本一致性 | `.venv/bin/python tools/check_version.py` | `version: 1.0.0`，三处一致 | 通过 |
| 0.7 | 构建 | `.venv/bin/python -m build` | sdist + wheel 成功 | 通过 |
| 0.8 | 干净 venv 安装 | `.venv/bin/python scripts/verify_release.py --json` | 5/5 检查通过 | 通过 |
| 0.9 | 一键安装 + smoke | `./install.sh --wheel dist/platoon-1.0.0-py3-none-any.whl ...` | `init → turn → task → replay` 4/4 | 通过 |
| 0.10 | 一键发布验收 | `.venv/bin/python scripts/e2e_release.py --json` | 10/10 通过 | 通过 |
| 0.11 | README 链接 | 本地 Markdown 链接检查 | 70 个文件，0 个失效链接 | 通过 |

说明：本次门槛使用 Python 3.13.5。本机 PATH 只有 `python3=3.8.10`，一键安装 smoke 显式传入
`--python .venv/bin/python`；4 个跳过项为 3 条 Windows/PowerShell 专用用例和 1 条
“`platoon.api` 已存在”的自检，均为预期跳过。

### P18 复验结果（历史记录，2026-12-12）

| # | 检查项 | 命令 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 0.1 | 全量测试（3.12） | `uv run --extra dev -p 3.12 pytest tests/ -q` | `219 passed, 1 skipped` | 通过 |
| 0.2 | Lint | `ruff check .` | `All checks passed!` | 通过 |
| 0.3 | 格式 | `ruff format --check .` | `151 files already formatted` | 通过 |
| 0.4 | 类型检查 | `mypy` | `Success: no issues found in 38 source files` | 通过 |
| 0.5 | 可追溯性 | `python tools/check_trace.py` | 78 个功能点，MVP 44/44 | 通过 |
| 0.6 | 版本一致性 | `python tools/check_version.py` | `version: 1.0.0`，三处一致 | 通过 |
| 0.7 | 安装后 smoke | `PLATOON_PYTHON=python3.12 ./install.sh` | `init → turn → task → replay` 4/4 | 通过 |
| 0.7b | 解释器自动探测 | 仅有 `python3=3.8` + `python3.12` 的 PATH 下 `./install.sh` | 自动切换到 3.12 并安装成功 | 通过 |
| 0.8 | README demo | `./scripts/demo.sh` | `t1=succeeded`，回放 `verified=true` | 通过 |
| 0.9 | README 回放/取消 | `platoon replay examples/demo/run.json --task t1` 等 | 均退出码 0，`verified=true` | 通过 |
| 0.10 | README HTTP | `platoon serve examples/demo/org.yaml ...` + curl | `/health`、`/tasks`、`/tasks/t1`、`/usage` 正常 | 通过 |
| 0.11 | README 链接 | 本地 Markdown 链接检查 | 0 个失效文件链接 | 通过 |
| 0.12 | 构建 | `python -m build` | sdist + wheel 成功 | 通过 |
| 0.13 | 干净 venv 安装 | `python scripts/verify_release.py --json` | 5/5 检查通过 | 通过 |
| 0.14 | 一键发布验收 | `python scripts/e2e_release.py --json` | 10/10 通过 | 通过 |

说明：本次轻验收使用 Python 3.12（安装 smoke 为 3.12.11，测试 / 构建为 3.12.16）；
P15 的三版本矩阵（3.11 / 3.12 / 3.13）仍作为历史证据保留。
当时唯一跳过项是 `tests/harness_selftest` 中“`platoon.api` 已存在”的自检，属于预期跳过。

### P15 复验结果（历史记录）

| # | 检查项 | 命令 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 0.1 | 全量测试（3.11） | `PLATOON_PENDING=xfail uv run --extra dev -p 3.11 pytest tests/ -q` | `207 passed, 1 skipped` | 通过 |
| 0.2 | 全量测试（3.12） | `PLATOON_PENDING=xfail uv run --extra dev -p 3.12 pytest tests/ -q` | `207 passed, 1 skipped` | 通过 |
| 0.3 | 全量测试（3.13） | `PLATOON_PENDING=xfail uv run --extra dev -p 3.13 pytest tests/ -q` | `207 passed, 1 skipped` | 通过 |
| 0.4 | Lint | `uv run --extra dev -p 3.13 ruff check .` | `All checks passed!` | 通过 |
| 0.5 | 格式 | `uv run --extra dev -p 3.13 ruff format --check .` | `149 files already formatted` | 通过 |
| 0.6 | 类型检查 | `uv run --extra dev -p 3.13 mypy` | `Success: no issues found in 38 source files` | 通过 |
| 0.7 | 可追溯性 | `uv run --extra dev -p 3.13 python tools/check_trace.py` | `MVP 35/35`（69 个功能点） | 通过 |
| 0.8 | 版本一致性 | `uv run --extra dev -p 3.13 python tools/check_version.py` | `version: 1.0.0`，三处来源一致 | 通过 |
| 0.9 | 构建 sdist 与 wheel | `uv run --extra dev -p 3.13 python -m build` | `platoon-1.0.0.tar.gz`、`platoon-1.0.0-py3-none-any.whl` | 通过 |
| 0.10 | wheel 在全新 venv 安装 | `uv run --extra dev -p 3.13 python scripts/verify_release.py --json` | 5/5 检查通过 | 通过 |
| 0.11 | 安装后 smoke（不传 `--source`） | `scripts/smoke_e2e.py --platoon <venv>/bin/platoon --python <venv>/bin/python --json` | `init → turn → task → replay` 4/4 | 通过 |
| 0.12 | GA 加固用例 | `pytest ... -k F_SUP_006` / `-k F_SUP_007` / `tests/release/test_rolling_upgrade.py` | `2 + 1 + 2 = 5 passed` | 通过 |

说明：`uv run -p <版本> pytest` 只安装运行时依赖，pytest/ruff/mypy 来自 `dev` extra；因此按
[`docs/RELEASE.md`](RELEASE.md) 使用 `uv run --extra dev -p <版本> ...`。裸命令会因找不到 pytest
失败，不是产品缺陷。

当时唯一跳过项是 `tests/harness_selftest` 中“`platoon.api` 已存在”的自检，属于预期跳过。

## 1. 质量门槛（p12 历史记录）

| # | 检查项 | 命令 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 1.1 | 全量测试（3.12） | `pytest` | `148 passed, 1 skipped` | 通过 |
| 1.2 | 全量测试（3.11） | `uv run -p 3.11 pytest` 等价环境 | `148 passed, 1 skipped` | 通过 |
| 1.3 | 全量测试（3.13） | `uv run -p 3.13 pytest` 等价环境 | `148 passed, 1 skipped` | 通过 |
| 1.4 | Lint | `ruff check src tests scripts tools` | `All checks passed!` | 通过 |
| 1.5 | 格式 | `ruff format --check src tests scripts tools` | `73 files already formatted` | 通过 |
| 1.6 | 类型检查 | `mypy` | `Success: no issues found in 34 source files` | 通过 |
| 1.7 | 可追溯性 | `python tools/check_trace.py` | `MVP 35/35`（67 个功能点） | 通过 |
| 1.8 | 版本一致性 | `python tools/check_version.py` | `version: 1.0.0`，三处来源一致 | 通过 |

唯一跳过项是 `tests/harness_selftest` 中“`platoon.api` 尚不存在”的自检，属于预期跳过，不是失败。

## 2. 构建与干净安装（p12 历史记录）

| # | 检查项 | 命令 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 2.1 | 构建 sdist 与 wheel | `python -m build` | `platoon-1.0.0.tar.gz`、`platoon-1.0.0-py3-none-any.whl` | 通过 |
| 2.2 | wheel 在全新 venv 安装 | `python scripts/verify_release.py` | 5/5 检查通过 | 通过 |
| 2.3 | 控制台入口 | `platoon --version` | `platoon 1.0.0` | 通过 |
| 2.4 | 模块入口 | `python -m platoon --version` | `platoon 1.0.0` | 通过 |
| 2.5 | 安装后跑通示例闭环 | `verify_release.py` 内 `run → export → replay` | `t1=succeeded`，回放 `verified=true` | 通过 |

产物摘要：

```text
dist/platoon-1.0.0-py3-none-any.whl   58,332 bytes
dist/platoon-1.0.0.tar.gz            475,442 bytes
```

## 3. GA 加固验收（p12 历史记录）

### 3.1 请求限流（F-SUP-006）

| 检查项 | 结果 |
| --- | --- |
| 窗口内允许的请求正常创建任务 | 通过 |
| 超过阈值的请求返回 `rate_limited` | 通过 |
| 被限流请求不创建任务、不影响已有任务 | 通过 |
| `rate_limit.max_requests` 非法时启动报 `invalid_org_spec` | 通过 |
| 回放不受限流影响（回放器不创建限流器） | 通过 |

命令：

```bash
pytest tests/e2e/test_ga.py -q -k F_SUP_006
```

### 3.2 崩溃自动恢复（F-SUP-007）

| 检查项 | 结果 |
| --- | --- |
| agent 单轮未处理异常被捕获 | 通过 |
| 当前任务以 `agent_crashed` 失败 | 通过 |
| 重启钩子把 agent 拉回待命 | 通过 |
| 监督者记录 `agent_crashed` 与 `agent_restarted` 事件 | 通过 |
| 崩溃后继续提交任务可正常完成 | 通过 |
| 调度线程对未预期异常做兜底捕获并记录 `scheduler_panic` | 通过 |

命令：

```bash
pytest tests/e2e/test_ga.py -q -k F_SUP_007
```

### 3.3 滚动升级与回滚（F-REL-001）

| 检查项 | 结果 |
| --- | --- |
| 多节点逐个升级并保留 `previous` | 通过 |
| 新版本健康检查失败时不切换该节点 | 通过 |
| 后续节点失败时自动回滚已经切换的节点 | 通过 |
| 手动回滚交换 `current` / `previous` | 通过 |
| 回滚后执行健康检查 | 通过 |

命令：

```bash
pytest tests/release/test_rolling_upgrade.py -q
python scripts/rolling_upgrade.py status --root <部署目录> --json
```

GA 加固相关用例合计：`5 passed`。

## 4. 端到端发布验收（p12 历史记录）

```bash
python scripts/e2e_release.py --report /tmp/opencode/p12-e2e.md --json
```

结果：`{"ok": true, "total": 10, "passed": 10, "failed": 0}`。

覆盖：示例组织校验、运行与导出、确定性回放、单任务过滤、随包录制回放、同配置对比、
缺失声明/损坏录制/分叉录制的稳定错误码、运行期模型故障恢复。

## 5. 文档与发布物

| # | 检查项 | 位置 | 结论 |
| --- | --- | --- | --- |
| 5.1 | 版本与变更记录一致 | `pyproject.toml`、`src/platoon/__init__.py`、`CHANGELOG.md` | 通过 |
| 5.2 | 发布工程说明 | [`docs/RELEASE.md`](RELEASE.md) | 已更新 |
| 5.3 | 滚动升级说明 | [`docs/ROLLING-UPGRADE.md`](ROLLING-UPGRADE.md) | 已新增 |
| 5.4 | 用户指南与 README 的测试数、功能点数 | `README.md`、[`docs/USER-GUIDE.md`](USER-GUIDE.md) | 已同步 |
| 5.5 | 功能文档新增 GA 功能点 | [`FEATURES.md`](../FEATURES.md) F-SUP-006/007、F-REL-001 | 已更新 |
| 5.6 | sdist 包含脚本、文档、测试 | `MANIFEST.in` + `python -m build` 产物 | 通过 |

## 6. 发布签核

本分支内可完成项（P25，Python 3.13.5）：

- [x] 全量测试 `257 passed, 4 skipped`（3.11 / 3.12 矩阵沿用 P15 与 CI 历史证据）
- [x] lint、格式、类型检查通过
- [x] `check_trace.py` 覆盖 `44/44`
- [x] `check_version.py` 三处版本一致
- [x] sdist / wheel 构建成功
- [x] 全新 venv 安装 wheel 并跑通 `run → replay`
- [x] 一键安装 smoke 4/4、一键发布验收 10/10
- [x] 限流、崩溃恢复、滚动升级与回滚用例通过
- [x] README、用户指南、变更日志、发布工程与功能文档同步

由协调者/负责人执行的外部发布动作：

- [ ] 在 `main` 合入本分支并确认 CI 绿
- [ ] 若发布 `Unreleased` 增量，先按语义化版本提升版本号（例如 `1.3.0`）并补 release notes
- [ ] 打新版本 tag（`v1.0.0` 已指向历史提交 `a2b71ae`，不能复用）
- [ ] 上传 PyPI
- [ ] 创建 GitHub Release 并附本清单与验收报告

## 7. 已知边界（不阻塞 GA）

- 仓库内置 scripted 模型；真实云模型适配器由使用者按 `LLMProvider` 接口实现并管理密钥。
- 通信层仍是进程内实现，Zenoh 替换不在本版本范围。
- 滚动升级脚本管理文件系统部署目录；容器编排平台（Kubernetes 等）应使用平台自身的滚动
  发布能力，本脚本可作为健康检查与回滚验证的参考实现。
- 回放承诺纯组织行为；工作区/工具副作用的回放仍待设计。
