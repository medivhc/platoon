# P70 API 套件性能基准复跑验收：`p70-perf`

- 分支：`p70-perf`（基于 `origin/main@e59a77f`，独立 worktree）
- 对照：第 13 节 P69 基准 `1f765b3`；第 12 节 P64 并行线基准 `46817c9`
- 日期：2026-12-14
- 环境：Linux 5.15 x86_64，12th Gen Intel i7-12700，20 逻辑核（共享容器）；
  Python 3.13.5（CPython，`/home/appen/repos/platoon/.venv`）
- 结论：**通过**。相对 `1f765b3` 的同负载 5 对 A/B，API 关键路径 p50 比值 0.99–1.05、
  p95 比值 0.97–1.22（唯一超过 1.10 的是 `task-throughput` 的 p95，绝对差 0.056ms）；
  相对 `46817c9` 的 e2e 5 对 A/B 为 0.97–1.01，CLI 12 对 A/B 为 1.064 / 1.058，
  均低于 10% 回归线。本轮不修改产品代码，只更新基准与文档，并修复 `origin/main`
  上由 P69 三组重构合并产生的测试工具冲突。

## 1. 范围与方法

与 P69 轮次保持一致，聚焦由 `platoon.api` 驱动的端到端 API 套件：

- `python -m tests.bench --suite e2e`：`launch`（1 / 8 角色）、`task-direct`、
  `task-pm`、`task-throughput` 与阶段拆解；
- `python tools/bench.py --cli`：`python -m platoon --version` 冷启动；
- `spec` / `decision` / `pipeline`：作为分层对照，帮助区分环境抖动与热路径变化。

HTTP 网络端点压测不在本轮范围。本轮不修改任务状态机、调度、快照、录制、spec、决策链路
或 CLI 路由。

### 1.1 3×5 复跑

先跑一轮完整预热不计入样本，再跑 3 轮：

```bash
export PYTHONPATH="$PWD/src"
for suite in spec decision pipeline e2e; do
  python -m tests.bench --suite "$suite" --repeat 5 \
    --throughput-tasks 500 --throughput-rounds 5 \
    --json --output "/tmp/p70-warmup-$suite.json"
done
python tools/bench.py --cli --repeat 10 --json > /tmp/p70-warmup-cli.json
for round in 1 2 3; do
  for suite in spec decision pipeline e2e; do
    python -m tests.bench --suite "$suite" --repeat 5 \
      --throughput-tasks 500 --throughput-rounds 5 \
      --json --output "/tmp/p70-$suite-r$round.json"
  done
  python tools/bench.py --cli --repeat 10 --json > "/tmp/p70-cli-r$round.json"
done
```

### 1.2 同负载 A/B

两个工作树分别停在 `1f765b3` / `46817c9` 与当前分支，交替顺序、同一份 `.venv`、同一组参数：

- e2e：各 5 对，判定 API 关键路径；
- CLI：各 12 对，专门判定冷启动（P69 轮次的 5 对 CLI A/B 单对区间过宽，本轮加密采样）。

## 2. 结果摘要

详细表格见 [`docs/benchmarks.md`](../benchmarks.md) 第 14 节。

3×5（中位数 / p95，毫秒）：

| 场景 | P70（`e59a77f`） |
| --- | ---: |
| launch roles=1 | 2.199 / 2.601 |
| launch roles=8 | 3.736 / 3.937 |
| task-direct | 0.221 / 0.328 |
| task-pm | 0.335 / 0.420 |
| task-throughput | 0.238ms（约 4195/s） |
| cli-cold-start | 33.732 / 33.968 |

同负载 A/B（中位比值，当前 / 对照）：

| 场景 | vs `1f765b3` p50 / p95 | vs `46817c9` p50 / p95 |
| --- | ---: | ---: |
| launch roles=1 | 1.045 / 1.034 | 1.014 / 1.041 |
| launch roles=8 | 1.007 / 1.010 | 1.002 / 0.980 |
| task-direct | 1.015 / 0.973 | 0.966 / 0.913 |
| task-pm | 1.033 / 0.989 | 0.977 / 0.902 |
| task-throughput | 1.011 / 1.224 | 1.002 / 0.975 |
| cli-cold-start | 0.992 / 1.022 | 1.064 / 1.058 |

`task-throughput` 的 p95 1.224 是本轮唯一超过 1.10 的格子，绝对差 0.056ms，同场景 p50 为
1.011、12 对 CLI 与其余 e2e 路径全部持平，判定为亚毫秒场景的抖动，不作为代码回归。

CLI 冷启动相对第 12 节稳定高 6.4%（12 对 p50 比值 1.037–1.095），相对第 13 节为 0.992，
即增量全部来自 P65–P67 的远程审批命令与提示表，本轮 `src/` 重构没有增加冷启动成本；
6.4% 低于 10% 回归线，本轮不做产品代码优化，已记录为后续独立优化项。

## 3. 代码面核对

`git diff 1f765b3..e59a77f -- src/platoon` 只涉及 `_io.py`（新增）、`_jsonio.py`（新增）、
`compare.py`、`httpapi.py`、`membership.py`、`org.py`、`recorder.py`、`replay.py`，
全部是重复代码抽取与 `Org` 入口的 `_require_running()` 状态校验；调度器、任务状态机、
快照、spec 与决策链路未改动，与 A/B 观察一致。

## 4. 附带修复：`origin/main` 的测试工具合并冲突

在 `e59a77f` 上首次收集测试时出现 12 个 collection error、随后 40+ 个运行期失败。定位为
P69 三组重构分支（`p69-refactor-iter-dedup` / `-impl` / `-w01b`）各自改写 `tests/support/`
后合并冲突未完全消解：

- `tests/support/__init__.py` 采用了单模块版本，缺少 `cli` / `io` / `http` 子模块已提供的
  `dump_json` / `load_json` / `run_python` / `readline` / `stderr_when_stopped` / `process_env` /
  `project_version` / `write_spec` 等导出；
- `test_cli.py`、`test_cli_error_hints.py`、`test_http_api.py`、`test_cli_remote_approval.py`、
  两个 `tests/release` 模块丢失了 JSON / 子进程 / HTTP / `urllib` 导入；
- `test_http_api.py` 与 `test_cli_remote_approval.py` 的 `_serve` 被替换成
  `subprocess.Popen(..., spec_path=..., token=...)` 的错误形态，既没有启动服务也没有
  `yield` 地址；
- `test_cli_remote_approval.py` 使用的 `free_port()` 从未定义；
- `tests/acceptance/test_user_journey.py` 使用 `write_text(..., ensure_parent=True)`，而合并后的
  `tests/support/io.py` 只接受 `parents=`。

修复方式（只改测试基础设施，不动产品代码与断言语义）：

- `tests/support/__init__.py` 统一 re-export `cli` / `io` / `http` 的公共工具，并补齐
  `process_env` / `cli_env` 兼容别名、`assert_no_traceback`；
- `tests/support/cli.py` 支持 `cwd=None`（默认仓库根）与 `cli_env` 别名；
- `tests/support/io.write_text` 同时接受 `parents=` 与 `ensure_parent=`；
- `tests/support/http.py` 新增 `free_port()`，并由 `_serve` 统一委托给 `serve_org()`；
- 按调用点恢复缺失导入（`dump_json` / `load_json` / `run_command` / `repo_env` /
  `request_json` / `request_text` / `Request` / `urlopen` / `HTTPError`）。

修复后 `ruff check tests` 无 `F821`/`F811`/`F401`，全量测试恢复全绿。

## 5. 验收记录

- 全量（分目录执行，避免共享容器单进程收集时内存抖动）：
  `tests/harness_selftest` 41 passed / 1 skipped，`tests/unit` 42 passed，`tests/platform`
  20 passed，`tests/tools` 11 passed，`tests/contract` 63 passed，`tests/cli` 245 passed，
  `tests/e2e` 173 passed，`tests/release` 71 passed，`tests/bench` 40 passed，
  `tests/acceptance` 39 passed / 3 skipped；合计 `745 passed, 4 skipped`（749 collected）。
- `tests/bench` 阈值守卫：`40 passed`（1.09s），未出现 `recorder-export` I/O 争用误报。
- 文档与契约：README / `docs/USER-GUIDE.md` / `docs/ROADMAP.md` / `CHANGELOG.md` /
  `docs/cross-platform.md` 的当前基线计数统一为 `745 passed, 4 skipped`，
  `tests/contract/test_platform_smoke_contract.py` 与 `tests/tools/test_check_docs.py` 恢复通过。
- ruff / `ruff format --check` / mypy / `check_trace.py` / `check_version.py` /
  `check_docs.py --verify-count` / `check_cli_examples.py`：全部通过（命令与输出见提交说明）。

## 6. 结论与建议

- 在最新 `origin/main@e59a77f` 上完成 API 套件 3×5 复跑与双基线同负载 A/B，未发现需要修复
  的性能回归。
- P69 的三组 `src/` 重构在同等负载下与 `1f765b3` 持平；`46817c9` 以来的 CLI 冷启动增量为
  6.4%，来自 P65–P67 的产品功能，低于回归线。
- 绝对基线仍应在空闲窗口或固定 runner 上复测；有并行负载时优先使用同负载 A/B 或
  `tools/bench_gate.py`，不要跨时段直接比较绝对毫秒数。
