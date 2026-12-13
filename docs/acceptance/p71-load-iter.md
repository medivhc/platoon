# P71 · 并发/异常注入边界测试与小规模压测

**分支**：`p71-load-iter`（基于 `origin/main@d7618fa`）
**日期**：2026-12-14

## 背景

主线已具备限流、原子落盘、单线程调度、成员邀请与 HTTP 并发入口，但现有测试中真正
并发抢占同一资源的用例很少，异常注入也主要集中在组织层的 agent 崩溃恢复。P71 在不改
产品行为的前提下补一组边界用例，并用一轮小规模压测确认这些保护没有改变热路径数量级。

## 目标

- 新增至少 5 条并发/异常注入边界用例，覆盖限流窗口、原子写入、调度线程与邀请接受。
- 跑一轮小规模压测，把环境、样本数、p50/p95 与结论写入 `docs/benchmarks.md`。
- 全量测试、lint、类型检查、trace、文档计数、模块健康度与 CLI 示例检查全绿。
- 不直接修改或推送 `main`。

## 新增边界用例

| 文件 | 用例数 | 覆盖 |
| --- | ---: | --- |
| `tests/unit/test_load_boundaries.py` | 8 | 限流并发配额、窗口 cutoff、原子写并发/序列化失败、调度事件异常、异常处理器嵌套崩溃、停止后命令、邀请并发接受 |
| `tests/cli/test_http_api.py` | 1 | 8 个并发 POST 只穿过一个限流配额，其余稳定 429 |

关键断言：

- 16 个线程同时 `acquire()` 5 个配额时，恰好 5 个成功，11 个返回 `rate_limited`；
- 窗口起点恰好等于 cutoff 的记录被淘汰，窗口内记录仍会拒绝下一次请求；
- 8 个写入者用各自临时文件替换同一 JSON 目标时，读者不会读到半截文件；
- 序列化失败发生在落盘前，旧快照保持完整且不留下临时文件；
- 单事件处理崩溃后调度线程继续处理后续事件与命令；异常处理器再崩溃时线程停止并暴露嵌套异常；
- 停止后命令被拒绝，重复停止幂等；
- 8 个注册表并发接受同一邀请 token 时只加入一次成员，审计中只有一条成功接受；
- 并发 HTTP 请求在 `max_requests=1` 下只有一个 `202`，其余为 `429 rate_limited`。

## 压测结果

入口与完整数字见 [`docs/benchmarks.md`](../benchmarks.md) 第 15 节。测量环境为
Linux 5.15 / Python 3.13.5 / 20 逻辑核共享容器，启动时 load average 9.37。

| 场景 | 样本 | 中位数 / p95 |
| --- | ---: | ---: |
| launch roles=1 | 10 | 0.514 / 0.998ms |
| launch roles=3 | 10 | 0.746 / 1.146ms |
| task-direct | 10 | 0.222 / 0.411ms |
| task-pm | 10 | 0.370 / 0.468ms |
| CLI 冷启动 | 5 | 35.707 / 38.589ms |
| 8 会话 × 3 轮 | 24 条任务 | 2.621 / 2.802ms（2992.71 tasks/s） |
| API e2e task-direct | 5 | 0.2084 / 0.5130ms |
| API e2e task-pm | 5 | 0.5247 / 0.6269ms |
| API e2e 吞吐 | 100 × 3 | 0.2132 / 0.2142ms（4859.92 tasks/s） |

绝对数字与第 14 节处于同一数量级；本轮只新增测试与文档，没有修改 `src/` 产品代码。
共享容器负载造成的长尾已按原始样本标注，不作为产品回归。

## 验证

- `PYTHONPATH=src pytest tests -q`：`770 passed, 4 skipped`
- 新增 unit 边界用例连续复跑 5 轮：`8 passed`
- `ruff check .`
- `ruff format --check .`
- `mypy`
- `python tools/check_trace.py`
- `python tools/check_docs.py --verify-count`
- `python tools/check_health.py`
- `python tools/check_cli_examples.py`

## 非目标

- 不改变任务状态机、限流阈值语义、HTTP 路由、录制格式、成员权限矩阵或 CLI 行为。
- 不调整性能阈值，不把本轮小样本写成跨机器承诺。
- 不升级版本号、不创建 tag、不直接修改或推送 `main`。
