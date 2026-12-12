# p13 测试基础设施加固验收

日期：2026-12-12　工作项：W-73（issue #35）　分支：`p13-test-infra`

## 结论

- 按 issue 要求连续运行全套用例找不稳定项；基线 10 次中出现 1 次
  `test_F_REC_003_a_compare_without_changes_reports_no_differences` 失败。
- 同时确认一个 100% 复现的测试隔离问题：回放「人类停止」后，`Org.stop()` 因组织已标记
  停止而提前返回，底层调度线程残留到后续用例。
- 本轮只改测试基础设施，没有修改 `src/`、没有改任何用例的断言或预期：
  - 新增 `tools/check_stability.py`，隔离临时目录与 `PYTHONHASHSEED` 连续跑全套并逐用例对比；
  - 新增 `PLATOON_TEST_TIME_SCALE`，慢机器可整体放大等待与心跳阈值；
  - 等待工具改为 1ms 起步、2 倍退避到 20ms，加快常见等待的收敛；
  - 新增 `stop_org()` 清理回放句柄，修复调度线程残留；
  - 关闭 HTTP 子进程管道，消除 `ResourceWarning`；
  - 开启 `--strict-markers`、`--strict-config`、`xfail_strict` 与 warnings-as-errors；
  - 新增每日定时稳定性 workflow（手动可触发），不阻塞 PR。
- 修复后 20/20 次运行结果一致：`188 passed, 1 skipped`，无失败、报错或不稳定用例。

## 环境

| 项 | 值 |
| --- | --- |
| 基线提交 | `bed81a9`（`origin/main`） |
| Python | 3.12.11 (CPython) |
| 平台 | Linux-5.15.0-139-generic-x86_64-with-glibc2.31 |
| CPU | 12th Gen Intel(R) Core(TM) i7-12700（20 逻辑核） |
| pytest | 9.2.0 |
| 采样 | 基线 10 次；修复后 20 次；每次独立 basetemp、JUnit XML、`PYTHONHASHSEED` |

## 基线：发现的问题

### 1. 回放对比偶发误报差异

10 次全套运行中有 1 次失败：

```text
tests/e2e/test_rec_compare.py::test_F_REC_003_a_compare_without_changes_reports_no_differences
assert True is False  # result["changed"] is False
```

单独复现时，失败样本的候选侧为空：

```text
candidate tasks: {}
candidate model_calls: 0
differences: t1/t2 presence + model_calls total
```

根因在 `src/platoon/compare.py` 的 `_drive_to_rest()`：它只要求调度器连续空闲 20ms，
而回放的首次 `_on_tick` 负责注入录制中的人类操作。共享机器负载高、调度线程尚未得到
时间片时，对比会提前返回，把「还没开始回放」误判成「回放完成」。同一场景在独立循环中
可复现（约 200 次中出现 1 次）。

该问题属于产品侧竞态；本轮按要求不改产品行为，已记录为后续独立修复项。

### 2. 回放停止后调度线程残留

`threading.enumerate()` 逐用例检查确认：`test_F_REC_002_i_replay_reproduces_a_human_stop`
之后稳定残留一个 `platoon-scheduler` 线程，直到整套用例结束。

根因：录制里的 `stop` 动作在回放时调用 `Org._stop()` 并把 `_stopped` 置为真；测试清理
再调用 `replayed.stop()` 时，`Org.stop()` 在开头直接返回，没有执行 `scheduler.stop()`。
调度线程本身是 daemon，不会阻止进程退出，但会进入后续用例的线程集合，增加调度噪声。

## 修复内容（仅测试基础设施）

| 改动 | 文件 | 作用 |
| --- | --- | --- |
| 稳定性检查工具 | `tools/check_stability.py` | 20 次循环、独立 basetemp/XML/哈希种子、逐用例对比、Markdown 报告 |
| 时间缩放 | `tests/e2e/harness/timing.py`、`harness.py`、`org_spec.py` | `PLATOON_TEST_TIME_SCALE` 统一放大等待与心跳阈值 |
| 自适应轮询 | `tests/e2e/harness/harness.py` | 1ms 起步、2 倍退避到 20ms，减少固定 20ms 量子 |
| 回放清理 | `tests/e2e/harness/harness.py`、`tests/e2e/test_rec.py`、`conftest.py` | `stop_org()` 补关已标记停止的调度器，消除线程残留 |
| HTTP 管道清理 | `tests/cli/test_http_api.py` | 显式关闭子进程 stdout/stderr，消除 ResourceWarning |
| 严格 pytest 配置 | `pyproject.toml` | 未知 marker/config、意外 warning、错误通过 xfail 都会失败 |
| 定时 soak | `.github/workflows/stability.yml` | 每日 20 次，报告作为 artifact；不阻塞 PR |
| 文档 | `tests/e2e/README.md` | 说明时间缩放、稳定性命令与回放清理约定 |

未改动 `src/`；未修改任何测试断言、期望状态或公开契约。

## 修复后结果

`python tools/check_stability.py --runs 20 --report /tmp/w73/stability-20.md`：

| 项 | 值 |
| --- | --- |
| 运行次数 | 20 |
| 每次结果 | `188 passed, 1 skipped` |
| 总耗时 | 约 147s |
| 单次耗时 | 7.22–7.83s |
| 失败 / 报错 / 不一致 / 缺失 | 0 / 0 / 0 / 0 |

线程检查：整套用例结束后 `platoon-scheduler` 线程数为 0。

## 证据命令

```bash
ruff check . && ruff format --check .
mypy
pytest -q
PLATOON_PENDING=xfail pytest -q
python tools/check_trace.py
python tools/check_version.py
python tools/check_stability.py --runs 20 --report /tmp/w73/stability-20.md
```

## 后续建议

1. 单独修复 `compare._drive_to_rest()`：至少等到回放的人类操作全部注入、`ReplayModel`
   无剩余调用，或调度器处理过一轮 tick 后再判定静止；可复用 `replay._drive_to_end()` 的
   判定条件。
2. 让 `Org.stop()` 在被录制中的 `stop` 动作标记停止后仍然关闭调度器（或在
   `stop()` 中区分「组织逻辑停止」与「调度线程停止」）。本轮用测试侧 `stop_org()`
   规避，产品侧仍值得修复。
3. 若稳定性 workflow 再次捕获 `test_F_REC_003_a`，直接按第 1 条修复，不要给用例加
   retry 或放宽断言。
