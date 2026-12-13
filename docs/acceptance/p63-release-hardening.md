# P63 发布加固：守卫整合与发布清单一致性

- 分支：`p63-release-hardening`
- 基线：`origin/main@b5fb7a6`（P61 验收基准与 P62 性能守卫合入后）
- 日期：2026-12-13
- 环境：Linux 5.15 x86_64，12th Gen Intel i7-12700，20 逻辑核（共享容器）；
  Python 3.12.16；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过**。P61 基准与 P62 守卫完成整合回归，新增 5 条守卫边界用例；
  发布清单的安装 / 升级 / 回滚命令与 `install.sh` / `install.ps1` /
  `rolling_upgrade.py` 实际参数一致；全量 `632 passed, 4 skipped`。

## 1. 目标

本轮不新增业务功能，只做两件发布加固：

1. 把 P61 的发布后基准观察线与 P62 的默认阈值守卫接起来，并补齐守卫本身的边界用例，
   避免阈值、场景参数或冷启动规则悄悄失效；
2. 核对发布检查清单中的安装、升级、回滚命令是否仍与脚本真实支持的能力一致，
   修正文档漂移并用默认测试守住。

## 2. 变更

| 文件 | 变更 |
| --- | --- |
| `tests/bench/test_bench_thresholds.py` | 新增 5 条边界用例；增加阈值配置校验与 P61 基线整合 |
| `tests/release/test_release_checklist_scripts.py` | 新增 6 条发布清单 / 脚本一致性守护 |
| `install.sh`、`install.ps1` | wheel 示例与标题版本由 `1.0.0` 更新为 `1.2.0` |
| `docs/tutorial/01-install.md` | 安装示例更新到 `1.2.0`；注明 PowerShell 暂不支持 `-Reuse` |
| `docs/ROLLING-UPGRADE.md` | 升级目录与 wheel 示例更新到 `1.2.0` |
| `docs/RELEASE.md` | tag 推送示例移除过期分支名 |
| `scripts/rolling_upgrade.py`、`scripts/verify_release.py` | 文档串与帮助去掉写死的 `1.0` |
| `docs/release-checklist.md` | 新增 P63 复验小节、显式安装/升级/回滚命令与当前计数 |
| `README.md`、`docs/USER-GUIDE.md`、`docs/ROADMAP.md`、`CHANGELOG.md` | 同步 P63 结果与 `632 passed, 4 skipped` |

## 3. P61 基准 × P62 守卫整合回归

### 3.1 整合方式

- `thresholds.json` 仍是唯一阈值来源；`_matches` 保持“预算声明参数是基准参数的子集”
  的语义，允许基准额外记录 `chars` / `yaml_bytes` / `unit` 等描述性字段。
- 新增 `_validate_budgets`：阈值必须是有限正数、必须有 `reason`，同一
  `suite + scenario + params` 只能出现一次。
- 新增 `P61_ACCEPTANCE_BASELINES`：从 `docs/benchmarks.md` 第 10 节取 9 条关键路径的
  发布后中位数，要求每条都能匹配到唯一阈值，且阈值至少保留 **2×** 余量。

| P61 关键路径 | 观测中位 | P62 阈值 | 余量 |
| --- | ---: | ---: | ---: |
| `spec/load[roles=50]` | 7.574 ms | 60 ms | 7.9× |
| `decision/build-messages[context=large]` | 0.0181 ms | 1.0 ms | 55× |
| `decision/decide[outcome=valid]` | 0.0016 ms | 0.2 ms | 125× |
| `pipeline/action-delegate` | 0.0093 ms | 0.5 ms | 54× |
| `pipeline/scheduler-call` | 0.0153 ms | 0.5 ms | 33× |
| `e2e/launch[roles=1]` | 2.203 ms | 30 ms | 14× |
| `e2e/task-direct[path=human->w1]` | 0.227 ms | 3.0 ms | 13× |
| `e2e/task-pm[path=human->pm->w1->pm]` | 0.383 ms | 4.0 ms | 10× |
| `e2e/task-throughput[tasks_per_round=10,rounds=4]` | 0.273 ms | 3.0 ms | 11× |

### 3.2 新增守卫边界用例

1. **阈值闭区间**：中位数恰好等于上限时通过，增加 `1e-6` 后必须失败；
2. **冷启动 3× 严格边界**：首样本恰好等于其余中位数的 3 倍时保留，严格大于才丢弃；
3. **参数匹配边界**：预算参数缺失或值不同不命中；基准额外记录描述性参数仍命中；
4. **P61 基线整合**：9 条发布后关键路径都必须有唯一阈值，且余量 ≥2×；
5. **配置边界**：重复场景，以及 0 / 负数 / `NaN` / `Inf` 阈值都必须被拒绝。

结果：

```text
$ PYTHONPATH=src python -m pytest tests/bench/test_bench_thresholds.py -q
26 passed in 0.74s
```

P62 合入时为 `21 passed`（18 个场景 + 3 条自检），本轮增加 5 条边界用例。

## 4. 发布清单与脚本一致性

新增 `tests/release/test_release_checklist_scripts.py`，从脚本帮助读取真实能力，再与
`docs/RELEASE.md`、`docs/ROLLING-UPGRADE.md`、`docs/release-checklist.md` 和安装教程对照。

| # | 检查项 | 结果 |
| --- | --- | --- |
| 1 | 安装示例引用当前版本 | `install.sh`、`install.ps1`、RELEASE 与教程的 wheel 示例均为 `1.2.0` |
| 2 | `install.sh` 选项一致 | 文档使用的 `--venv/--python/--dev/--reuse/--wheel/--no-smoke/--report/--json` 均由脚本实现 |
| 3 | `install.ps1` 开关一致 | `-Venv/-Python/-Dev/-Wheel/-NoSmoke/-Report/-Json` 与教程一致；`-Reuse` 未提供且文档已注明 |
| 4 | 滚动升级子命令与选项 | `upgrade` / `rollback` / `status` 及全部参数与 `--help` 一致 |
| 5 | 文档引用的脚本存在 | RELEASE / ROLLING-UPGRADE / 检查单引用的 `scripts/*`、`tools/*` 全部存在 |
| 6 | 清单覆盖三阶段 | 检查单同时包含 POSIX/Windows 安装、升级、回滚与 `test_rolling_upgrade.py` 入口 |

核对中修正的真实漂移：

- `install.sh`、`install.ps1` 与安装教程仍把 wheel 示例写成 `platoon-1.0.0-...`；
- `docs/ROLLING-UPGRADE.md` 与 `scripts/rolling_upgrade.py` 的示例仍使用 `1.0.0`；
- `docs/RELEASE.md` 的 tag 推送命令仍指向已过期的 `p57-approval-api-rc`；
- 教程称 PowerShell 脚本“功能等价”，但 `install.ps1` 实际没有 `-Reuse`；
- `scripts/verify_release.py` 的帮助与文档串写死“1.0”。

结果：

```text
$ PYTHONPATH=src python -m pytest tests/release/test_release_checklist_scripts.py -q
6 passed in 0.05s
```

## 5. 验收命令

| 检查项 | 命令 | 结果 |
| --- | --- | --- |
| 守卫与发布一致性 | `pytest tests/bench tests/release -q` | `110 passed` |
| 全量测试 | `PYTHONPATH=src python -m pytest tests -q` | `632 passed, 4 skipped` |
| Lint | `ruff check .` | All checks passed |
| 格式 | `ruff format --check .` | 261 files already formatted |
| 类型 | `mypy` | Success: no issues found in 49 source files |
| 可追溯性 | `python tools/check_trace.py` | 功能点 84，MVP 50/50 |
| 文档一致性 | `python tools/check_docs.py --verify-count` | 632 passed / 4 skipped |
| CLI 示例 | `python tools/check_cli_examples.py` | 15 个子命令，27 + 6 条示例通过 |

跳过项仍为 3 条 Windows/PowerShell 专用用例与 1 条 `platoon.api` 已存在的自检。

## 6. 结论与边界

- 守卫现在同时覆盖“当前中位数是否数量级退化”和“阈值是否仍高于已发布 P61 基线”；
  阈值被误降、场景参数改名或冷启动规则变化都会在默认 `pytest` 中暴露。
- 发布清单一致性守护只校验命令、选项、版本与脚本路径，不替代真实安装 / 升级行为；
  后者继续由 `tests/release` 的安装、演练与滚动升级用例覆盖。
- 本轮不修改业务行为、录制格式或错误码语义，不创建 tag，也不直接修改 `main`。
