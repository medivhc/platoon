# P62 热路径性能阈值断言

- 分支：`p62-perf-guard` → `p62-perf-cli`
- 基线：`origin/main@b3e7518`（P62 性能阈值与 P62 新用户走查均已合入）
- 日期：2026-12-13
- 环境：Linux x86_64；Python 3.13.5；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过**。19 个热路径场景的中位数上限随默认 `pytest` 执行，阈值测试 `22 passed`，
  全量 `622 passed, 4 skipped`。

## 1. 目标

P61 已确认 v1.2.0 发布后没有可复现回归，但性能保护仍依赖按需运行完整基准与
`tools/bench_gate.py` 的同机比例比较。本轮把保护前移：

- 每次 `pytest` 都跑一轮小规模基准，并对关键场景断言中位数上限；
- 只拦截数量级退化（调度器回到固定轮询、快照缓存失效、解析器退化为多次扫描），
  不把机器抖动或 10%～25% 的正常波动判成失败；
- 阈值配置本身可测试，避免场景改名或参数变化后断言悄悄失效。

## 2. 变更

| 文件 | 变更 |
| --- | --- |
| `tests/bench/test_bench_thresholds.py` | 新增阈值断言、场景匹配校验、断言失败自检与冷启动忽略逻辑 |
| `tests/bench/thresholds.json` | 新增 19 个场景的 `max_median_ms` 与排查提示 |
| `tests/bench/README.md` | 补充阈值测试入口与“只拦数量级退化”的口径 |
| `docs/benchmarks.md` | 新增 9.4 节，说明阈值来源、覆盖范围与复现命令 |
| `docs/ROADMAP.md` / `CHANGELOG.md` / `README.md` / `docs/USER-GUIDE.md` | 同步 P62 结果与测试计数 |

测试设计：

- 一个 module 级 fixture 跑一轮 `spec(roles=8,50)`、`decision`、`pipeline(snapshot=100)`、
  `e2e` 与 CLI `--version` 小样本，19 个参数化用例复用同一批结果，避免重复采样。
- 每个 budget 必须按 `suite + scenario + params` 匹配且只匹配一个真实场景；
  多匹配、少匹配或阈值非正数都会让测试失败。
- 单独一条用例构造超预算结果，确认断言真的抛出 `AssertionError`，而不是只打印数字。
- 首样本若明显高于其余样本（`> 3×` 其余中位数）则忽略，避免组织冷启动把中位数抬高；
  稳定态本身变慢仍会被断言捕获。

### 2.1 合并后对账

`p62-perf-guard` 合入 `main` 后，`docs/ROADMAP.md` 的 P62 性能段落在与
`p62-ux-walkthrough` 的合并中被覆盖，当前基线也回退到 `600 passed`。本轮恢复 P62 性能
段落、把基线更新为 `622 passed`，并在同一支线上补上文档已列出的 CLI 冷启动阈值，避免
默认门禁漏掉“顶层重依赖”这一类回归。

## 3. 阈值与观测

本机单轮观测与阈值（毫秒）：

| suite | 场景 | 参数 | 观测中位 | 阈值 | 余量 |
| --- | --- | --- | ---: | ---: | ---: |
| spec | yaml-parse | roles=50 | 6.97 | 60 | 8.6× |
| spec | load | roles=8 | 1.87 | 20 | 10.7× |
| spec | load | roles=50 | 7.30 | 60 | 8.2× |
| decision | build-messages | large | 0.0187 | 1.0 | 53× |
| decision | parse | valid-deliver-4k | 0.0032 | 0.2 | 62× |
| decision | decide | valid | 0.0017 | 0.2 | 120× |
| pipeline | task-create | — | 0.0006 | 0.05 | 88× |
| pipeline | action-delegate | — | 0.0093 | 0.5 | 54× |
| pipeline | scheduler-call | — | 0.0146 | 0.5 | 34× |
| pipeline | snapshot-publish | 100, warm | 0.0374 | 1.0 | 27× |
| pipeline | snapshot-publish | 100, cold | 0.5152 | 8.0 | 16× |
| pipeline | recorder-export | 200 条 | 1.724 | 25 | 15× |
| e2e | launch | roles=1 | 1.87 | 30 | 16× |
| e2e | task-direct | human->w1 | 0.173 | 3.0 | 17× |
| e2e | task-pm | human->pm->w1->pm | 0.445 | 4.0 | 9× |
| e2e | task-throughput | 10 条 × 4 轮 | 0.175 | 3.0 | 17× |
| e2e | stage-submit-to-dispatch | human->w1 | 0.104 | 3.0 | 29× |
| e2e | stage-total | human->pm->w1->pm | 0.337 | 5.0 | 15× |
| cli | cold-start | `--version` | 29.6 | 300 | 10× |

阈值只用于拦截数量级退化，不构成新的绝对性能承诺；精确的按比例回归仍用
`tools/bench_gate.py` 在同机交替采样下判断。

## 4. 红绿证据

先写阈值测试再收敛实现，过程中出现过两类真实失败：

```text
# 首次运行：e2e 首样本含组织冷启动，12.6ms 被计入中位数
AssertionError: e2e/stage-total{'pipeline': 'human->pm->w1->pm'} 中位约 6.6ms
超过回归阈值 5.0ms（约 1.3×）

# 场景参数不一致：阈值写 rounds=1，fixture 实际采集 rounds=4
AssertionError: e2e-task-throughput[rounds=1,tasks_per_round=10] 匹配到 0 个场景
```

修正方式是让 fixture 采集 8 个 e2e 样本并忽略明显冷启动，同时把吞吐参数改为实际
采集的 `rounds=4`；没有为了过测试而放宽任何热路径阈值。

最终：

```text
$ python -m pytest tests/bench/test_bench_thresholds.py -q
22 passed in 0.75s
```

## 5. 验收命令

| 检查项 | 命令 | 结果 |
| --- | --- | --- |
| 阈值测试 | `python -m pytest tests/bench/test_bench_thresholds.py -q` | 22 passed |
| 全量测试 | `python -m pytest -q` | 622 passed, 4 skipped |
| Lint | `ruff check .` | All checks passed |
| 格式 | `ruff format --check .` | 260 files already formatted |
| 类型 | `mypy` | Success: no issues found in 49 source files |
| 可追溯性 | `python tools/check_trace.py` | 通过 |
| 文档一致性 | `python tools/check_docs.py --verify-count` | 622 passed / 4 skipped |
| CLI 示例 | `python tools/check_cli_examples.py` | 通过 |

跳过的 4 项仍是 3 个 Windows/PowerShell 专用脚本用例与 1 个 `platoon.api` 已存在的自检，
与 P60 / P61 一致。

## 6. 边界

- 不修改业务行为、任务状态机、录制格式或错误码语义。
- 不替代完整基准矩阵；`python -m tests.bench --suite all` 仍用于刷新第 10 节那种带环境说明的数据。
- 阈值按当前共享开发机的量级设定，跨机器只用于拦截数量级异常；若 CI runner 明显更慢，
  应优先调整阈值而不是删除断言。
- 不创建 tag、不直接修改 `main`。
