# P57 v1.2.0 发布候选独立演练（W57-P1）

- 分支：`p57-rc-rehearsal`
- 基线：`origin/main` 对应提交 `6542e1b`（本地 `main`；含 P56 release-ops 合并）
- 工作树：`/home/appen/cl-lab/cl-w07/work/platoon-p57-rc`
- 日期：2026-12-13
- 环境：Linux 5.15 x86_64 / Python 3.12.16 / 12th Gen Intel i7-12700（20 逻辑核）；pyyaml 6.0.4、pytest 9.2.0
- 结论：**通过**。`rehearse_release.py --profile full` 12/12 步通过；`tests/release` 65 条通过；
  wheel/sdist 在干净 venv 中安装、运行与回放均通过。未修改 `src/`、`pyproject.toml`、
  `CHANGELOG.md`、`README.md`，未触碰 `p57-approval-api-rc`。

## 1. 基线与边界

```bash
cd /home/appen/repos/platoon
git fetch origin --prune
git worktree add -b p57-rc-rehearsal \
  /home/appen/cl-lab/cl-w07/work/platoon-p57-rc 6542e1b
```

说明：`fetch` 后远端 `origin/main` 仍指向 `6da347c`，本地 `main` 为 `6542e1b`
（P56 release-ops 合并已在本地产出、尚未出现在本次 fetch 的远端 ref 中）。按派单给出的当前
提交 `6542e1b` 建分支；本工作包只新增本文件，不改发布代码与发布说明。

## 2. 一键发布演练（full）

命令：

```bash
/tmp/p50-venv/bin/python scripts/rehearse_release.py \
  --profile full \
  --report /tmp/p57/rehearsal-full.md \
  --json
```

结果：退出码 0，`12 通过 / 0 失败 / 0 超时 / 0 错误 / 0 跳过 / 0 计划`。

| # | 步骤 | 状态 | 耗时 s | 退出码 | 说明 |
| ---: | --- | --- | ---: | ---: | --- |
| 1 | version · 版本一致性 | 通过 | 0.0 | 0 | pyproject / 包 / CHANGELOG 一致 |
| 2 | trace · 可追溯性 | 通过 | 0.0 | 0 | MVP 49/49 |
| 3 | lint · ruff check | 通过 | 0.1 | 0 | |
| 4 | format · ruff format --check | 通过 | 0.0 | 0 | |
| 5 | types · mypy | 通过 | 1.2 | 0 | |
| 6 | tests · 全量 pytest | 通过 | 45.6 | 0 | 不设置 `PLATOON_PENDING` |
| 7 | build · sdist + wheel | 通过 | 2.7 | 0 | |
| 8 | artifact · sdist 校验 | 通过 | 0.1 | 0 | 7 项检查全过 |
| 9 | wheel · 干净 venv 安装 | 通过 | 2.0 | 0 | 入口、run、replay 全过 |
| 10 | smoke · 源码 smoke | 通过 | 0.3 | 0 | init → turn → task → replay |
| 11 | install · 一键安装 smoke | 通过 | 3.8 | 0 | 临时 venv + 安装后 smoke |
| 12 | e2e · 端到端发布验收 | 通过 | 0.9 | 0 | 录制、回放、错误恢复 |

本环境没有因平台或依赖缺失而跳过的步骤；`install` 的 POSIX 前置 `bash` 可用。

## 3. 测试计数

```bash
/tmp/p50-venv/bin/python -m pytest tests/release -q
# 65 passed in 8.43s

/tmp/p50-venv/bin/python -m pytest -q
# 559 passed, 4 skipped in 49.70s
```

4 条跳过均为既有平台/自检项：3 条 Windows + PowerShell 专用用例，以及
`tests/harness_selftest/test_harness.py:88` 的 `platoon.api 已存在` 自检。

## 4. 产物与安装后 run → replay

### 4.1 产物

| 项 | 值 |
| --- | --- |
| 版本 | `1.1.0` |
| wheel | `platoon-1.1.0-py3-none-any.whl`（118946 字节）<br>`sha256 bc19f020f220f91ba40d23759a55e2a40f85013af2b5b78b4bdfcd7f6aa801af` |
| sdist | `platoon-1.1.0.tar.gz`（838919 字节，264 个文件）<br>`sha256 5d4d744c232c17736937148aacd3be072a736cb0b70785607d8f60f51d3db689` |

`scripts/verify_artifact.py --dist dist --json`：`ok=true`，filename / integrity / layout /
required / pkg-info / pyproject / package 共 7 项全部通过。

### 4.2 干净 venv 安装与回放

```bash
/tmp/p50-venv/bin/python scripts/verify_release.py --dist dist --json
```

结果：`ok=true`，`version=1.1.0`，`wheel=platoon-1.1.0-py3-none-any.whl`。

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| install-wheel | 通过 | wheel 安装成功 |
| console-entry | 通过 | `platoon 1.1.0` |
| module-entry | 通过 | `python -m platoon --version` → `platoon 1.1.0` |
| installed-run | 通过 | 任务 `t1` 为 `succeeded`，`result={"artifact": "release-1"}`，子任务 `t2/t3` |
| installed-replay | 通过 | 回放校验 `verified=true` |

### 4.3 一键安装 smoke

```bash
bash install.sh --venv /tmp/p57/install-venv \
  --python /tmp/p50-venv/bin/python --json
```

结果：`ok=true`，安装版本 `1.1.0`，4 个阶段全部通过：

| 阶段 | 结果 | 关键输出 |
| --- | --- | --- |
| init | 通过 | 控制台/模块入口可用；org=demo；roles=pm/dev/qa |
| turn | 通过 | scripted 回合 10；录制 run.json |
| task | 通过 | `t1=succeeded`；children=`['t2','t3']`；result=`{'artifact': 'release-1'}` |
| replay | 通过 | `verified=true`；model_calls=10；tasks=`['t1']` |

## 5. 失败项、跳过项与附加观察

- 发布演练：**无失败、无超时、无错误、无跳过**。
- `tests/release`：**65 passed**，无失败。
- 附加检查 `tools/check_docs.py --verify-count` 失败：README 写 `558 passed / 4 skipped`
  （合计 562），本工作树实际收集 563 个用例（559 passed + 4 skipped）。该文件不在本工作包
  允许修改的范围内，因此只记录、不修复。
- 版本号观察：仓库当前 `pyproject.toml` / 包版本 / CHANGELOG 均为 `1.1.0`，本次演练产物也是
  `1.1.0`。如果 v1.2.0 发布候选需要 `1.2.0` 产物，需由发布负责人先完成版本号提升；本工作包
  禁止修改 `pyproject.toml` 与 `CHANGELOG.md`，未代为改动。

## 6. 结论

在 `6542e1b` 上，发布候选的完整演练门槛全部通过：质量门槛、全量测试、构建、sdist 校验、
干净 venv 安装、源码 smoke、一键安装 smoke 与端到端发布验收均成功；安装后的
`run → replay` 也通过，任务产出 `release-1`，回放 `verified=true`。

剩余两项均属于发布流程/文档一致性，而非本次演练的代码失败：产物版本仍为 `1.1.0`，以及
README 测试计数落后于当前收集数。建议由发布负责人确认 v1.2.0 版本号提升与文档计数同步后，
再进入正式发布候选冻结。
