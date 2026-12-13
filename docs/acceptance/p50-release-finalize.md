# P50 发布定稿：版本 1.1.0 与发布物核对

- 分支：`p50-release-finalize`
- 基线：`origin/main@78077b4`（P43～P49 已合入）
- 日期：2026-12-13
- 范围：定稿版本号与 CHANGELOG（覆盖 P43～P49）；逐项核对安装器、CLI 帮助与 README
  安装路径，并记录发布物检查结果。

## 1. 版本定稿

| 位置 | 定稿值 |
| --- | --- |
| `pyproject.toml` `project.version` | `1.1.0` |
| `src/platoon/__init__.py` `__version__` | `1.1.0` |
| `CHANGELOG.md` 最新版本标题 | `## [1.1.0] - 2026-12-13` |

```text
$ python tools/check_version.py
version: 1.1.0
sources: pyproject.toml, src/platoon/__init__.py, CHANGELOG.md
```

版本选择依据：v1.0.0 之后以新增能力为主（成员管理闭环、成员流验收、CLI 示例校验、文档一致性
工具），没有破坏既有 CLI/API 契约，因此按语义化版本提升 minor 到 `1.1.0`；`docs/release-audit.md`
此前也建议下一版本使用 `1.1.0`。

## 2. CHANGELOG 覆盖检查（P43～P49）

| 阶段 | CHANGELOG 条目 | 结果 |
| --- | --- | --- |
| P43 | 文档一致性巡检；P36 健壮性收尾 | 已有 |
| P44 | 组织成员契约补测（本轮补充） | 已有 |
| P45 | 成员管理完整闭环 | 已有 |
| P46 | 成员流端到端验收 | 已有 |
| P47 | 产品上手路径验收 | 已有 |
| P48 | 产品验收迭代；CLI 子命令示例校验 | 已有 |
| P49 | GA 候选回归 | 已有 |
| P50 | 发布定稿（本轮补充） | 已有 |

`Unreleased` 保留为空标题，`1.1.0` 包含上述条目；新增
[`docs/release-notes/v1.1.0.md`](../release-notes/v1.1.0.md) 作为对外发布说明。

## 3. 发布物逐项核对

### 3.1 安装器

```bash
./install.sh --python /path/to/python3.13 \
  --report /tmp/opencode/p50-install.md --json
```

| 检查项 | 实际结果 |
| --- | --- |
| 退出码 | `0` |
| 创建 venv / 引导 pip / 安装包 | 通过（Python 3.13.5） |
| 控制台入口 `platoon --version` | `platoon 1.1.0` |
| 模块入口 `python -m platoon --version` | `platoon 1.1.0` |
| 安装后 smoke | `init → turn → task → replay` 4/4，`t1=succeeded`，`children=[t2, t3]` |
| 安装报告结论 | `通过（4/4）` |

### 3.2 CLI 帮助

```bash
.venv/bin/platoon --help
python tools/check_cli_examples.py
```

| 检查项 | 实际结果 |
| --- | --- |
| `platoon --help` 退出码 | `0` |
| 命令分组 | 组织与任务 / 录制与回放 / 渠道等分组完整 |
| 子命令覆盖 | 14 个，含 `validate` / `run` / `replay` / `compare` / `serve` / 成员与审计命令 |
| `--version` | `platoon 1.1.0` |
| `check_cli_examples.py` | `CLI 示例检查通过：14 个子命令，24 条示例` |

### 3.3 README 安装 → 首次运行

按 README 顺序实测：

```bash
./install.sh            # 本机需 --python 指向 3.13
source .venv/bin/activate
platoon --version       # platoon 1.1.0
./scripts/demo.sh       # t1=succeeded，verified: true
```

README 中的最小闭环同样可复制执行：

```bash
platoon run examples/tutorial/hello-org.yaml \
  --script examples/tutorial/hello-turns.yaml \
  --submit "写一份 hello.txt" --acceptance "文件内容为 hello" --to dev \
  --wait 5 --export run.json --json
platoon replay run.json --json
```

`run` 与 `replay` 均返回 `0`，回放 `verified: true`。README 的版本状态、安装命令、demo 预期与
release notes 链接已同步到 `1.1.0`。

### 3.4 构建与干净安装

```bash
python -m build
python scripts/verify_release.py --json
```

| 检查项 | 实际结果 |
| --- | --- |
| sdist | `dist/platoon-1.1.0.tar.gz` |
| wheel | `dist/platoon-1.1.0-py3-none-any.whl` |
| `verify_release.py` 退出码 | `0` |
| 干净 venv 安装 wheel | 通过 |
| 控制台 / 模块入口 | 通过 |
| 安装后 `run` / `replay` | 通过，`verified: true` |

## 4. 全量门槛

```text
PLATOON_PENDING=xfail pytest tests -q   528 passed, 4 skipped
pytest tests -q                         528 passed, 4 skipped
ruff check / format --check             通过
mypy                                    Success: no issues found
check_trace                             MVP 49/49
check_version                           1.1.0
check_docs --verify-count               528 passed / 4 skipped
check_cli_examples                      14 个子命令，24 条示例
```

跳过项仍为 3 条 Windows/PowerShell 专用用例与 1 条 `platoon.api` 自检。

## 5. 说明

- 本分支只做发布定稿与核对，不改变运行时代码行为，不直接修改 `main`。
- 历史版本证据（`docs/acceptance/w17-*`、`docs/cross-platform.md` 等）保留当时的 `1.0.0`
  产物与测量结果，不随版本提升改写。
- 发布 tag 与 GitHub Release 由协调者在合入 `main` 后创建，步骤见
  [`docs/RELEASE.md`](../RELEASE.md) 第 7 节。
