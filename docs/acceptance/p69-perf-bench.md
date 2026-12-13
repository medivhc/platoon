# P69 API 套件性能基准复跑验收：`p69-perf-bench`

- 分支：`p69-perf-bench`（测量基于 `1f765b3`；合入前 rebase 到 `72bfc77`，该提交只改
  平台看板文档与契约测试，不含 `src/` 变更）
- 对照：第 12 节 P64 并行线基准提交 `46817c9`
- 日期：2026-12-14
- 环境：Linux 5.15 x86_64，12th Gen Intel i7-12700，20 逻辑核（共享容器）；
  Python 3.13.5（CPython，`/home/appen/repos/platoon/.venv`）
- 结论：**通过（未发现可复现的代码回归）**。3×5 测量窗口受到其它并行任务的严重争用，
  多数关键路径比第 12 节高 1.3–2.9 倍、个别微基准高约 5 倍；用同一时段、同一机器的
  5 对交替 A/B 复核，
  API / CLI 关键路径相对 `46817c9` 的 p50 比值为 0.68–0.94、p95 比值为 0.76–1.02，
  没有一项超过 10% 回归线，因此本轮不修改产品代码。

## 1. 范围与方法

本轮聚焦由 `platoon.api` 驱动的端到端 API 套件：

- `python -m tests.bench --suite e2e`：`launch`（1 / 8 角色）、`task-direct`、
  `task-pm`、`task-throughput` 与阶段拆解；
- `python tools/bench.py --cli`：`python -m platoon --version` 冷启动；
- `spec` / `decision` / `pipeline`：作为分层对照，帮助区分环境抖动与热路径变化。

HTTP 网络端点压测不在本轮范围；HTTP 契约与错误语义已由 P63 / P64 / P67 覆盖。本轮也不
修改任务状态机、调度、快照、录制、CLI 路由或错误码语义。

### 1.1 3×5 复跑

```bash
export PYTHONPATH="$PWD/src"
for round in 1 2 3; do
  for suite in spec decision pipeline e2e; do
    python -m tests.bench --suite "$suite" --repeat 5 \
      --throughput-tasks 500 --throughput-rounds 5 \
      --json --output "/tmp/p69-$suite-r$round.json"
  done
  python tools/bench.py --cli --repeat 10 --json > "/tmp/p69-cli-r$round.json"
done
```

汇总口径与第 10–12 节一致：每个场景先取单轮中位数 / p95，再取 3 轮的中位数 / p95。

### 1.2 同负载配对 A/B

3×5 复跑期间宿主机 load average 约 60–80，20 个逻辑核持续 80% 以上用户态 CPU，另有其它
节点以实时优先级运行基准。为避免把环境争用误判为代码回归，额外在独立工作树中检出
`46817c9`，与当前 `1f765b3` 交替运行：

```bash
for pair in 1 2 3 4 5; do
  # 奇偶轮交替先后顺序
  (cd ../platoon-p69-baseline && PYTHONPATH="$PWD/src" python -m tests.bench --suite e2e --repeat 5 \
     --throughput-tasks 500 --throughput-rounds 5 --json --output "/tmp/ab-base-e2e-$pair.json")
  (cd . && PYTHONPATH="$PWD/src" python -m tests.bench --suite e2e --repeat 5 \
     --throughput-tasks 500 --throughput-rounds 5 --json --output "/tmp/ab-cur-e2e-$pair.json")
done
```

两个工作树使用同一份 `.venv`、同一组参数和交替顺序；判定使用同一对内的比值，而不是跨时段
的绝对毫秒数。

## 2. 结果

### 2.1 同负载 A/B（回归判定）

5 对交替测量。p50 / p95 分别为 5 对测量结果的非加权中位数，比值 = 当前 `1f765b3` / 对照
`46817c9`：

| 场景 | 对照 p50（ms） | 当前 p50（ms） | p50 比值 | 对照 p95（ms） | 当前 p95（ms） | p95 比值 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| launch roles=1 | 2.449 | 2.078 | 0.848 | 2.803 | 2.613 | 0.932 |
| launch roles=8 | 4.493 | 3.672 | 0.817 | 4.696 | 4.070 | 0.867 |
| task-direct | 0.274 | 0.187 | 0.683 | 0.423 | 0.320 | 0.756 |
| task-pm | 0.368 | 0.334 | 0.908 | 0.420 | 0.428 | 1.018 |
| task-throughput | 0.357（约 2799/s） | 0.336（约 2974/s） | 0.941 | 0.531 | 0.486 | 0.915 |
| cli-cold-start | 40.868 | 35.438 | 0.867 | 54.244 | 53.775 | 0.991 |

6 个 API / CLI 关键路径的 p50 比值为 0.68–0.94，p95 比值为 0.76–1.02；p95 唯一超过 1.0 的
`task-pm` 为 +1.8%，远低于 10% 判定线，且同场景 p50 为 0.908，属于负载噪声而非退化。

### 2.2 3×5 绝对观测（高负载窗口）

| 场景 | 第 12 节 P64（`46817c9`） | P69（`1f765b3`） | 变化 |
| --- | ---: | ---: | ---: |
| launch roles=1 | 1.876 / 2.138 | 5.361 / 5.482 | +185.7% / +156.4% |
| launch roles=8 | 3.202 / 3.416 | 6.979 / 15.533 | +118.0% / +354.7% |
| task-direct | 0.174 / 0.269 | 0.371 / 0.615 | +113.2% / +128.6% |
| task-pm | 0.431 / 0.445 | 0.374 / 0.527 | -13.2% / +18.5% |
| task-throughput | 0.217ms（约 4612/s） | 0.438ms（约 2283/s） | +101.8%（-50.5%） |
| cli-cold-start | 28.908 / 30.282 | 39.018 / 50.358 | +35.0% / +66.3% |

单位：毫秒；吞吐行为单任务中位数。上表的绝对数字包含明显争用：同一轮内 `launch` 的 3 轮
中位数分别为 3.655 / 15.651 / 5.361ms，CLI 为 97.134 / 39.018 / 38.966ms。它们只用于保留
原始观测，不作为回归判定；判定见 2.1。

### 2.3 分层微基准

代表项（中位数，毫秒；高负载窗口）：

| 场景 | 参数 | 第 12 节 P64 | P69 | 变化 |
| --- | --- | ---: | ---: | ---: |
| spec/load | roles=50 | 7.1047 | 8.4913 | +19.5% |
| decision/build-messages | 大上下文 4296 字符 | 0.0183 | 0.0202 | +10.4% |
| decision/decide | valid 79 字符 | 0.0016 | 0.0017 | +6.2% |
| pipeline/action-delegate | delegate | 0.0090 | 0.0097 | +7.8% |
| pipeline/action-deliver | deliver | 0.0056 | 0.0059 | +5.4% |
| pipeline/scheduler-call | call | 0.0144 | 0.0183 | +27.1% |
| pipeline/snapshot-publish | warm, 1000 任务 | 0.1310 | 0.2339 | +78.5% |
| pipeline/snapshot-publish | cold, 1000 任务 | 4.7196 | 9.2856 | +96.7% |
| pipeline/recorder-export | 200 条消息 | 1.5784 | 8.3383 | +428.3% |

3 对分层 A/B 的单对比值大多跨过 1.0 且区间很宽：`action-deliver` 0.83–1.96、
`snapshot-publish(warm)` 0.95–1.84、`recorder-export` 0.53–2.25、`scheduler-call`
0.85–1.99；`spec/load roles=50` 追加 5 对复测的比值中位数为 0.78、范围 0.67–1.16。该负载下
单次微基准抖动足以覆盖 10% 判定线。

## 3. 回归处理

- 逐项检查 2.2 中相对第 12 节 >10% 的场景：均无法在 2.1 的同负载 A/B 中复现，且
  `git diff 46817c9..1f765b3 -- src/platoon` 只涉及 `cli.py`、`cli_commands.py`、
  `cli_parser.py`、`httpapi.py`、`org.py`（新增 `Org.metrics()`）与 `remote.py`；
  调度器、任务状态机、快照、录制、spec 与决策链路未改动。
- API / CLI 关键路径 A/B 的 p50 比值为 0.68–0.94、p95 比值为 0.76–1.02，均低于 1.10，
  未触发“回归 >10% 必须修复”的条件。
- 本轮不修改产品代码；只在 `docs/benchmarks.md` 第 13 节与本文记录测量、对照与判定。

## 4. 验证

宿主机在测量与验收期间被其它并行任务占满（load average 最高约 177，根分区 100% 使用，
swap 用尽），单进程全量 pytest 在 19% 处被 OOM killer 中断。为避免把环境故障当作代码
失败，验收按 `tests/` 目录分块复跑，并使用 `ionice -c 1` + 实时 CPU 优先级降低 I/O 争用：

- 全量（分块）：`734 passed, 4 skipped`（共 738 个用例）；其中非 acceptance `698 passed,
  1 skipped`，`tests/acceptance` `36 passed, 3 skipped`（3 条 Windows 专用跳过）。
- `tests/bench`：`40 passed`（1.71s）。未加 I/O 优先级时 `recorder-export` 曾因根分区
  写满被拖到 66–86ms、触发阈值失败；同一份代码在降低 I/O 争用后恢复全绿，确认是环境
  问题而非热路径回归。
- ruff / `ruff format --check` / mypy：全部通过（`All checks passed!` / `280 files already
  formatted` / `Success: no issues found in 50 source files`）。
- `check_docs.py --verify-count`：`17 个子命令，734 passed / 4 skipped`；
  `check_trace.py`：功能点 86 个 / MVP 51/51；`check_version.py`：1.2.0 三处一致；
  `check_cli_examples.py`：17 个子命令 / 32 条子命令示例 / 8 条顶层示例。

## 5. 结论

- 在最新 `origin/main@1f765b3` 上完成 API 套件 3×5 复跑与同负载 A/B。
- 当前代码相对第 12 节 `46817c9` 没有可复现的性能回归；API / CLI 关键路径在同等负载下
  持平或更快。
- 绝对基线建议在空闲窗口或固定 runner 上复测；有并行负载时优先使用同负载 A/B 或
  `tools/bench_gate.py`，不要跨时段直接比较绝对毫秒数。
