# W-80 发布演练脚本验收

- 分支：`w80-phase2`（基线 `main@c1986ab`，含 P25 发布候选审计与 P26 开源协议对比）
- 日期：2026-12-13
- 环境：Linux x86_64；Python 3.11.13 / 3.12.11 / 3.13.5；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过**。发布清单收敛为一条可重复、可筛选、可存档的演练命令；三版本全量测试、
  完整 `full` 演练（11/11）与失败/超时路径守护均通过。

## 1. 目标与范围

P25/P26 把发布候选审计做成了人工表格：逐条执行版本、lint、格式、类型、测试、构建、干净安装、
安装 smoke 与端到端验收，再把结果抄进 `docs/release-checklist.md`。这条路径可复核，但重复执行
成本高，且容易漏项或漏记失败输出。

W-80 只做发布工程编排，不改变任何产品行为：

- 新增 `scripts/rehearse_release.py`，按固定顺序编排仓库已有命令；
- 三档配置：`quick`（质量门槛）、`standard`（+ 构建与干净安装）、`full`（+ 两种 smoke 与 e2e）；
- 支持 `--only` / `--skip` / `--python` / `--timeout` / `--fail-fast` / `--dry-run` / `--json` /
  `--report`；
- 失败、超时、启动错误都保留输出尾部，返回非零，并写入 Markdown 报告；
- 演练时移除 `PLATOON_PENDING`，避免未实现用例被记成 xfail；
- `install` 步骤只在 POSIX 且存在 `bash` 时执行，其他环境明确记为跳过。

不改变 `src/`、测试契约、`FEATURES.md` 功能点或版本号。

## 2. 新增文件

| 文件 | 作用 |
| --- | --- |
| `scripts/rehearse_release.py` | 发布演练编排器、Markdown/JSON 报告与失败摘要 |
| `tests/release/test_release_rehearsal.py` | 11 条基线守护：计划顺序、profile、筛选、成功/失败/超时、fail-fast、dry-run、CLI、报告、POSIX 安装步骤；主线续作后共 16 条 |

文档同步：`README.md`、`docs/RELEASE.md`、`docs/USER-GUIDE.md`、`CHANGELOG.md`，并在
`docs/release-checklist.md` 增加本次演练结果。

## 3. 三版本全量测试

命令：

```bash
uv run --extra dev -p 3.11 python -m pytest -q
uv run --extra dev -p 3.12 python -m pytest -q
uv run --extra dev -p 3.13 python -m pytest -q
```

| Python | 结果 |
| --- | --- |
| 3.11 | `268 passed, 4 skipped in 15.92s` |
| 3.12 | `268 passed, 4 skipped in 14.72s` |
| 3.13 | `268 passed, 4 skipped in 17.58s` |

4 个跳过项均为预期跳过：3 条 `tests/acceptance/test_windows_scripts.py` 的 Windows +
PowerShell 专用用例，以及 `tests/harness_selftest/test_harness.py:88` 的
“`platoon.api` 已存在”自检。新增的 11 条发布演练测试包含在上面总数中
（基线 P25 为 `257 passed, 4 skipped`）。

## 4. 完整发布演练

命令：

```bash
uv run --extra dev -p 3.13 python scripts/rehearse_release.py \
  --report /tmp/opencode/w80-rehearsal.md --json
```

结果：`ok=true`，11/11 通过，退出码 0，总耗时约 25 秒（不含依赖安装）。

| # | 步骤 | 状态 | 退出码 | 耗时 s |
| --- | --- | --- | ---: | ---: |
| 1 | version · 版本一致性 | 通过 | 0 | 0.021 |
| 2 | trace · 可追溯性 | 通过 | 0 | 0.014 |
| 3 | lint · `ruff check .` | 通过 | 0 | 0.020 |
| 4 | format · `ruff format --check .` | 通过 | 0 | 0.018 |
| 5 | types · `mypy` | 通过 | 0 | 0.099 |
| 6 | tests · `pytest -q` | 通过 | 0 | 14.816 |
| 7 | build · `python -m build` | 通过 | 0 | 2.593 |
| 8 | wheel · `verify_release.py` | 通过 | 0 | 2.844 |
| 9 | smoke · `smoke_e2e.py --source` | 通过 | 0 | 0.233 |
| 10 | install · `install.sh` 临时 venv | 通过 | 0 | 3.979 |
| 11 | e2e · `e2e_release.py` | 通过 | 0 | 0.691 |

报告摘录：

```text
结论：通过（11 通过 / 0 失败 / 0 超时 / 0 错误 / 0 跳过 / 0 计划）
```

`version` / `trace` 的输出分别为 `version: 1.0.0` 三处一致与 `MVP 44/44`（78 个功能点）。
`wheel` 步骤的 `verify_release.py` 报告 5/5 检查通过；`smoke` 与 `install` 均跑通
`init → turn → task → replay`；`e2e` 报告 `10/10` 通过。

## 5. 快速与失败路径

快速门槛（只读检查，不构建）：

```bash
uv run --extra dev -p 3.13 python scripts/rehearse_release.py --profile quick --json
```

实际跑过的子集与筛选：

```bash
python scripts/rehearse_release.py --only version,trace --json   # 2/2 通过
python scripts/rehearse_release.py --only build,wheel,install   # 3/3 通过
python scripts/rehearse_release.py --list                        # 11 个计划步骤，不执行
```

失败与超时路径由 `tests/release/test_release_rehearsal.py` 守护：

- 子进程退出码 7 → 步骤 `failed`、保留 stderr、CLI 返回 1；
- 子进程超过 0.2s → 步骤 `timeout`、不抛异常、不留下僵尸进程；
- `--fail-fast` → 后续步骤记为 `skipped` 并写明原因；
- `--dry-run` → 所有步骤为 `planned`，伪造解释器没有被执行；
- `--json` / `--report` → 摘要字段与 Markdown 失败详情可复核。

单独运行：

```bash
uv run --extra dev -p 3.13 python -m pytest tests/release/test_release_rehearsal.py -q
# 16 passed（基线 11 条 + 续作加固 5 条）
```

## 6. 边界

- 演练只编排仓库内已有命令，不替代外部发布动作：合入 `main`、提升版本号、创建 tag、上传 PyPI、
  创建 GitHub Release 仍由协调者执行。
- `install` 步骤依赖 POSIX `bash`；Windows 上明确跳过，由现有 PowerShell 安装用例覆盖。
- `e2e` 报告写入临时工作目录，不修改仓库内 `docs/acceptance/p11-release-e2e.md`；需要更新该
  基线报告时仍按 `docs/RELEASE.md` 单独运行 `scripts/e2e_release.py`。
- 演练移除 `PLATOON_PENDING`，因此比 CI 的 xfail 模式更严格；当前 `main` 与分支均可直接通过。

## 7. 复现

```bash
# 三版本测试
uv run --extra dev -p 3.11 python -m pytest -q
uv run --extra dev -p 3.12 python -m pytest -q
uv run --extra dev -p 3.13 python -m pytest -q

# 完整演练与报告
uv run --extra dev -p 3.13 python scripts/rehearse_release.py \
  --report /tmp/opencode/w80-rehearsal.md --json

# 仅看计划
python scripts/rehearse_release.py --list
```

## 8. 主线续作复验（2026-12-13，`w80-release-drill`）

W-80 初版合入 `main` 后，主线又合入了 P28 用户旅程硬化与 W-81 多成员组织。本次续作从最新
`origin/main@8b60071` 新建 `w80-release-drill`，在保留原 11 个发布门槛与 11 条基线守护的前提下，
只加固演练脚本的失败路径并刷新证据。

### 8.1 脚本加固

| 场景 | 初版行为 | 续作行为 |
| --- | --- | --- |
| 步骤超时 | 只终止直接子进程，pip / pytest 孙进程可能残留 | POSIX 上以独立进程组启动，超时后 `killpg` 终止整棵进程树 |
| 解释器不存在 / 命令构造失败 | 可能抛异常中断整场演练 | 转为 `error`，保留错误说明，CLI 返回 1 |
| POSIX 缺少 `bash` 等依赖 | 静默记为 `skipped`，整场仍可能显示通过 | 记为 `error`，明确指出缺失的可执行文件 |
| 子进程输出含非法 UTF-8 | 解码异常可能中断报告生成 | 固定 UTF-8 解码并对非法字节做替换 |
| 报告环境 | 只记录分支与提交 | 额外记录工作树是否干净，便于判断证据是否来自未提交改动 |

新增 5 条守护：超时终止整个进程组、缺失解释器、缺失必需依赖、命令构造失败、非法 UTF-8 输出。
`tests/release/test_release_rehearsal.py` 由 11 条增至 16 条。

### 8.2 全量测试

```bash
PLATOON_PENDING=xfail uv run --extra dev -p 3.11 python -m pytest -q
PLATOON_PENDING=xfail uv run --extra dev -p 3.12 python -m pytest -q
PLATOON_PENDING=xfail uv run --extra dev -p 3.13 python -m pytest -q
```

| Python | 结果 |
| --- | --- |
| 3.11 | `319 passed, 4 skipped in 28.91s` |
| 3.12 | `319 passed, 4 skipped in 26.84s` |
| 3.13 | `319 passed, 4 skipped in 26.44s` |

4 个跳过项仍是 3 条 Windows/PowerShell 专用用例与 1 条既有 harness 自检。

### 8.3 完整发布演练

```bash
python scripts/rehearse_release.py --report /tmp/opencode/w80-release-drill.md --json
```

结果：`ok=true`，11/11 通过，退出码 0。

| # | 步骤 | 状态 | 退出码 | 耗时 s |
| --- | --- | --- | ---: | ---: |
| 1 | version · 版本一致性 | 通过 | 0 | 0.022 |
| 2 | trace · 可追溯性 | 通过 | 0 | 0.016 |
| 3 | lint · `ruff check .` | 通过 | 0 | 0.019 |
| 4 | format · `ruff format --check .` | 通过 | 0 | 0.019 |
| 5 | types · `mypy` | 通过 | 0 | 0.075 |
| 6 | tests · `pytest -q` | 通过 | 0 | 26.857 |
| 7 | build · `python -m build` | 通过 | 0 | 2.880 |
| 8 | wheel · `verify_release.py` | 通过 | 0 | 2.716 |
| 9 | smoke · `smoke_e2e.py --source` | 通过 | 0 | 0.251 |
| 10 | install · `install.sh` 临时 venv | 通过 | 0 | 3.871 |
| 11 | e2e · `e2e_release.py` | 通过 | 0 | 0.795 |

`trace` 输出 `MVP 49/49`（83 个功能点）；`version` 输出 `version: 1.0.0` 三处一致。
