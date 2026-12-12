# P15 发布检查单复验

> 复验日期：2026-12-12
> 分支：`p15-release-audit`（基线 `main@dd3fea5`，不修改 `main`）
> 环境：Linux 5.15 x86_64；uv 0.8.2；Python 3.11.13 / 3.12.11 / 3.13.5
> 结论：**通过**。`docs/release-checklist.md` 第 1–3 节已在本分支真实重跑；构建、干净 venv
> 安装与安装后 smoke（不传 `--source`）全部通过。

## 1. 环境与命令

| 项目 | 值 |
| --- | --- |
| 仓库 | `/home/appen/repos/platoon` |
| 基线 | `origin/main@dd3fea5`（含 p13-test-infra / W-73） |
| 分支 | `p15-release-audit` |
| uv | 0.8.2 |
| Python | 3.11.13 / 3.12.11 / 3.13.5（uv 管理） |
| pytest | 9.2.0（dev extra） |

全量测试命令统一为：

```bash
PLATOON_PENDING=xfail uv run --extra dev -p <3.11|3.12|3.13> pytest tests/ -q
```

> `uv run -p <版本> pytest` 只安装运行时依赖，pytest/ruff/mypy 来自 `dev` extra；裸命令会报
> `Failed to spawn: pytest`。仓库文档 [`docs/RELEASE.md`](../RELEASE.md) 已使用
> `--extra dev`，本轮按该文档执行，不需要修改产品代码。

## 2. 质量门槛

| # | 检查项 | 命令 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 1.1 | 全量测试（3.11） | `PLATOON_PENDING=xfail uv run --extra dev -p 3.11 pytest tests/ -q` | `207 passed, 1 skipped` | 通过 |
| 1.2 | 全量测试（3.12） | `PLATOON_PENDING=xfail uv run --extra dev -p 3.12 pytest tests/ -q` | `207 passed, 1 skipped` | 通过 |
| 1.3 | 全量测试（3.13） | `PLATOON_PENDING=xfail uv run --extra dev -p 3.13 pytest tests/ -q` | `207 passed, 1 skipped` | 通过 |
| 1.4 | Lint | `uv run --extra dev -p 3.13 ruff check .` | `All checks passed!` | 通过 |
| 1.5 | 格式 | `uv run --extra dev -p 3.13 ruff format --check .` | `149 files already formatted` | 通过 |
| 1.6 | 类型检查 | `uv run --extra dev -p 3.13 mypy` | `Success: no issues found in 38 source files` | 通过 |
| 1.7 | 可追溯性 | `uv run --extra dev -p 3.13 python tools/check_trace.py` | `MVP 35/35`（69 个功能点） | 通过 |
| 1.8 | 版本一致性 | `uv run --extra dev -p 3.13 python tools/check_version.py` | `version: 1.0.0`，三处来源一致 | 通过 |

三个 Python 版本的用例数一致；不设置 `PLATOON_PENDING` 时 3.13 复跑同样为
`207 passed, 1 skipped`。唯一跳过项是
`tests/harness_selftest/test_harness.py:88` 的“`platoon.api` 已存在”自检，属于预期跳过，
不是用 skip/xfail 绕过验收。

## 3. 构建与干净安装

| # | 检查项 | 命令 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 2.1 | 构建 sdist 与 wheel | `uv run --extra dev -p 3.13 python -m build` | `platoon-1.0.0.tar.gz`、`platoon-1.0.0-py3-none-any.whl` | 通过 |
| 2.2 | wheel 在全新 venv 安装 | `uv run --extra dev -p 3.13 python scripts/verify_release.py --json` | 5/5 检查通过 | 通过 |
| 2.3 | 控制台入口 | `verify_release.py` 内 `platoon --version` | `platoon 1.0.0` | 通过 |
| 2.4 | 模块入口 | `verify_release.py` 内 `python -m platoon --version` | `platoon 1.0.0` | 通过 |
| 2.5 | 安装后示例闭环 | `verify_release.py` 内 `run → export → replay` | `t1=succeeded`，回放 `verified=true` | 通过 |

产物：

```text
dist/platoon-1.0.0-py3-none-any.whl   约 76 KB
dist/platoon-1.0.0.tar.gz            约 545 KB
```

`verify_release.py --json` 的 5 项检查：

| 检查 | 结果 |
| --- | --- |
| `install-wheel` | 通过 |
| `console-entry` | `platoon 1.0.0` |
| `module-entry` | `platoon 1.0.0` |
| `installed-run` | `t1=succeeded`，`children=[t2, t3]`，`result={"artifact": "release-1"}` |
| `installed-replay` | `verified=true`，`model_calls=10` |

## 4. 安装后 smoke（不传 `--source`）

为避免被源码树干扰，本轮单独创建 venv 并安装 wheel：

```bash
uv venv --python 3.13 /tmp/opencode/p15-smoke-venv
uv pip install --python /tmp/opencode/p15-smoke-venv/bin/python \
  dist/platoon-1.0.0-py3-none-any.whl
PYTHONPATH= uv run --extra dev -p 3.13 python scripts/smoke_e2e.py \
  --platoon /tmp/opencode/p15-smoke-venv/bin/platoon \
  --python /tmp/opencode/p15-smoke-venv/bin/python \
  --json
```

结果：`ok: true`，4/4 阶段通过，没有使用 `--source`。

| 阶段 | 结果 |
| --- | --- |
| `init` | `version=1.0.0`；`org=demo`；`roles=pm/dev/qa` |
| `turn` | `scripted` 回合=10；`roles=pm/dev/qa`；录制 `run.json` |
| `task` | `t1=succeeded`；`children=[t2, t3]`；`result={"artifact": "release-1"}` |
| `replay` | `verified=true`；`model_calls=10`；单任务过滤 `tasks=[t1]` |

## 5. 第 3 节 GA 加固用例

| 命令 | 结果 |
| --- | --- |
| `pytest tests/e2e/test_ga.py -q -k F_SUP_006` | `2 passed, 1 deselected` |
| `pytest tests/e2e/test_ga.py -q -k F_SUP_007` | `1 passed, 2 deselected` |
| `pytest tests/release/test_rolling_upgrade.py -q` | `2 passed` |

合计 `5 passed`，与 p12 检查单的 GA 加固覆盖一致。

## 6. 发现的不符项与处理

| 不符项 | 处理 |
| --- | --- |
| `docs/release-checklist.md` 顶部仍是 p12/W18 时点，测试数为 148/155 | 新增“P15 复验结果”表，回写 207/1、149 files、38 source files、69 功能点；旧表标记为 p12 历史记录 |
| `README.md` 写 `162 passed, 1 skipped` | 更新为 `207 passed, 1 skipped` |
| `docs/USER-GUIDE.md` 写 162 passed、67 个功能点 | 更新为 207 passed、69 个功能点（MVP 35/35） |
| `docs/coordinator/08-reference.md` 写 67 个功能点、63 个 MVP 用例且“全部未实现” | 更新为 69 个功能点、111 个 MVP 用例、覆盖 35/35，并改名为“当前进度” |
| `docs/RELEASE.md` 的多 Python 结果仍指向 P11 矩阵 | 改为指向本报告；P11 矩阵加“历史记录”说明 |
| 裸 `uv run -p <版本> pytest` 找不到 pytest | 记录原因：dev 依赖在 `--extra dev`；按 `docs/RELEASE.md` 使用 `uv run --extra dev -p ...`，不改产品代码 |

本轮没有发现产品行为缺陷，`src/` 未改动；因此没有“先写失败测试”的红绿周期。所有变更都是
发布证据与文档同步。

## 7. 签核

- [x] 3.11 / 3.12 / 3.13 全量测试通过：`207 passed, 1 skipped`
- [x] `ruff check .` 通过
- [x] `ruff format --check .` 通过：`149 files already formatted`
- [x] `mypy` 通过：`38 source files`
- [x] `check_trace.py` 覆盖 `MVP 35/35`（69 个功能点）
- [x] `check_version.py` 三处版本一致：`1.0.0`
- [x] `python -m build` 生成 sdist + wheel
- [x] `scripts/verify_release.py` 干净 venv 5/5 通过
- [x] 安装后 smoke 4/4 通过，未传 `--source`
- [x] 第 3 节 GA 加固用例 5/5 通过
- [x] 发布检查单、README、用户指南、发布工程与协调者速查已同步

## 8. 结论

P15 在最新 `main@dd3fea5` 上完整复验了发布检查单第 1–3 节：三 Python 版本全量测试、静态检查、
构建、干净安装与安装后 smoke 全部通过。未发现产品行为缺陷；本轮只同步了过期的发布数字与证据链接。
