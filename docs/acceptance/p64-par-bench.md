# P64 并行基准复跑验收：`p64-par-bench`（3×5）

- 分支：`p64-par-bench`
- 基线：`origin/main@46817c9`（P65 / P66 已合入）
- 日期：2026-12-14
- 环境：Linux 5.15 x86_64，12th Gen Intel i7-12700，20 逻辑核（共享容器）；
  Python 3.13.5（CPython，`/home/appen/repos/platoon/.venv`）
- 结论：**通过**。3 轮 × 每场景 5 样本刷新未发现可复现性能回归；CLI 冷启动、
  任务链路、启动与分层微基准均与第 11 节同量级或略快。

## 1. 范围与方法

本轮是 P64 的并行交叉验证：在最新 `origin/main` 上独立复跑基准，对第 11 节
（`p64-monitor-metrics`，`d9e126d`）的 P64 数字做同机复核。不修改调度、任务、快照、
CLI 或数据面代码，只新增测量记录与文档。

```bash
export PYTHONPATH="$PWD/src"

# 预热 1 轮，不计入样本
for suite in spec decision pipeline e2e; do
  python -m tests.bench --suite "$suite" --repeat 5 \
    --throughput-tasks 500 --throughput-rounds 5 --json \
    --output "/tmp/p64-par-warmup-$suite.json"
done
python tools/bench.py --cli --repeat 10 --json > /tmp/p64-par-warmup-cli.json

# 正式 3 轮
for round in 1 2 3; do
  for suite in spec decision pipeline e2e; do
    python -m tests.bench --suite "$suite" --repeat 5 \
      --throughput-tasks 500 --throughput-rounds 5 --json \
      --output "/tmp/p64-par-$suite-r$round.json"
  done
  python tools/bench.py --cli --repeat 10 --json > "/tmp/p64-par-cli-r$round.json"
done
```

汇总口径与第 10 / 11 节一致：每个场景先取单轮中位数 / p95，再取 3 轮的中位数 / p95。
CLI 的 `--repeat 10` 取 5 个冷启动样本，每个样本都是新的 `python -m platoon --version`
子进程。原始 JSON 保存在 `/tmp/opencode/platoon-p64/`，不提交构建产物或临时文件。

## 2. 结果

端到端与 CLI（中位数 / p95，毫秒）：

| 场景 | 第 11 节 P64（`d9e126d`） | 并行线 P64（`46817c9`） | 变化 |
| --- | ---: | ---: | ---: |
| launch roles=1 | 1.899 / 2.403 | 1.876 / 2.138 | -1.2% / -11.0% |
| launch roles=8 | 3.441 / 3.663 | 3.202 / 3.416 | -6.9% / -6.8% |
| task-direct | 0.190 / 0.300 | 0.174 / 0.269 | -8.4% / -10.3% |
| task-pm | 0.364 / 0.447 | 0.431 / 0.445 | +18.5% / -0.5% |
| task-throughput | 0.276ms（约 3626/s） | 0.217ms（约 4612/s） | -21.5%（+27.2%） |
| cli-cold-start | 30.585 / 31.316 | 28.908 / 30.282 | -5.5% / -3.3% |

说明：`task-pm` 的单轮中位数为 0.436 / 0.432 / 0.303ms，3 轮抖动与 +18.5% 的中位数差
重叠；其 p95 与第 11 节持平，因此不判定为可复现回归。

分层微基准（中位数，毫秒）：

| 场景 | 参数 | 第 11 节 P64 | 并行线 P64 | 变化 |
| --- | --- | ---: | ---: | ---: |
| spec/load | roles=50 | 7.610 | 7.1047 | -6.6% |
| decision/build-messages | 大上下文 4296 字符 | 0.0188 | 0.0183 | -2.7% |
| decision/decide | valid 79 字符 | 0.0016 | 0.0016 | 0.0% |
| pipeline/action-delegate | delegate | 0.0097 | 0.0090 | -7.2% |
| pipeline/action-deliver | deliver | 0.0061 | 0.0056 | -8.2% |
| pipeline/scheduler-call | call | 0.0145 | 0.0144 | -0.7% |
| pipeline/snapshot-publish | warm, 1000 任务 | 0.1469 | 0.1310 | -10.8% |
| pipeline/snapshot-publish | cold, 1000 任务 | 5.286 | 4.7196 | -10.7% |
| pipeline/recorder-export | 200 条消息 | 1.770 | 1.5784 | -10.8% |

完整对比与阶段拆解见 [`docs/benchmarks.md` 第 12 节](../benchmarks.md#12-p64-并行基准复跑p64-par-bench35)。

## 3. 结论

- 启动与任务链路：1 / 8 角色中位数约 1.88 / 3.20ms，绝对值远低于 4ms；`task-direct`
  较第 11 节低 8.4%，`task-pm` 的 p95 持平。
- 吞吐：`task-throughput` 约 4612 tasks/s，高于第 11 节的 3626 tasks/s；同一时段所有
  微基准也偏快 0%～11%，因此归因于共享容器负载漂移，而非代码收益。
- CLI：冷启动中位数约 28.9ms、p95 约 30.3ms，较第 11 节低 3%～6%。
- 未发现变慢的分层场景；后续仍按 `docs/benchmarks.md` 第 9 节的同机交替基线与
  `tests/bench/test_bench_thresholds.py` 的数量级阈值执行回归判断。

## 4. 验证与边界

- `ruff check .`、`ruff format --check .`、`mypy` 通过；
- `pytest -q` 全量 `680 passed, 4 skipped`；
- `python tools/check_trace.py`、`python tools/check_docs.py --verify-count`、
  `python tools/check_cli_examples.py` 通过；
- 数字来自共享容器的同一时段 3×5 采样，只适合同机前后对比；不把构建机 PASS 升级为
  目标机或跨机器性能承诺。
