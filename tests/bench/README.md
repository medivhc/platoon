# tests/bench

Platoon 的分层性能基准。入口：

```bash
python -m tests.bench --suite all --repeat 50
```

也可以只跑一层：

```bash
python -m tests.bench --suite spec --roles 1 8 50
python -m tests.bench --suite decision
python -m tests.bench --suite pipeline --snapshot-sizes 10 100 1000
python -m tests.bench --suite e2e --throughput-tasks 500 --throughput-rounds 5
```

结果默认输出 Markdown；`--json` 输出机器可读格式，`--output PATH` 写入文件。当前基线数字与
环境说明见 [docs/benchmarks.md](../../docs/benchmarks.md) 第 6–8 节。

## 目录

- `support.py`：计时、统计、环境采集与 Markdown/JSON 格式化；
- `bench_spec.py`：YAML 解析、校验、规格转换；
- `bench_decision.py`：上下文构造、模型返回解析、一次完整决策；
- `bench_pipeline.py`：调度派发、动作执行、任务状态机、快照发布、录制导出；
- `bench_e2e.py`：真实组织上的启动、任务延迟、顺序吞吐与阶段拆解；
- `test_bench_smoke.py`：基准脚本自身的冒烟测试，随默认 `pytest` 运行；
- `test_bench_thresholds.py` + `thresholds.json`：热路径中位数阈值断言，随默认 `pytest` 运行；
  同时校验 P61 发布后关键路径的 2× 余量、闭区间、冷启动、参数匹配与非法配置边界。

## 口径

- 单次操作耗时用 `time.perf_counter_ns()` 测量，单位毫秒；`ops/s = 1000 / 平均毫秒`。
- 微基准在计时区间外创建夹具，只测目标函数。
- 端到端等待前 1ms 用 `sleep(0)` 让出 GIL，之后以 0.2ms 轮询；因此端到端数字包含轮询开销，
  pipeline 阶段拆解则使用调度线程内的真实模型调用时间戳。
- 默认 `pytest` 会跑冒烟测试与热路径阈值断言；完整基准会受机器负载影响，仍不作为 CI 门禁。
  阈值断言只拦截数量级退化，按比例判断的精确回归继续用 `tools/bench_gate.py`。
- 微基准直接 import 内部模块，用来分层定位成本；外部行为正确性仍由 `tests/e2e/` 的
  harness 用例保证，两者职责不重叠。
