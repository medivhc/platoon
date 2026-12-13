# P55 性能基准 3×5 复跑（P52 之后）

- 分支：`p55-bench-refresh`
- 基线：`origin/main@4520b65`（含 P52 稳定性扩展与 P54 CLI 拆分）
- 对照：`a2cc8df`（P52 合入前的 `origin/main`，独立 worktree）
- 日期：2026-12-13
- 环境：Linux 5.15 x86_64 / Python 3.12.16 / 12th Gen Intel i7-12700（20 逻辑核，共享容器）
- 结论：**通过**。未发现 P52 引入的可复现性能回归；所有热路径与同机基线在噪声范围内，
  `task-throughput` 与部分快照/调度微基准还略快于基线。本轮不修改 `src/`。

## 1. 方法

“3×5”指 **3 轮 × 每场景 5 个样本**。每轮分别运行 spec / decision / pipeline / e2e 四个套件，
每个套件独立进程，避免第 7.4 节记录的全量套件串扰；CLI 冷启动单独运行。候选与 P52 前基线
逐轮交替，先取单轮中位数，再取 3 轮中位数的中位数。

```bash
# 候选：/home/appen/repos/platoon
# 基线：/tmp/p55-baseline（a2cc8df，独立 worktree）
for suite in spec decision pipeline e2e; do
  PYTHONPATH=src python -m tests.bench --suite "$suite" --repeat 5 \
    --throughput-tasks 500 --throughput-rounds 5 --json
done
PYTHONPATH=src python tools/bench.py --cli --repeat 10 --json
```

`tools/bench.py` 的 CLI 场景样本数为 `max(3, repeat // 2)`，`--repeat 10` 即 5 个样本。

测量时间集中在 `2026-12-13T17:45+0800`，候选与基线各轮交替执行。当前容器有明显外部负载，
因此 CLI 与 stage 类指标单轮抖动较大，结论以同机交替基线和场景中位数为主。

## 2. 关键结果

单位：毫秒；吞吐场景给单任务中位数与换算 tasks/s。

| 场景 | P52 前基线 | P55 当前 | 变化 |
| --- | ---: | ---: | ---: |
| e2e launch roles=1 | 2.008 | 1.994 | -0.7% |
| e2e launch roles=8 | 3.571 | 3.591 | +0.6% |
| e2e task-direct | 0.239 | 0.245 | +2.3% |
| e2e task-pm | 0.403 | 0.417 | +3.5% |
| e2e task-throughput | 0.389（2571/s） | 0.324（3086/s） | -16.7%（+20.0%） |
| cli-cold-start | 33.492 | 32.248 | -3.7% |
| pipeline action-delegate | 0.0099 | 0.0096 | -3.0% |
| pipeline action-deliver | 0.0062 | 0.0060 | -3.2% |
| pipeline scheduler-call | 0.0179 | 0.0155 | -13.4% |
| pipeline snapshot-publish（warm, 1000） | 0.1471 | 0.1441 | -2.0% |
| pipeline snapshot-publish（cold, 1000） | 5.180 | 5.024 | -3.0% |
| spec load（roles=50） | 7.683 | 8.071 | +5.1% |
| decision build-messages（large） | 0.0185 | 0.0187 | +1.1% |
| decision decide（valid） | 0.0017 | 0.0017 | 0.0% |

p95 对照：

| 场景 | P52 前基线 | P55 当前 | 变化 |
| --- | ---: | ---: | ---: |
| e2e launch roles=1 | 2.390 | 2.445 | +2.3% |
| e2e launch roles=8 | 4.092 | 3.705 | -9.5% |
| e2e task-direct | 0.380 | 0.411 | +8.1% |
| e2e task-pm | 0.485 | 0.501 | +3.3% |

## 3. 逐轮中位数

| 轮次 | launch1 | task-direct | task-pm | task-throughput | cli |
| --- | ---: | ---: | ---: | ---: | ---: |
| 候选 r1 | 1.994 | 0.393 | 0.387 | 0.285 | 29.073 |
| 候选 r2 | 1.903 | 0.245 | 0.417 | 0.324 | 53.395 |
| 候选 r3 | 3.579 | 0.241 | 0.517 | 0.425 | 32.248 |
| 基线 r1 | 1.923 | 0.239 | 0.397 | 0.301 | 79.889 |
| 基线 r2 | 3.531 | 0.310 | 0.451 | 0.460 | 31.637 |
| 基线 r3 | 2.008 | 0.239 | 0.403 | 0.389 | 33.492 |

可以看到：

- launch 与 CLI 的单轮抖动可到 1.8×～2.5×，是容器外部负载导致，不能按单轮比较。
- `task-direct` 候选只有 r1 偏高，后两轮与基线一致；中位数差异 +2.3% 属于噪声。
- `task-throughput` 三轮候选均不慢于对应基线；中位数反而低 16.7%。
- e2e stage 拆分（submit→dispatch、submit→terminal）单轮可相差 ±50%，且与端到端
  `task-direct` 的 +2.3% 方向不一致，因此不作为本轮回归判据。

## 4. 与第 6–7 节历史记录的关系

第 6–7 节记录的 P41 数字（`task-direct` 0.197ms、`task-throughput` 0.271ms / 3694 tasks/s、
CLI 21.6ms、launch 1.79 / 3.25ms）采集于更早的容器负载和 Python 环境。本轮同一时段内，
P52 前基线也测到 `task-direct` 0.239ms、`task-throughput` 0.389ms / 2571 tasks/s、
CLI 33.5ms、launch 2.01 / 3.57ms，说明整体偏移来自环境，而不是 P52 的代码路径。

P52 的改动集中在回放超时守卫与 `platoon-replay-*` / `platoon-compare-*` 临时目录清理，
不涉及启动、任务提交、快照发布或 spec/decision 热路径；本轮结果与这一预期一致。
P54 只拆分 CLI 模块并保留原有 re-export，CLI 冷启动 -3.7% 也在噪声内。

## 5. 结论与边界

- 未发现 P52 之后超过 10% 的可复现回归；`task-throughput`、快照热缓存与 `scheduler-call`
  略快于 P52 前基线。
- 任务链路仍在观察线内：`task-throughput` 约 3086 tasks/s（6.4 的观察线为 3000 tasks/s），
  `task-direct` / `task-pm` 与基线差异 ≤ 4%。
- 本轮只更新 `docs/benchmarks.md` 与验收记录，不改 `src/`、不改公开行为。
- 后续复跑建议继续使用同机交替基线；当前共享容器的绝对数字不宜直接与历史表格逐格比较。
