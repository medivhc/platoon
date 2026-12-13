# P41 性能基准回归验收

- 分支：`p41-perf-bench`（基线 `origin/main@a5225ea`，含 P39，不修改 `main`）
- 日期：2026-12-13
- 基准环境：Linux 5.15 x86_64；12th Gen Intel i7-12700（20 逻辑核，共享容器）；
  Python 3.12.11（uv）；PyYAML 6.0.4；scripted 模型
- 校验环境：Python 3.13.5；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过**。任务吞吐、CLI 响应与安装耗时均未出现超过 10% 的回归；
  分支未修改 `src/`，只刷新 `docs/benchmarks.md` 第 7 节并补充本验收记录。

## 1. 方法

在 `origin/main@a5225ea` 上创建 `p41-perf-bench`，并用同一提交的独立 worktree 作为基线。
基线与分支交替运行，避免“先跑基线、后跑分支”带来的负载漂移：

```bash
# 端到端任务链路与启动，每轮 repeat=50；吞吐 500 任务 × 5 轮
python -m tests.bench --suite e2e --repeat 50 \
  --throughput-tasks 500 --throughput-rounds 5

# CLI 冷启动（真实子进程），每轮 50 个样本
python tools/bench.py --cli --repeat 50

# 安装：干净 venv + wheel + 安装后 smoke
python scripts/journey_e2e.py --python <python>
```

- 端到端 10 轮，CLI 5 轮，安装 5 轮；表中取各轮中位数的中位数，p95 取各轮 p95 的中位数。
- 任务场景使用 `tests.bench` 的公开 API；安装使用 `scripts/journey_e2e.py` 的 install 阶段。
- 同时与 `docs/benchmarks.md` 第 6 节记录的 P39 数字对照；CLI 与安装的历史记录环境不同，
  只作方向参考。

## 2. 结果

| 场景 | 指标 | 上一轮记录 | P41 基线 | P41 分支 | 分支 vs 基线 |
| --- | --- | ---: | ---: | ---: | ---: |
| task-direct | 中位 / p95 ms | 0.2046 / 0.3303 | 0.2032 / 0.3499 | 0.1973 / 0.3456 | -2.9% / -1.2% |
| task-pm | 中位 / p95 ms | 0.3724 / 0.5265 | 0.3800 / 0.4640 | 0.3884 / 0.5040 | +2.2% / +8.6% |
| task-throughput | 单任务中位 ms | 0.2699（3688/s） | 0.2681（3729/s） | 0.2707（3694/s） | +1.0% |
| launch | roles=1 中位 ms | 1.7665 | 1.7706 | 1.7853 | +0.8% |
| launch | roles=8 中位 ms | 3.2897 | 3.2466 | 3.2532 | +0.2% |
| cli-cold-start | `--version` 中位 / p95 ms | 26.354 / 28.477¹ | 21.766 / 23.521 | 21.556 / 23.237 | -1.0% / -1.2% |
| install | 干净 venv + smoke 秒 | 8.66² | 3.84 | 3.78 | -1.6% |

¹ 来自第 3 节 P4 基线（Python 3.13.7），与本次 3.12.11 不是严格同环境。
² 来自 P27 验收，采集于更早的安装器与 pip 缓存状态；绝对耗时受缓存和网络影响。

## 3. 回归筛查

- 初筛使用 `--suite all` 时，`task-direct` / `task-pm` / `task-throughput` 一度出现 15%–89% 的
  表观回归。该套件在同一进程内依次运行 spec、decision、pipeline、e2e，且每轮固定“基线先、
  分支后”，端到端场景排在最后，结果受容器负载漂移影响。
- 将任务场景拆成独立进程、让基线与分支交替执行后，差异回落到噪声范围（见第 2 节）。
- 最终没有场景超过 10% 阈值，因此本分支不需要修改产品代码。

## 4. 验证证据

```text
$ .venv/bin/python -m pytest -q
435 passed, 4 skipped in 31.34s

$ .venv/bin/python -m ruff check .
All checks passed!

$ .venv/bin/python -m ruff format --check .
194 files already formatted

$ .venv/bin/python -m mypy
Success: no issues found in 40 source files

$ .venv/bin/python tools/check_trace.py
功能点 83 个，其中 MVP 49 个；已有测试覆盖的 MVP：49/49

$ .venv/bin/python tools/check_version.py
version: 1.0.0
sources: pyproject.toml, src/platoon/__init__.py, CHANGELOG.md
```

## 5. 兼容性

- 未修改 `src/`、CLI 行为、输出格式、退出码或功能点定义。
- 仅更新 `docs/benchmarks.md`、`tests/bench/README.md`、`CHANGELOG.md` 与本验收记录。
- `main` 未被修改；分支基于 `origin/main@a5225ea`。
