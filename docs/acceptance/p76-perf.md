# P76 API 套件性能基准复跑验收：`p76-perf`

- 分支：`p76-perf`（基于 `origin/main@c906eb6`，独立 worktree）
- 对照：第 14 节 P70 基准 `e59a77f`（独立 worktree）
- 日期：2026-12-14
- 环境：Linux 5.15 x86_64，12th Gen Intel i7-12700，20 逻辑核（共享容器）；
  Python 3.13.5（CPython，`/home/appen/repos/platoon/.venv`）
- 结论：**通过**。相对第 14 节的 5 对 e2e A/B，p50 比值 0.97–1.05、p95 比值 0.94–1.05；
  12 对 CLI 冷启动 A/B 为 0.997 / 0.988。全部低于 1.10 回归线，CLI 不存在可复现回归，
  本轮不修改热路径产品代码。

## 1. 范围与方法

与第 14 节保持一致，聚焦由 `platoon.api` 驱动的端到端 API 套件：

- `python -m tests.bench --suite e2e`：`launch`（1 / 8 角色）、`task-direct`、`task-pm`、
  `task-throughput` 与阶段拆解；
- `python tools/bench.py --cli`：`python -m platoon --version` 冷启动；
- `spec` / `decision` / `pipeline`：作为分层对照，帮助区分环境抖动与热路径变化。

先跑一轮完整预热不计入样本，再跑 3 轮、每场景 5 个样本；同负载 A/B 用 `e59a77f` 独立
worktree 与当前分支交替执行，e2e 5 对、CLI 12 对。原始 JSON 保存在
`/tmp/opencode/p76-perf/`。

A/B 主窗口之后又跑过一次复核，但宿主机 load average 升到 16 以上，单对比值出现
0.15–15 的极端离散，已整体丢弃，不参与判定。

## 2. 3×5 结果摘要

详细表格见 [`docs/benchmarks.md`](../benchmarks.md) 第 16 节。

| 场景 | P76（`c906eb6`） |
| --- | ---: |
| launch roles=1 | 1.973 / 2.337 |
| launch roles=8 | 3.418 / 3.672 |
| task-direct | 0.189 / 0.304 |
| task-pm | 0.351 / 0.432 |
| task-throughput | 0.234ms（约 4274/s） |
| cli-cold-start | 32.777 / 33.494 |

与第 14 节相比，启动、直接交付与 CLI 冷启动的中位数低 3–15%，PM 委派链高 5%，
吞吐高约 2%；都处于同机跨时段趋势的范围。

## 3. 同负载 A/B

| 场景 | vs `e59a77f` p50 / p95 |
| --- | ---: |
| launch roles=1 | 0.970 / 0.944 |
| launch roles=8 | 0.997 / 0.968 |
| task-direct | 1.000 / 0.936 |
| task-pm | 1.050 / 1.054 |
| task-throughput | 1.009 / 0.994 |
| cli-cold-start（12 对） | 0.997 / 0.988 |

e2e p50 比值 0.97–1.05、p95 0.94–1.05；CLI 12 对 p50 单对比值 0.91–1.30、中位数 0.997。
没有一项超过 1.10，判定没有性能回归。

## 4. CLI 冷启动判定

- 12 对 A/B 的 p50 / p95 中位比值为 0.997 / 0.988，低于 1.10；
- 3×5 绝对值从第 14 节的 33.732 / 33.968ms 降到 32.777 / 33.494ms；
- `python -X importtime -m platoon --version` 显示冷启动仍以解释器启动与标准库导入为主，
  `platoon.cli` 累计约 17–18ms，本轮没有新增 CLI 路由或提示表开销。

因此本轮不修改 CLI 导入路径、提示表或命令定义。

## 5. 代码面核对与清理

`git diff e59a77f..c906eb6 -- src/platoon` 涉及 P70 告警（`alerts.py`）、P75 成员拆分
（`_membership_*`）、监控渲染（`metrics_render.py`）、CLI 远程审批的少量参数与提示；
调度器、任务状态机、快照、录制、spec 与决策链路未改动，与 A/B 观察一致。

合并 P70 告警与 P-next-accept 时同时留下了 `metrics_render.py` 与 `_http_views.py` 两份
等价渲染模块，`httpapi.py` 同时导入两者并触发 `ruff F401`。本轮删除未被引用的
`_http_views.py`，保留 `metrics_render.py`，行为不变；`python -X importtime` 确认 CLI
冷启动不导入 `platoon.httpapi`，因此该清理不影响基准路径。

## 6. 验收记录

- 全量（按目录分块执行）：`tests/harness_selftest` 41 passed / 1 skipped，`tests/unit`
  55 passed，`tests/platform` 20 passed，`tests/tools` 15 passed，`tests/contract`
  63 passed，`tests/cli` 251 passed，`tests/e2e` 175 passed，`tests/release`
  71 passed，`tests/bench` 40 passed，`tests/acceptance` 39 passed / 3 skipped；
  合计 `770 passed, 4 skipped`（774 collected）。
- `ruff check`、`ruff format --check`、`mypy`、`check_trace.py`、`check_docs.py
  --verify-count`、`check_health.py`、`check_cli_examples.py`、`check_version.py`：
  全部通过。
- 模块健康度：43 个模块，最大 `org.py` 855 行（上限 1000）。

## 7. 结论与建议

- 在最新 `origin/main@c906eb6` 上完成 API 套件 3×5 与同负载 A/B，没有发现需要修复的
  性能回归。
- CLI 冷启动相对第 14 节为 0.997 / 0.988，不存在回归；后续如需继续压缩，应作为独立
  优化项处理。
- 绝对基线仍应在空闲窗口或固定 runner 上复测；有并行负载时优先使用同负载 A/B 或
  `tools/bench_gate.py`，不要跨时段直接比较绝对毫秒数。
