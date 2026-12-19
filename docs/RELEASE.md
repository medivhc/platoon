# Platoon 1.2 发布工程

本文说明如何校验版本、一键安装、构建 1.2 包、在干净环境验证 wheel、完成安装后 smoke，并跑完
发布前的端到端验收。

## 1. 版本策略

1.2 的版本号只有一个逻辑来源，但落在这三处，必须同时更新：

| 位置 | 字段 |
| --- | --- |
| `pyproject.toml` | `project.version` |
| `src/platoon/__init__.py` | `__version__` |
| `CHANGELOG.md` | 最新 `## [x.y.z]` 标题 |

一致性检查：

```bash
python tools/check_version.py
# version: 1.2.1
# sources: pyproject.toml, src/platoon/__init__.py, CHANGELOG.md
```

不一致时脚本返回 1，并列出各来源的实际版本。CI 的 Lint 任务会执行这项检查。

## 2. 一键安装与安装后 smoke

仓库根目录提供 `install.sh`，把「创建 venv → pip 安装 → 验证入口 → smoke e2e」收敛为一条命令：

```bash
./install.sh
```

常用选项：

```bash
./install.sh --dev                                        # 可编辑安装 + 开发依赖
./install.sh --python python3.12                          # 指定解释器
./install.sh --venv /opt/platoon-venv                     # 自定义虚拟环境
./install.sh --wheel dist/platoon-1.2.1-py3-none-any.whl  # 从 wheel 安装
./install.sh --no-smoke                                   # 只安装
./install.sh --report docs/acceptance/w17-install-smoke.md
./install.sh --json                                       # 最后输出 JSON 摘要
```

venv 使用 `python -m venv --without-pip` 创建，不依赖 `ensurepip`；pip 由
`scripts/bootstrap_pip.sh` 引导：优先 `uv pip install --python <venv-python> pip`，uv 不可用或
失败时下载 `get-pip.py` 回退。这样可避开部分 uv 管理 Python 3.12 环境中 `-m ensurepip`
退出码 1 导致的安装中断。两条路径都失败时脚本会提示检查网络、安装 uv 或手动安装 pip。
已有可用 `.venv` 时可用 `--reuse` 跳过 pip 引导与安装，适合离线验收。

Debian/Ubuntu 最小系统可能没有安装 `python3-venv`。`install.sh` 在创建 venv 前探测
`venv` / `ensurepip`；缺少时立即退出并提示 `sudo apt install python3.12-venv`（或
`python3-venv`），不会把缺失系统包误报成网络问题。

安装脚本会验证：

1. 解释器版本 >= 3.11；
2. `platoon --version` 与 `python -m platoon --version` 都输出 `platoon 1.2.1`；
3. 可选地执行安装后 smoke。

安装后 smoke 由 `scripts/smoke_e2e.py` 驱动，只通过真实 CLI 子进程工作：

| 阶段 | 验证内容 |
| --- | --- |
| `init` | 生成组织声明与回合脚本；`platoon validate`、控制台入口、模块入口可用 |
| `turn` | pm / dev / qa 的 scripted 回合执行，导出录制 |
| `task` | 根任务 `t1` 成功，`children=[t2, t3]`，结果 `{"artifact": "release-1"}` |
| `replay` | 确定性回放 `verified=true`，单任务过滤只输出 `t1` |

单独运行：

```bash
python scripts/smoke_e2e.py
python scripts/smoke_e2e.py --platoon .venv/bin/platoon --python .venv/bin/python --json
python scripts/smoke_e2e.py --report docs/acceptance/w17-install-smoke.md
```

仓库内的发布守护测试使用 `python scripts/smoke_e2e.py --source --json`：它把 `src` 放进子进程
`PYTHONPATH`，因此不依赖开发机是否装过 Platoon；安装后验收不要加 `--source`，否则可能掩盖
安装产物本身的问题。

## 3. 构建

`build` 包含在 `.[dev]` 中；如果当前 venv 只跑过默认安装，先 `./install.sh --dev`，或在已激活的
venv 里执行 `python -m pip install -e ".[dev]"`。

```bash
python -m build
```

产物：

```text
dist/platoon-1.2.1.tar.gz
dist/platoon-1.2.1-py3-none-any.whl
```

sdist 通过 `MANIFEST.in` 带上 CHANGELOG、release notes、文档、示例、脚本、测试与发布工具。构建依赖
`build>=1`，已包含在 `.[dev]` 中。

## 4. 发布物校验与干净环境安装验证

### 4.1 sdist 完整性与版本一致性

```bash
python -m build --sdist
python scripts/verify_artifact.py
python scripts/verify_artifact.py --dist dist --json
python scripts/verify_artifact.py --artifact dist/platoon-1.2.1.tar.gz --sha256 "$(sha256sum dist/platoon-1.2.1.tar.gz | cut -d' ' -f1)"
```

脚本从 `dist/` 找到与 `pyproject.toml` 版本一致的 tarball，并检查：

1. 文件名、`PKG-INFO`、归档内 `pyproject.toml` 与 `src/platoon/__init__.py` 版本一致；
2. gzip/tar 可完整读取（CRC 校验通过），成员路径不含绝对路径、盘符或 `..`；
3. 归档只有一个名为 `platoon-<version>` 的顶层目录，且必需文件齐全；
4. 提供 `--sha256` 时产物哈希必须匹配。

全部通过返回 0，校验失败返回 1，找不到产物返回 2；`--json` 输出机器可读摘要。

### 4.2 干净环境安装 wheel

```bash
python scripts/verify_release.py
```

脚本会：

1. 从 `dist/` 找到与 `pyproject.toml` 版本一致的 wheel；
2. 创建全新 venv 并安装 wheel；
3. 在仓库外执行 `platoon --version` 与 `python -m platoon --version`；
4. 用安装后的命令跑一次示例组织 `run → export → replay`。

全部通过时返回 0。`--json` 输出机器可读摘要，`--dist` 可指定其他产物目录。

## 5. 一键端到端验收

```bash
python scripts/e2e_release.py
```

验收链路：

- 录制：校验示例组织，运行并导出 `run.json`；
- 回放：确定性回放、重复回放一致、单任务过滤、随包录制回放、同配置对比；
- 错误恢复：缺失声明、缺失/结构缺失/空/损坏录制、未知任务与分叉录制的稳定错误码与定位；
- 运行期恢复：模型运行期故障后组织继续可用的 e2e 用例。

默认报告写到 [`docs/acceptance/p11-release-e2e.md`](acceptance/p11-release-e2e.md)。`--skip-runtime`
可跳过 pytest 用例，`--json` 输出汇总。

## 6. 多 Python 版本

CI 在 Python 3.11 / 3.12 / 3.13 上跑全量 pytest。本地等价命令：

```bash
uv run --extra dev -p 3.11 pytest tests/ -q
uv run --extra dev -p 3.12 pytest tests/ -q
uv run --extra dev -p 3.13 pytest tests/ -q
```

当前结果见 [`docs/acceptance/p15-release-audit.md`](acceptance/p15-release-audit.md)
（历史 P11 矩阵见 [`p11-python-matrix.md`](acceptance/p11-python-matrix.md)）。

## 7. Release notes 与 tag

- 对外发布说明：[`docs/release-notes/v1.2.1.md`](release-notes/v1.2.1.md)（历史版本：[v1.2.0](release-notes/v1.2.0.md)、[v1.1.0](release-notes/v1.1.0.md)、[v1.0.0](release-notes/v1.0.0.md)）；
- W17 发布验收证据：[`docs/acceptance/w17-release.md`](acceptance/w17-release.md)；
- W18 真实干净环境安装与 HTTP / 用量验收：[`docs/acceptance/w18-install-real.md`](acceptance/w18-install-real.md)；
- P15 发布检查单复验：[`docs/acceptance/p15-release-audit.md`](acceptance/p15-release-audit.md)；
- P25 发布候选审计：[`docs/release-audit.md`](release-audit.md)；
- `CHANGELOG.md` 保留精炼变更摘要并链接 release notes；
- 发布提交通过全部门槛后创建 annotated tag：

```bash
git tag -a v1.2.1 -m "Platoon v1.2.1"
git push origin <release-branch>
git push origin v1.2.1
```

合入 `main` 前由协调者确认 tag 指向的发布提交与合入方式；`main` 由协调者更新，发布分支不直接
修改 `main`。

## 8. 发布前清单

- [ ] `python scripts/rehearse_release.py` 完整演练通过（或用 `--profile quick` 先跑快速门槛）
- [ ] `python tools/check_version.py` 通过
- [ ] `pytest` 在 3.11 / 3.12 / 3.13 全绿
- [ ] `ruff check .`、`ruff format --check .`、`mypy` 全绿
- [ ] `python tools/check_trace.py` 输出 `MVP 49/49`
- [ ] `python -m build` 生成 sdist 与 wheel
- [ ] `python scripts/verify_artifact.py` 通过（tarball 完整性与版本一致）
- [ ] `python scripts/verify_release.py` 在干净 venv 通过
- [ ] `./install.sh` 在干净 venv 安装并通过 `init → turn → task → replay`
- [ ] `python scripts/e2e_release.py` 通过并更新验收报告
- [ ] `pytest tests/release/test_rolling_upgrade.py` 覆盖升级、自动回滚与手动回滚
- [ ] `CHANGELOG.md`、release notes、README 与用户指南的版本/测试数量一致
- [ ] 逐项完成 [v1.0 GA 发布检查清单](release-checklist.md)

## 9. 滚动升级

生产部署使用 [`scripts/rolling_upgrade.py`](ROLLING-UPGRADE.md) 逐节点升级；每个节点切换前做
健康检查，任一节点失败会自动回滚已切换节点。完整用法、目录布局与回滚验证见
[滚动升级与回滚](ROLLING-UPGRADE.md)。

## 10. 范围说明

1.0 保证源码包与 wheel 可构建、可安装、可验收，并提供一键安装、安装后 smoke、release notes 与
tag。上传 PyPI 与创建 GitHub Release 页面由协调者在合入 `main` 后执行。真实云模型适配器、Zenoh
通信层与 V2 回放对比之外的能力不在本版本范围内。

## 11. 一键发布演练（W-80）

P25/P26 的发布清单原本需要逐条手工执行。`scripts/rehearse_release.py` 把同样的门槛收敛成一条
可重复、可存档的命令，并逐步记录命令、耗时、退出码与失败输出尾部。`scripts/release-drill.sh`
是同一能力的 shell 入口，额外把构建产物 SHA-256 和仍需人工执行的外部动作追加到检查单。

```bash
# Shell 入口（推荐）：默认 full，输出 release-drill.md
scripts/release-drill.sh
scripts/release-drill.sh --quick
scripts/release-drill.sh --report docs/acceptance/release-drill.md

# Python 入口
# 快速门槛：版本、可追溯性、lint、格式、类型、全量测试
python scripts/rehearse_release.py --profile quick

# 标准门槛：快速门槛 + 构建 + 干净 venv 安装 wheel
python scripts/rehearse_release.py --profile standard

# 完整演练（默认）：标准门槛 + 源码 smoke + 一键安装 smoke + 端到端发布验收
python scripts/rehearse_release.py --report /tmp/opencode/w80-rehearsal.md
```

常用选项：

| 选项 | 作用 |
| --- | --- |
| `--only version,trace` | 只跑指定步骤，可重复或逗号分隔；忽略 profile |
| `--skip e2e` | 跳过指定步骤，可重复或逗号分隔 |
| `--python PATH` | 指定执行门槛的解释器，默认当前解释器 |
| `--timeout SECONDS` | 覆盖单步超时 |
| `--fail-fast` | 首次失败后停止后续步骤（默认继续收集失败） |
| `--dry-run` / `--list` | 只打印计划与命令，不执行 |
| `--json` | 向 stdout 输出机器可读摘要 |
| `--report PATH` | 写 Markdown 演练报告 |

步骤按固定顺序执行：`version → trace → lint → format → types → tests → build →
artifact → wheel → smoke → install → e2e`。`artifact` 步骤调用 `scripts/verify_artifact.py`
校验刚构建的 sdist。脚本会移除 `PLATOON_PENDING`，避免未实现用例在发布演练里被记成 xfail；
`install` 只在 POSIX 平台且存在 `bash` 时执行，其他平台记为跳过。任一失败、超时或启动错误返回 1。
POSIX 上超时会终止整个子进程组，避免 pip / pytest 孙进程残留；缺失解释器或必需依赖、命令构造
失败都会保留错误说明。Markdown 报告同时记录工作树是否干净。演练不会替代第 8 节的外部动作
（合入 main、升版本、tag、上传 PyPI、创建 GitHub Release）。
