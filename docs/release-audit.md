# P25 发布候选审计

- 分支：`p25-release-candidate`（基线 `main@3e18c93`，不修改 `main`）
- 日期：2026-12-13
- 环境：Linux x86_64；Python 3.13.5（仓库 `.venv`）；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过（发布候选审计）**。版本元数据、控制台/模块入口、构建、干净 venv 安装与回放
  链路均通过；发现并修复 README / 用户指南的测试计数漂移，并把 P25 结果补进发布检查清单。
  当前 `main` 仍使用 `1.0.0` 元数据，且 `v1.0.0` tag 落后 `main` 50 个提交；若要把
  `Unreleased` 增量对外发布，需先按发布工程提升版本号并创建新 tag（见第 6 节）。

## 1. 审计范围

1. **版本与入口**：`pyproject.toml`、`src/platoon/__init__.py`、`CHANGELOG.md` 三处版本；
   `[project.scripts] platoon`、`platoon --version`、`python -m platoon --version`；wheel 内入口。
2. **README / CHANGELOG 与实现一致性**：状态描述、测试计数、功能点计数、快速上手命令、
   HTTP / 用量说明、发布命令、文档链接。
3. **发布清单**：`docs/release-checklist.md` 的最新复验数字、跳过项说明、发布前动作。
4. **发布物**：sdist / wheel 构建、干净 venv 安装、安装后 smoke、`run → export → replay`、
   端到端发布验收。
5. **门槛等价性**：仓库是 Python 3.11+ 项目，没有 Go 模块，`go build ./... && go vet ./... &&
   go test ./...` 不适用；使用仓库既有的 pytest / ruff / mypy / check_trace / check_version
   作为等价门槛。

## 2. 质量门槛

| # | 检查项 | 命令 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 2.1 | 全量测试 | `.venv/bin/python -m pytest -q` | `257 passed, 4 skipped in 14.94s` | 通过 |
| 2.2 | Lint | `.venv/bin/ruff check .` | `All checks passed!` | 通过 |
| 2.3 | 格式 | `.venv/bin/ruff format --check .` | `162 files already formatted` | 通过 |
| 2.4 | 类型检查 | `.venv/bin/mypy` | `Success: no issues found in 39 source files` | 通过 |
| 2.5 | 可追溯性 | `.venv/bin/python tools/check_trace.py` | `功能点 78 个，其中 MVP 44 个；已有测试覆盖的 MVP：44/44` | 通过 |
| 2.6 | 版本一致性 | `.venv/bin/python tools/check_version.py` | `version: 1.0.0`，三处来源一致 | 通过 |

4 个跳过项均为预期跳过：

- `tests/acceptance/test_windows_scripts.py` 的 3 条 Windows + PowerShell 专用用例（Linux 由
  `test_user_journey.py` 覆盖）；
- `tests/harness_selftest/test_harness.py` 的 “`platoon.api` 已存在” 自检。

## 3. 版本号与可执行入口

| # | 检查项 | 证据 | 结论 |
| --- | --- | --- | --- |
| 3.1 | `pyproject.toml` 版本 | `version = "1.0.0"` | 一致 |
| 3.2 | 包版本 | `src/platoon/__init__.py` 中 `__version__ = "1.0.0"` | 一致 |
| 3.3 | CHANGELOG 最新版本标题 | `## [1.0.0] - 2026-12-12` | 一致 |
| 3.4 | 控制台脚本声明 | `[project.scripts] platoon = "platoon.cli:main"` | 存在 |
| 3.5 | 控制台入口 | `.venv/bin/platoon --version` → `platoon 1.0.0` | 通过 |
| 3.6 | 模块入口 | `.venv/bin/python -m platoon --version` → `platoon 1.0.0` | 通过 |
| 3.7 | wheel 入口 | 干净 venv 安装后控制台/模块入口均为 `platoon 1.0.0` | 通过 |

## 4. 文档与实现一致性

| # | 检查项 | 审计前 | 处理 | 结论 |
| --- | --- | --- | --- | --- |
| 4.1 | README 当前测试数 | `249 passed, 4 skipped` | 同步为 `257 passed, 4 skipped` | 已修复 |
| 4.2 | 用户指南“30 秒验证”预期 | `249 passed, 4 skipped` | 同步为 `257 passed, 4 skipped` | 已修复 |
| 4.3 | 用户指南“当前能力边界” | `249 passed / 4 skipped` | 同步为 `257 passed / 4 skipped` | 已修复 |
| 4.4 | 功能点计数 | `FEATURES.md` 78 个（MVP 44 / V2 27 / 后续 7） | 与 `VISION.md`、`check_trace.py` 一致 | 通过 |
| 4.5 | README / 文档本地链接 | 扫描 70 个 Markdown 文件 | 0 个失效本地链接 | 通过 |
| 4.6 | CHANGELOG | `Unreleased` 记录 W-40 / HTTP 渠道 / 用量 / CLI 契约 / W-73 / P22 等增量 | 与当前实现和验收文档一致 | 通过 |
| 4.7 | 发布检查清单 | 最新第 0 节仍是 P18 的 `219 passed, 1 skipped` | 新增 P25 第 0 节，P18 降为历史记录 | 已修复 |

## 5. 发布物与安装链路

| # | 检查项 | 命令 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 5.1 | 构建 sdist / wheel | `.venv/bin/python -m build` | `platoon-1.0.0.tar.gz`（608,273 B）、`platoon-1.0.0-py3-none-any.whl`（81,804 B） | 通过 |
| 5.2 | 干净 venv 安装 wheel | `.venv/bin/python scripts/verify_release.py --json` | `ok: true`，5/5：install-wheel / console-entry / module-entry / installed-run / installed-replay | 通过 |
| 5.3 | 一键安装 + 安装后 smoke | `./install.sh --venv /tmp/opencode/p25-venv --python .venv/bin/python --wheel dist/platoon-1.0.0-py3-none-any.whl --json` | `init → turn → task → replay` 4/4；`t1=succeeded`，`verified=true` | 通过 |
| 5.4 | 端到端发布验收 | `.venv/bin/python scripts/e2e_release.py --report /tmp/opencode/p25-e2e.md --json` | `{"ok": true, "total": 10, "passed": 10, "failed": 0}` | 通过 |

说明：本机 PATH 上只有 `python3=3.8.10`，没有 `python3.13/3.12/3.11`，因此 5.3 显式传入
`--python .venv/bin/python`（3.13.5）。这与 README 和 `install.sh --help` 的解释器回退说明一致，
不是脚本缺陷。

## 6. 发现与处理

| # | 发现 | 影响 | 处理 |
| --- | --- | --- | --- |
| 6.1 | README 和用户指南仍写 `249 passed, 4 skipped`，当前实际为 `257 passed, 4 skipped` | 发布文档数字漂移，容易误导验收 | 已同步 README 与用户指南 |
| 6.2 | 发布检查清单最新第 0 节仍是 P18 的 `219 passed, 1 skipped` | 无法直接作为 P25 候选发布证据 | 新增 P25 第 0 节，P18 明确标为历史记录 |
| 6.3 | 当前 `main` 的版本元数据仍是 `1.0.0`，但 `Unreleased` 已包含 1.0 之后的大量增量；`v1.0.0` tag 指向 `a2b71ae`，落后 `main` 50 个提交 | 若直接以 `1.0.0` 发布当前 `main`，会与既有 tag/发布物混淆 | 本次只做审计，不擅自提升版本；发布前需按 `docs/RELEASE.md` 提升为下一版本（建议 `1.1.0`），补 release notes 并创建新 tag |
| 6.4 | 本地残留的忽略目录 `build/` 会遮蔽已安装的 `build` 包，导致 `python -m build` 报 `No module named build.__main__` | 仅影响本地构建环境，不影响干净 checkout | 清理 `build/`、`dist/` 后重建通过；`build/` 已在 `.gitignore` 中 |

## 7. 未补缺口与发布前动作

- **版本提升**：若发布 `Unreleased` 增量，需要把 `pyproject.toml`、`src/platoon/__init__.py`、
  `CHANGELOG.md` 同步到新版本（建议 `1.1.0`），并新增对应 release notes。
- **tag 与 GitHub Release**：当前 `v1.0.0` tag 指向旧提交；新版本发布时需创建新的 annotated tag，
  并由协调者上传 PyPI / 创建 GitHub Release 页面。
- **多 Python 矩阵**：本次门槛在 Python 3.13.5 上执行；3.11 / 3.12 矩阵沿用 P15 历史证据，
  CI 仍会在三个版本上运行全量测试。
- **真实云模型与外部副作用回放**：仍按 `CHANGELOG.md` 和用户指南的已知边界保留，不属于本次
  发布候选阻塞项。

## 8. 结论

当前 `p25-release-candidate` 满足发布候选的代码与文档门槛：全量测试、lint、格式、类型、
可追溯性与版本一致性全绿；sdist / wheel 可构建；wheel 可在干净 venv 安装并通过控制台/模块
入口、运行与确定性回放；一键安装 smoke 与端到端发布验收均通过。

本次审计修复了文档测试计数漂移，并补充了 P25 发布清单证据。真正对外发布前，唯一需要协调者
决策的是版本号与 tag：如果发布范围包含 `Unreleased` 增量，应先提升到 `1.1.0` 再签核。
