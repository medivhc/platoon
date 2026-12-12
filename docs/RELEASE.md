# Platoon 1.0 发布工程

本文说明如何校验版本、构建 1.0 包、在干净环境验证 wheel，并跑完发布前的端到端验收。

## 1. 版本策略

1.0 的版本号只有一个逻辑来源，但落在这三处，必须同时更新：

| 位置 | 字段 |
| --- | --- |
| `pyproject.toml` | `project.version` |
| `src/platoon/__init__.py` | `__version__` |
| `CHANGELOG.md` | 最新 `## [x.y.z]` 标题 |

一致性检查：

```bash
python tools/check_version.py
# version: 1.0.0
# sources: pyproject.toml, src/platoon/__init__.py, CHANGELOG.md
```

不一致时脚本返回 1，并列出各来源的实际版本。CI 的 Lint 任务会执行这项检查。

## 2. 构建

```bash
python -m build
```

产物：

```text
dist/platoon-1.0.0.tar.gz
dist/platoon-1.0.0-py3-none-any.whl
```

sdist 通过 `MANIFEST.in` 带上 CHANGELOG、文档、示例、脚本、测试与发布工具。构建依赖 `build>=1`，
已包含在 `.[dev]` 中。

## 3. 干净环境安装验证

```bash
python scripts/verify_release.py
```

脚本会：

1. 从 `dist/` 找到与 `pyproject.toml` 版本一致的 wheel；
2. 创建全新 venv 并安装 wheel；
3. 在仓库外执行 `platoon --version` 与 `python -m platoon --version`；
4. 用安装后的命令跑一次示例组织 `run → export → replay`。

全部通过时返回 0。`--json` 输出机器可读摘要，`--dist` 可指定其他产物目录。

## 4. 一键端到端验收

```bash
python scripts/e2e_release.py
```

验收链路：

- 录制：校验示例组织，运行并导出 `run.json`；
- 回放：确定性回放、单任务过滤、随包录制回放、同配置对比；
- 错误恢复：缺失声明、损坏录制、分叉录制的稳定错误码与定位；
- 运行期恢复：模型运行期故障后组织继续可用的 e2e 用例。

默认报告写到 [`docs/acceptance/p11-release-e2e.md`](acceptance/p11-release-e2e.md)。`--skip-runtime`
可跳过 pytest 用例，`--json` 输出汇总。

## 5. 多 Python 版本

CI 在 Python 3.11 / 3.12 / 3.13 上跑全量 pytest。本地等价命令：

```bash
uv run --extra dev -p 3.11 pytest tests/ -q
uv run --extra dev -p 3.12 pytest tests/ -q
uv run --extra dev -p 3.13 pytest tests/ -q
```

当前结果见 [`docs/acceptance/p11-python-matrix.md`](acceptance/p11-python-matrix.md)。

## 6. 发布前清单

- [ ] `python tools/check_version.py` 通过
- [ ] `pytest` 在 3.11 / 3.12 / 3.13 全绿
- [ ] `ruff check .`、`ruff format --check .`、`mypy` 全绿
- [ ] `python tools/check_trace.py` 输出 `MVP 35/35`
- [ ] `python -m build` 生成 sdist 与 wheel
- [ ] `python scripts/verify_release.py` 在干净 venv 通过
- [ ] `python scripts/e2e_release.py` 通过并更新验收报告
- [ ] `pytest tests/release/test_rolling_upgrade.py` 覆盖升级、自动回滚与手动回滚
- [ ] `CHANGELOG.md`、README 与用户指南的版本/测试数量一致
- [ ] 逐项完成 [v1.0 GA 发布检查清单](release-checklist.md)

## 7. 滚动升级

生产部署使用 [`scripts/rolling_upgrade.py`](ROLLING-UPGRADE.md) 逐节点升级；每个节点切换前做
健康检查，任一节点失败会自动回滚已切换节点。完整用法、目录布局与回滚验证见
[滚动升级与回滚](ROLLING-UPGRADE.md)。

## 8. 范围说明

1.0 只保证源码包与 wheel 可构建、可安装、可验收；上传 PyPI、打 tag 与创建 GitHub Release
由协调者执行。真实云模型适配器、Zenoh 通信层与 V2 回放对比之外的能力不在本版本范围内。
