# P9 发布启动包验收清单

本清单验收分支 `p9-launch-pack`（基线 `main@7c6e93f`）的产品视角发布包：单命令脚本、
随包示例录制、5 分钟快速上手与用户视角验收用例。

> 验收环境：Linux x86_64、Python 3.11.13 / 3.12.11 / 3.13.7、pyyaml 6.x。
> 命令在仓库根目录执行；未安装时也可以用 `PYTHONPATH=src python3 -m platoon`。

## 1. 发布门槛

| 门槛 | 命令 | 结果 |
| --- | --- | --- |
| 测试（Python 3.11） | `PLATOON_PENDING=xfail pytest tests/ -q` | `130 passed, 1 skipped` |
| 测试（Python 3.12） | `PLATOON_PENDING=xfail pytest tests/ -q` | `130 passed, 1 skipped` |
| 测试（Python 3.13） | `PLATOON_PENDING=xfail pytest tests/ -q` | `130 passed, 1 skipped` |
| 测试（本地模式） | `pytest tests/ -q` | `130 passed, 1 skipped` |
| Lint | `ruff check .` | `All checks passed!` |
| 格式 | `ruff format --check .` | `95 files already formatted` |
| 类型 | `mypy` | `Success: no issues found in 32 source files` |
| 可追溯性 | `python tools/check_trace.py` | `MVP 32/32` |
| 构建 | `uv build` | 生成 `platoon-0.0.1.tar.gz` 与 wheel |
| Shell 语法 | `bash -n scripts/*.sh` | 通过 |

sdist 中包含发布所需的脚本、示例与验收用例：

```text
docs/QUICKSTART.md
examples/demo/README.md
examples/demo/org.yaml
examples/demo/run.json
examples/demo/turns.yaml
scripts/_common.sh
scripts/clean.sh
scripts/demo.sh
scripts/launch.sh
tests/acceptance/README.md
tests/acceptance/test_user_journey.py
```

## 2. 用户路径

| # | 用户路径 | 命令 | 期望 | 实际 |
| --- | --- | --- | --- | --- |
| 1 | 一条命令跑 demo | `./scripts/demo.sh` | 根任务 `t1` 成功，录制随后回放 `verified: true` | 通过 |
| 2 | 启动 → 发送 → 取消 → 导出 → 回放 | `./scripts/launch.sh` + REPL | `t1` 为 `cancelled`，回放 `verified: true` | 通过 |
| 3 | 直接回放随包录制 | `platoon replay examples/demo/run.json --task t1` | `t1` 成功，两个子任务 | 通过 |
| 4 | 错误路径 | 缺失/非法声明、损坏录制 | 稳定错误码，无 traceback | 通过 |
| 5 | 清理 | `./scripts/clean.sh` / `--all` | 删除录制与缓存；默认保留 `.venv` | 通过 |

自动化入口：`tests/acceptance/test_user_journey.py`。

## 3. 单命令脚本

- `scripts/launch.sh`：默认打开 `examples/demo/org.yaml`，其余参数原样传给 `platoon run`。
- `scripts/demo.sh`：运行示例组织、导出 `recordings/demo/run.json`、立即确定性回放。
- `scripts/clean.sh`：清理录制、构建产物与缓存；`--all` 同时删除 `.venv`。
- `scripts/_common.sh`：共用解释器解析；优先复用可导入 `platoon` 与 `pyyaml` 的 Python，
  否则在仓库内创建 `.venv` 并做可编辑安装。

## 4. 不在本阶段范围

- 真实大模型适配器、API key 管理与模型目录（后续工作项）。
- 跨机部署、Zenoh 传输层替换。
- 自动发布到 PyPI 或生成 GitHub Release；本阶段只保证源码包可构建、可安装、可跑通。
