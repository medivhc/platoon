# W-73 测试稳定性复测与基础设施加固

日期：2026-12-13　工作项：W-73（issue #35）　分支：`w73-testinfra`

基线：`origin/main` `3c04d85`（v1.0.0 之后，255 条用例）。上一轮 W-73 的结论见
[`p13-test-infra.md`](p13-test-infra.md)。

## 结论

- 当前 main 的全套用例基线稳定：连续 20 次全部一致（`252 passed, 4 skipped`），
  没有 failed / error / xfailed，也没有用例在部分运行中缺失。
- 复测同时复现了历史遗留的不稳定用例：
  `tests/e2e/test_rec_compare.py::test_F_REC_003_a_compare_without_changes_reports_no_differences`
  在 20 次中出现 1 次。该用例单独定向运行 600 次（其中 500 次在 24 个满载 CPU 进程下）
  没有复现，说明它与整套用例的并发/负载有关，而不是稳定可复现的断言错误。
- 失败根因仍在产品侧 `src/platoon/compare.py::_drive_to_rest()`：它只要求调度器空闲
  20ms，回放的首个 `_on_tick` 尚未注入录制中的人类操作时就会提前返回，把「还没开始
  回放」误判成「回放完成」。按 issue 范围（只修基础设施、不改用例预期）本轮没有修改
  `src/`，修复建议见文末。
- 修复 PR 只加固测试基础设施，不改任何用例断言、期望状态或公开契约：
  - 稳定性 soak 未显式设置 `PLATOON_PENDING` 时默认沿用 CI 约定 `xfail`；
  - 识别「JUnit 全绿但 pytest 进程非零退出」，不再误判为通过；
  - 报告记录代码版本、平台、时间缩放与最慢用例；
  - 报告直接带上失败用例的 JUnit 消息和失败运行输出尾部，复现时无需再翻临时目录；
  - 每日稳定性 workflow 显式设置 `PLATOON_PENDING=xfail` 与 UTF-8 环境。

## 环境与方法

| 项 | 值 |
| --- | --- |
| 分支基线 | `origin/main` `3c04d85` |
| Python | 3.13.5（CPython，仓库 `.venv`） |
| pytest | 9.2.0 |
| 平台 | Linux x86_64，20 逻辑 CPU，共享开发机 |
| 每次运行 | 独立 `--basetemp`、独立 JUnit XML；`PYTHONHASHSEED` 依次递增 |
| pending 约定 | `PLATOON_PENDING=xfail`（与 CI 一致） |
| soak 命令 | `python tools/check_stability.py --runs 20 --report ...` |

## 结果

### 1. 基线 soak（未改动的 main）

20/20 次一致，单次 `252 passed, 4 skipped`，单次 14.2–17.7s，总计 301.5s。
没有失败、报错、不一致或缺失用例。

### 2. 定向压力（历史不稳定用例）

对 `test_F_REC_003_a_compare_without_changes_reports_no_differences` 单独运行：

| 场景 | 次数 | 失败 |
| --- | ---: | ---: |
| 空载 | 100 | 0 |
| 24 个 CPU 满载进程 + 空载 | 100 | 0 |
| 24 个 CPU 满载进程 | 400 | 0 |

合计 600 次未复现；该用例在单独进程里始终通过，说明触发条件与整套用例的执行时序或
资源竞争有关。

### 3. 加固后的 soak（本分支）

<!-- SOAK_RESULTS -->
| 项 | 值 |
| --- | --- |
| 运行次数 | 20 |
| 每次结果 | `257 passed, 4 skipped` |
| 失败 / 报错 / 不一致 / 缺失 | 0 / 0 / 0 / 0 |
| 单次耗时 | 14.18–15.78s |
| 总耗时 | 292.8s |
| 报告 | `/tmp/opencode/w73-soak-final.md`（含代码版本、平台、`PLATOON_PENDING=xfail`、时间缩放与最慢用例） |

同一分支在加失败证据之前的中间复测中曾捕获到 1 次失败（20 次中的第 18 次，
`255 passed, 4 skipped` → `254 passed, 4 skipped, failed 1`）。失败用例正是上面的
`test_F_REC_003_a_compare_without_changes_reports_no_differences`，与基线观察一致；说明
该竞态仍会在整套用例的特定时序下出现，加固后的工具能稳定把它记录为「失败 + 结果不一致」，
不会因 JUnit 或退出码处理而被漏掉。

<!-- /SOAK_RESULTS -->

## 超时评估

- 用例内部统一使用 `wait_until` / `wait_*`，默认上限 10s，可由
  `PLATOON_TEST_TIME_SCALE` 整体放大；没有依赖固定 `sleep` 的新增等待。
- soak 单次全套 14–18s，远低于 `check_stability.py` 的单次 300s 超时；最慢用例是安装后的
  真实 CLI 旅程（约 4.3s），其余用例均低于约 1.1s。
- 监督类用例约 0.5–1.0s，仍低于默认等待余量；若在更慢的 Windows/ARM runner 上出现
  亚秒级超时，优先用 `PLATOON_TEST_TIME_SCALE=2` 复现，而不是放宽单个断言。

## 基础设施改动

| 改动 | 文件 | 作用 |
| --- | --- | --- |
| 默认 CI pending 约定 | `tools/check_stability.py` | 未显式设置时使用 `PLATOON_PENDING=xfail`，soak 与 CI 语义一致；显式环境变量仍可覆盖 |
| 检测非零退出 | `tools/check_stability.py` | JUnit 用例全绿但进程非零退出（pytest/插件/收集错误）时也判失败 |
| 报告元数据 | `tools/check_stability.py` | 记录代码版本（含未提交改动提示）、平台、Python、pending 模式、时间缩放 |
| 最慢用例 | `tools/check_stability.py` | 汇总各轮最大耗时 Top 10，为等待超时评估提供数据 |
| 失败证据 | `tools/check_stability.py` | 报告写入失败用例的 JUnit 消息与失败运行的输出尾部 |
| CI 约定 | `.github/workflows/stability.yml` | 显式设置 `PLATOON_PENDING=xfail`，统一 UTF-8 环境 |
| 自检 | `tests/harness_selftest/test_stability_tool.py` | 覆盖环境构造、非零退出识别、失败详情与最慢用例 |

未改动 `src/`；未修改任何 e2e 用例的断言、期望状态或公开契约。

## 证据命令

```bash
export PATH="$PWD/.venv/bin:$PATH"
PLATOON_PENDING=xfail pytest -q
ruff check . && ruff format --check .
mypy
python tools/check_trace.py
python tools/check_version.py
PLATOON_PENDING=xfail python tools/check_stability.py --runs 20 --report /tmp/w73/stability.md
```

## 后续修复建议

1. 单独修复 `compare._drive_to_rest()`：在判定静止前，至少要等回放注入完录制中的人类
   操作并处理过一轮 tick（可复用 `ReplayModel` 剩余调用或 `replay._drive_to_end()` 的
   结束判定），而不是只看调度器是否空闲 20ms。这属于产品行为修复，建议另开工作项，
   并同时加一条「首个 tick 被延迟」的确定性回归测试。
2. `Org.stop()` 在被录制中的 `stop` 动作标记停止后仍应关闭调度器；本轮测试侧已用
   `stop_org()` 规避，产品侧仍值得修复。
3. soak 每次使用相同测试顺序，只改变哈希种子，不能发现纯顺序依赖；若后续引入顺序敏感
   的全局状态，应再加入随机顺序或分组运行。
4. 本轮只在 Linux / Python 3.13 上做 20 次 soak；CI 仍通过 3.11–3.13 × Linux/Windows
   矩阵覆盖兼容性。
