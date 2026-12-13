# 性能基准

本文给出 Platoon 启动路径、任务延迟与并发会话吞吐的可复现基准，并记录 P4 的性能优化结果。
数字只用于同一台机器上的前后对比和回归观察，不作为跨机器的绝对承诺。

> 本文包含以下基准：
>
> - 第 1–5 节是 P4 启动/任务优化基准，入口为 `tools/bench.py`，重点对比优化前后；
> - 第 6 节是 p4-bench 并行线新增的 spec 加载、决策链路与 pipeline 阶段基准，入口为
>   `python -m tests.bench`，重点是分层定位与回归观察；
> - 第 7 节是 P41 在 P39 合入后的任务吞吐、CLI 响应与安装耗时回归复跑；
> - 第 8 节是 P55 在 P52 稳定性扩展合入后的 3×5 基准复跑，与 P52 前的同机基线交替对比；
> - 第 9 节是 P32 常态化基准与回归门禁流程；
> - 第 10 节是 P61 在 v1.2.0 正式发布后的 3×5 基准刷新；
> - 第 11 节是 P64 在审批 HTTP 回归与监控文档合入后的 3×5 基准刷新；
> - 第 12 节是 P64 并行线 `p64-par-bench` 在 P65 / P66 合入后的独立 3×5 复跑，用于
>   交叉验证第 11 节；
> - 第 13 节是 P69 在 `1f765b3` 上的 API 套件 3×5 复跑与同负载配对 A/B，用于在高负载
>   窗口下区分环境抖动与代码回归；
> - 第 14 节是 P70 在 `e59a77f` 上的 3×5 复跑与双基线 A/B，确认 P69 三组重构没有拖慢
>   启动、任务与 CLI 冷启动；
> - 第 15 节是 P71 在 `d7618fa` 上的小规模并发/异常边界压测，记录新增边界用例与
>   `tools/bench.py` / `python -m tests.bench` 的单轮小样本观测。
> - 第 16 节是 P76 在 `c906eb6` 上的 API 套件 3×5 复跑与同负载 A/B，对照第 14 节
>   确认 P70 告警、成员拆分与 P71 边界用例合入后没有性能回归。

## 1. 如何复现

在仓库根目录：

```bash
# 安装开发依赖后（需要 Python 3.11+；本文使用 3.13）
python tools/bench.py --repeat 30 --agents 1 3 8 \
  --workspace --tasks --cli --throughput --sessions 50 --rounds 10

# 等价的全量命令
python tools/bench.py --all --repeat 30 --agents 1 3 8 --sessions 50 --rounds 10

# 机器可读结果
python tools/bench.py --all --repeat 30 --agents 1 3 8 --json
```

参数：

- `--repeat`：每个场景的测量次数，默认 20；本文使用 30。
- `--agents`：启动场景的角色数；本文测 1、3、8 个角色。
- `--workspace`：额外测“每个 agent 创建一个 git worktree”的启动。
- `--tasks`：测任务端到端延迟（人类直接下发、PM 委派并回交人类）。
- `--cli`：测 `python -m platoon --version` 的冷启动（含解释器与模块导入）。
- `--throughput`：测 50 路并发会话的吞吐。
- `--sessions` / `--rounds`：并发会话数与测量轮数，默认 50 / 5；本文使用 50 / 10。
- `--all`：开启 `--workspace --tasks --cli --throughput`。

输出包含环境元数据（Python、平台、CPU 数、HEAD）与每个场景的 `min / median / mean / p95 / max`、
并发场景的 `sessions / tasks / tasks_per_s`，以及原始样本，便于复核。

## 2. 环境

| 项 | 值 |
| --- | --- |
| 机器 | Linux 5.15 x86_64，20 逻辑核（共享容器） |
| Python | 3.13.7 |
| 依赖 | `pyyaml`，scripted 模型 |
| 基线提交 | `1b83487`（`main`，含 P3 CLI 产品化） |
| 优化提交 | 本分支 P4 HEAD（基于 `1b83487`） |
| 测量方式 | 墙钟时间，进程内公开 API；CLI 为真实子进程 |
| 采样 | 基线 / 优化交替各跑 6 轮完整矩阵，表中取各轮结果的中位数 |

> 容器与宿主机上都可能有其它负载（例如并行构建、语言服务器），因此单次结果会有抖动。
> 本文所有对比都来自交替重复运行，而不是“优化前跑一次、优化后跑一次”。

## 3. 结果

单位：毫秒。`launch` 不含工作区；`launch-workspace` 为每个角色创建一个 git worktree。

| 场景 | 角色数 | 基线中位 | 优化后中位 | 变化 | 基线 p95 | 优化后 p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| launch | 1 | 1.996 | 0.399 | -80.0% | 2.349 | 0.642 |
| launch | 3 | 2.609 | 0.657 | -74.8% | 3.450 | 1.745 |
| launch | 8 | 2.757 | 1.310 | -52.5% | 6.138 | 2.091 |
| launch-workspace | 1 | 21.109 | 14.406 | -31.8% | 22.435 | 22.427 |
| launch-workspace | 3 | 41.562 | 9.155 | -78.0% | 47.213 | 27.479 |
| launch-workspace | 8 | 85.158 | 27.835 | -67.3% | 106.777 | 39.719 |
| task-direct-deliver | — | 6.646 | 0.153 | -97.7% | 7.676 | 0.292 |
| task-pm-acceptance | — | 9.192 | 0.386 | -95.8% | 12.509 | 0.936 |
| cli-cold-start | — | 57.566 | 26.354 | -54.2% | 59.366 | 28.477 |

50 路并发会话（每轮 50 个任务，共 10 轮）：

| 场景 | 基线 | 优化后 |
| --- | ---: | ---: |
| 吞吐中位（tasks/s） | 901.7 | 1250.9 |
| 吞吐范围（tasks/s） | 770.3 – 1000.3 | 956.4 – 4192.7 |
| 每轮延迟中位（ms） | 66.0 | 43.2 |
| 每轮延迟 p95（ms） | 89.7 | 54.8 |

说明：

- `task-*` 的收益来自调度器空闲唤醒：基线固定 5ms 轮询，单轮任务即使计算量很小也要等下一次
  轮询；优化后命令/事件到达即唤醒，端到端延迟进入亚毫秒级。这是本次最大的单点收益。
- `cli-cold-start` 与 `launch-workspace` 的收益分别来自 CLI 按需导入和并行创建工作区，见第 4 节。
- `launch` 的绝对时间很小，容易受噪声影响；6 轮交替采样的中位数仍显示稳定下降。
- 50 路并发会话吞吐的方差明显大于其它场景：优化后 6 轮中有 2 轮达到约 4200 tasks/s，其余在
  960–1420 tasks/s；每轮延迟也会随轮次增长。这与容器内外部 CPU 竞争、Python GIL 和 50 个
  调度线程的上下文切换一致，不应单独解读为产品内部泄漏。基线在同样环境下稳定在 770–1000
  tasks/s，方向性结论是优化后吞吐更高、单轮延迟更低。
- 并发场景使用 50 个**独立** `Org`，每个组织有自己的调度线程；每轮给每个会话下发一条直接
  交付任务。这样测量的既不是单组织串行吞吐，也不是线程创建成本。

## 4. 做了什么

### 4.1 调度器空闲唤醒

`Scheduler` 原来在无事可做时固定等待 `5ms`，任何新命令/事件/定时器都要等下一次轮询。P4 增加
`_wake_event`：`call`、`post_event`、`post_timer`、`stop`、`start` 都会唤醒空闲线程；队列顺序
仍由 FIFO 决定，状态仍只在调度线程修改。默认 `idle_wait_s` 保留为 5ms，作为没有唤醒源时的兜底
轮询间隔。

### 4.2 并行创建工作区

`WorkspaceManager.create_all()` 在启动阶段并行创建全部 agent 的 worktree。工作区之间互不依赖，
并发只影响创建耗时，不影响角色顺序、任务 ID 或事件顺序。失败时统一清理本次尝试过的路径，
保持“启动失败不留下 worktree”的既有语义；并发上限为 8，避免大组织一次拉起过多 `git` 进程。

### 4.3 CLI 按需加载

`platoon --version`、`--help`、`validate` 不再在模块加载阶段导入 `api`、`org`、`spec` 和 `yaml`，
而是在真正执行 `run` / `validate` 或输出 YAML 时再导入。`platoon.cli` 的模块加载累计时间从约
43.7ms 降到约 11.8ms，CLI 冷启动中位数从约 57ms 降到约 26ms。

### 4.4 任务快照缓存

`Org` 发布快照时原来会为全部历史任务重新生成深拷贝；任务越多，每条事件的开销越大。P4 给
`Task` 增加 `revision`，只在状态、结果、进度、子任务等真正变化时递增；`Org` 按 `revision`
缓存每个任务的快照。对外返回的仍是深拷贝，调用方无法修改内部状态。该优化主要降低长会话、
大量历史任务下的并发开销。

## 5. 回归观察建议

在同一台机器上定期运行上面的命令，重点关注：

- `task-direct-deliver` / `task-pm-acceptance` 中位数，不应回到 5ms 量级；回到 5ms 通常意味着
  调度器又变成固定轮询。
- `launch-workspace` 8 角色的中位数与 p95，不应回到 100ms 量级。
- `cli-cold-start` 中位数，单次回归超过约 1.5 倍时先检查是否又引入了顶层重依赖。
- 50 路并发吞吐，应在同一时段与基线交替运行后比较；只看单次结果容易被外部负载误导。

若需要更严格的门槛，可在 CI 的固定 runner 上先采集一段时间的分布，再按 p95 设定阈值；
在此之前，本文只提供可复现的观测基线。

## 6. p4-bench：spec 加载、决策链路与 pipeline 阶段

本节是 p4-bench 并行线新增的分层基准。与第 1–5 节关注“优化前后差多少”不同，这里把一次
组织运行拆成 spec 加载、决策链路、pipeline 各阶段和端到端四条链路，用于定位回归发生在
哪一层，并给出可直接复现的基线数字。

P29 已在 W81 合入后的 `main` 上复跑并刷新本节数字；第 6.5 节给出与 W81 合入前基线的对照，
以及任务链路吞吐退化的根因和后续建议。

### 6.1 如何复现

在仓库根目录执行：

```bash
# 全量：spec + 决策 + pipeline + 端到端，50 个样本
.venv/bin/python -m tests.bench --suite all --repeat 50

# 只跑某一层
.venv/bin/python -m tests.bench --suite spec --roles 1 8 50
.venv/bin/python -m tests.bench --suite decision
.venv/bin/python -m tests.bench --suite pipeline --snapshot-sizes 10 100 1000
.venv/bin/python -m tests.bench --suite e2e --throughput-tasks 500 --throughput-rounds 5

# 机器可读结果 / 写入文件
.venv/bin/python -m tests.bench --suite all --repeat 50 --json
.venv/bin/python -m tests.bench --suite all --repeat 50 --output /tmp/platoon-bench.md
```

基准入口在 `tests/bench/`，只依赖标准库，不要求安装 `pytest-benchmark`：

- `bench_spec.py`：YAML 解析、校验、规格转换与回写；
- `bench_decision.py`：上下文构造、模型返回解析、完整一次决策（不含真实模型网络耗时）；
- `bench_pipeline.py`：调度派发、动作执行、任务状态机、快照发布与录制导出；
- `bench_e2e.py`：真实调度线程上的启动、直接交付、PM 委派链、顺序吞吐与阶段拆解；
- `test_bench_smoke.py`：基准脚本自身的冒烟测试，默认随 `pytest` 运行，只跑极小样本；
- `test_bench_thresholds.py` + `thresholds.json`：热路径中位数阈值断言，默认随 `pytest` 运行。

口径：

- 每个样本是一次（或一批）操作的总耗时，换算成**单次操作毫秒**；`ops/s = 1000 / 平均毫秒`。
- 微基准在计时区间外准备夹具，只计被测函数；计时使用 `time.perf_counter_ns()`。
- 端到端等待任务终态时前 1ms 用 `sleep(0)` 让出 GIL，之后以 0.2ms 轮询；因此端到端中位数
  包含轮询唤醒成本，而阶段拆解的时间戳取自调度线程内的真实模型调用边界。
- 所有数字都来自同一台机器、同一时段；容器或宿主机的其它负载会带来抖动，回归判断应看中位数
  并在同一时段交替运行基线与候选。

### 6.2 环境

| 项 | 值 |
| --- | --- |
| Python | 3.12.16 (CPython) |
| 平台 | Linux-5.15.0-139-generic-x86_64-with-glibc2.31 |
| CPU | 12th Gen Intel(R) Core(TM) i7-12700（20 逻辑核） |
| 测量提交 | `8b60071`（`p29-bench-docs`） |
| 测量时间 | 2026-12-13T04:14:49+0800 |
| 计时方式 | `time.perf_counter_ns()`，单进程墙钟时间 |

本次复跑使用 W81 合入后的 `main`（`8b60071`），与 2026-12-12 的 `a2ec974` 基线同机、同时段
口径一致。spec / decision / pipeline 的单项成本都在噪声范围内；端到端任务链路出现数量级
退化，原因与复验数据见 6.5。

### 6.3 结果

#### 6.3.1 spec 加载

| 场景 | 参数 | n | 中位 ms | p95 ms | min ms | max ms | ops/s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| yaml-parse | roles=1, yaml_bytes=831 | 50 | 0.7789 | 0.8008 | 0.7489 | 0.8084 | 1284.51 |
| validate | roles=1, yaml_bytes=831 | 50 | 0.0025 | 0.0026 | 0.0024 | 0.0027 | 402632.90 |
| parse | roles=1, yaml_bytes=831 | 50 | 0.0112 | 0.0120 | 0.0109 | 0.0123 | 88900.96 |
| load | roles=1, yaml_bytes=831 | 50 | 0.8226 | 0.8587 | 0.7799 | 0.9100 | 1212.19 |
| to-dict | roles=1, yaml_bytes=831 | 50 | 0.0042 | 0.0044 | 0.0042 | 0.0046 | 234290.80 |
| yaml-parse | roles=8, yaml_bytes=1573 | 50 | 1.7277 | 1.7788 | 1.6582 | 1.7929 | 578.71 |
| validate | roles=8, yaml_bytes=1573 | 50 | 0.0100 | 0.0101 | 0.0098 | 0.0103 | 100169.45 |
| parse | roles=8, yaml_bytes=1573 | 50 | 0.0234 | 0.0239 | 0.0230 | 0.0242 | 42660.65 |
| load | roles=8, yaml_bytes=1573 | 50 | 1.8586 | 1.8968 | 1.7801 | 1.9133 | 540.12 |
| to-dict | roles=8, yaml_bytes=1573 | 50 | 0.0058 | 0.0060 | 0.0056 | 0.0061 | 172918.12 |
| yaml-parse | roles=50, yaml_bytes=6066 | 50 | 7.6050 | 7.9057 | 7.1708 | 8.0714 | 131.00 |
| validate | roles=50, yaml_bytes=6066 | 50 | 0.0490 | 0.0504 | 0.0483 | 0.0507 | 20336.57 |
| parse | roles=50, yaml_bytes=6066 | 50 | 0.0883 | 0.0918 | 0.0870 | 0.0931 | 11256.47 |
| load | roles=50, yaml_bytes=6066 | 50 | 7.4052 | 7.8658 | 7.2726 | 9.8126 | 133.52 |
| to-dict | roles=50, yaml_bytes=6066 | 50 | 0.0134 | 0.0136 | 0.0131 | 0.0139 | 74724.53 |

YAML 解析仍占绝对主导：50 个角色的声明只有 6.1KB，`yaml.safe_load` 中位数约 7.61ms，占
`load` 总耗时 7.41ms 的绝大部分；业务校验、规格转换和 `to_dict` 都不到 0.1ms。也就是说，
spec 加载的优化空间主要在 YAML 解析器（例如是否启用 C loader）和“是否需要在每次启动时重新
解析”，而不在校验代码。当前 50 角色单线程约 134 次/秒，启动路径上可以接受。

#### 6.3.2 决策链路

| 场景 | 参数 | n | 中位 ms | p95 ms | min ms | max ms | ops/s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| build-messages | context=small, chars=957 | 50 | 0.0070 | 0.0072 | 0.0069 | 0.0073 | 142485.87 |
| build-messages | context=large, chars=4296 | 50 | 0.0190 | 0.0195 | 0.0187 | 0.0196 | 52517.41 |
| parse | input=valid-deliver, chars=79 | 50 | 0.0010 | 0.0010 | 0.0009 | 0.0010 | 1038584.67 |
| parse | input=valid-deliver-4k, chars=4073 | 50 | 0.0032 | 0.0033 | 0.0031 | 0.0033 | 314806.39 |
| parse | input=invalid-json, chars=41 | 50 | 0.0015 | 0.0016 | 0.0015 | 0.0016 | 647033.09 |
| parse | input=unknown-action, chars=40 | 50 | 0.0007 | 0.0007 | 0.0007 | 0.0008 | 1422266.32 |
| parse | input=missing-field, chars=49 | 50 | 0.0010 | 0.0010 | 0.0010 | 0.0010 | 1029559.48 |
| decide | outcome=valid, chars=79 | 50 | 0.0017 | 0.0018 | 0.0016 | 0.0019 | 588385.16 |
| decide | outcome=invalid, chars=40 | 50 | 0.0013 | 0.0013 | 0.0013 | 0.0013 | 754252.48 |

`build_messages` 从 957 字符的小上下文到 4296 字符的大上下文，中位数从 7.0µs 增长到 19.0µs；
`parse` 对 79 字节合法交付约 1.0µs，对 4KB 交付约 3.2µs；完整 `decide` 在固定 provider 下约
1.3–1.7µs。Platoon 自身每回合的上下文拼装与协议校验仍只有几十微秒，相对真实大模型的百毫秒级
调用可以忽略。若这里出现数量级回归，优先检查 `build_messages` 是否重复深拷贝任务快照或共享
知识历史。

#### 6.3.3 pipeline 各阶段

| 场景 | 参数 | n | 中位 ms | p95 ms | min ms | max ms | ops/s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| task-create | unit=task | 50 | 0.0005 | 0.0005 | 0.0005 | 0.0005 | 1924957.46 |
| task-lifecycle | unit=task | 50 | 0.0012 | 0.0012 | 0.0011 | 0.0012 | 857461.15 |
| task-transition | unit=transition | 50 | 0.0001 | 0.0002 | 0.0001 | 0.0002 | 6981212.16 |
| task-progress | unit=report | 50 | 0.0001 | 0.0001 | 0.0001 | 0.0001 | 8212985.72 |
| task-result | unit=result | 50 | 0.0012 | 0.0012 | 0.0011 | 0.0012 | 854821.84 |
| task-snapshot | unit=snapshot | 50 | 0.0045 | 0.0046 | 0.0043 | 0.0047 | 222641.28 |
| task-cancel | unit=tree | 50 | 0.0004 | 0.0005 | 0.0004 | 0.0005 | 2294447.35 |
| action-delegate | unit=delegate | 50 | 0.0093 | 0.0095 | 0.0090 | 0.0097 | 107812.89 |
| action-report | unit=report | 50 | 0.0005 | 0.0005 | 0.0004 | 0.0005 | 2204466.96 |
| action-deliver | unit=deliver | 50 | 0.0057 | 0.0060 | 0.0056 | 0.0061 | 174189.75 |
| action-accept | unit=accept | 50 | 0.0045 | 0.0049 | 0.0043 | 0.0051 | 219639.90 |
| action-publish | unit=publish | 50 | 0.0166 | 0.0172 | 0.0159 | 0.0175 | 60218.99 |
| scheduler-call | unit=call | 50 | 0.0144 | 0.0149 | 0.0140 | 0.0153 | 69117.88 |
| snapshot-publish | tasks=10, cache=cold | 50 | 0.0853 | 0.1399 | 0.0777 | 0.1525 | 10821.91 |
| snapshot-publish | tasks=10, cache=warm | 50 | 0.0261 | 0.0590 | 0.0236 | 0.6676 | 23854.88 |
| snapshot-publish | tasks=100, cache=cold | 50 | 0.5094 | 0.5450 | 0.4842 | 3.0742 | 1753.04 |
| snapshot-publish | tasks=100, cache=warm | 50 | 0.0365 | 0.0672 | 0.0343 | 0.5287 | 17236.81 |
| snapshot-publish | tasks=1000, cache=cold | 50 | 4.9096 | 9.7104 | 4.5798 | 15.9079 | 181.51 |
| snapshot-publish | tasks=1000, cache=warm | 50 | 0.1340 | 0.1551 | 0.1261 | 0.1728 | 7282.17 |
| recorder-export | messages=200 | 50 | 3.4061 | 22.0695 | 2.9390 | 29.6073 | 135.84 |

任务状态机本身仍是亚微秒到微秒级：创建 0.6µs、一次状态转换 0.2µs、追加进度 0.1µs、生成任务
快照 4.7µs。动作层里委派约 9.3µs、交付约 5.7µs、验收约 4.5µs、频道发布约 16.6µs；调度线程
一次空命令往返约 14.4µs。

快照发布随任务数变化：

- 冷缓存：10 / 100 / 1000 条任务分别约 0.085 / 0.509 / 4.91ms，基本线性；
- 热缓存：同样规模约 0.026 / 0.037 / 0.134ms，1000 条任务下快约 37 倍。

这与 P4 的 revision 缓存结论一致。冷缓存发生在启动后第一次发布或大量历史任务同时变化时；
长会话常态是热缓存。若热缓存 1000 条任务的中位数回到毫秒级，应优先检查 revision 是否被误增
或缓存是否失效。

录制导出 200 条消息约 3.41ms（约 59 条/毫秒），主要成本是 JSON 序列化与落盘；它发生在导出
或验收节点，不在每回合热路径上。

#### 6.3.4 端到端与吞吐

| 场景 | 参数 | n | 中位 ms | p95 ms | min ms | max ms | ops/s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| launch | roles=1 | 30 | 1.7665 | 1.9986 | 1.6852 | 2.1733 | 556.40 |
| launch | roles=8 | 30 | 3.2897 | 3.5222 | 3.1738 | 3.5619 | 301.31 |
| task-direct | path=human->w1 | 30 | 0.2046 | 0.3303 | 0.1898 | 0.4242 | 4299.35 |
| task-pm | path=human->pm->w1->pm | 30 | 0.3724 | 0.5265 | 0.3505 | 0.7117 | 2458.16 |
| task-throughput | tasks_per_round=500, rounds=5 | 5 | 0.2699 | 0.2824 | 0.2616 | 0.2849 | 3687.83 |
| stage-total | pipeline=human->w1 | 30 | 0.1975 | 0.2386 | 0.1887 | 0.2726 | 4935.95 |
| stage-submit-to-dispatch | pipeline=human->w1 | 30 | 0.1319 | 0.1695 | 0.1266 | 0.1955 | 7300.33 |
| stage-deliver-to-terminal | pipeline=human->w1 | 30 | 0.0651 | 0.0697 | 0.0604 | 0.0771 | 15240.38 |
| stage-total | pipeline=human->pm->w1->pm | 30 | 0.3634 | 0.4130 | 0.3423 | 0.4211 | 2716.55 |
| stage-submit-to-dispatch | pipeline=human->pm->w1->pm | 30 | 0.1423 | 0.1808 | 0.1343 | 0.1834 | 6797.47 |
| stage-delegate-to-worker | pipeline=human->pm->w1->pm | 30 | 0.0734 | 0.0921 | 0.0667 | 0.1137 | 13240.89 |
| stage-deliver-to-accept | pipeline=human->pm->w1->pm | 30 | 0.0570 | 0.0633 | 0.0514 | 0.0652 | 17404.12 |
| stage-accept-to-deliver | pipeline=human->pm->w1->pm | 30 | 0.0158 | 0.0173 | 0.0141 | 0.0177 | 63132.24 |
| stage-deliver-to-terminal | pipeline=human->pm->w1->pm | 30 | 0.0714 | 0.0772 | 0.0677 | 0.0834 | 13854.27 |

- 启动：1 角色约 1.77ms，8 角色约 3.29ms，与 W81 合入前基本一致。
- 直接交付（human → w1）：中位数约 0.20ms，p95 约 0.33ms；P39 审计修复前为
  0.34ms / 0.41ms，W81 合入前约 0.10–0.12ms。
- PM 委派链（human → pm → w1 → pm）：中位数约 0.37ms，p95 约 0.53ms；P39 修复前为
  0.49ms / 0.60ms。
- 顺序吞吐：5 轮、每轮 500 条直接交付任务，中位单任务耗时 0.27ms（约 3688 tasks/s）；
  P39 修复前约 1.76ms（约 390 tasks/s），W81 合入前约 0.16–0.18ms（约 5600–6200 tasks/s）。

阶段拆解（中位数）：

| 阶段 | 直接交付 | PM 委派链 |
| --- | ---: | ---: |
| submit → 第一次模型调用（派发） | 0.132ms | 0.142ms |
| 委派 → 下级开始处理 | — | 0.073ms |
| 下级交付 → PM 开始验收 | — | 0.057ms |
| 验收 → PM 回交人类 | — | 0.016ms |
| 最后一次动作 → 人类观察到终态 | 0.065ms | 0.071ms |
| 合计 | 0.198ms | 0.363ms |

直接交付剩余的“submit → 派发”成本来自审计追加、文件锁与调度线程通信；P39 已把审计改为
追加式 sidecar，纯审计动作不再重写成员快照，见 6.5。两条链路的阶段耗时相加仍与总耗时一致
（冒烟测试会校验这一点），说明拆解没有漏计或重复计费。

### 6.4 回归观察建议

在同一台机器上定期运行第 6.1 节的命令，优先看中位数：

- `spec/load` 50 角色不应超过约 10ms；明显增长时先检查 YAML loader、角色数或校验中是否新增
  了外部调用。
- `decision/build-messages` 大上下文不应超过约 50µs；`decision/parse` 4KB 输入不应超过约
  20µs。超过通常意味着热路径里新增了深拷贝、字符串拼接或正则。
- `pipeline/task-*` 的单项操作应在个位数微秒；`action-delegate` / `action-deliver` 不应超过
  约 50µs；`scheduler-call` 不应回到毫秒级。
- `pipeline/snapshot-publish` 热缓存 1000 条任务不应超过约 0.5ms；冷缓存随任务数线性增长是
  预期行为，不应拿来和热缓存直接比较。
- `e2e/task-direct` 在 P39 审计修复后约 0.20ms；明显超过约 0.35ms 时先检查审计 sidecar
  是否又退化为全量重写。`e2e/task-pm` 当前约 0.37ms，回到 5ms 量级通常意味着调度器又变成
  固定轮询。
- `e2e/task-throughput` 在 P39 修复后约 3700 tasks/s；低于约 3000 tasks/s 时先对照
  6.5 的审计写入路径，再怀疑环境负载。

这些阈值是观察线而不是硬门禁：当前机器是共享容器，外部构建、语言服务器和并行基准都会影响
单次结果。若要进 CI，建议先在固定 runner 上采集一段时间的分布，再按 p95 设定阈值。

### 6.5 P29 复跑：W81 审计持久化带来的任务链路退化（P39 已修复）

P29 在 W81 合入后的 `main` 上复跑第 6 节，并在同一台机器、同一时段用 W81 合入前的
`95c1557` 做对照。spec / decision / pipeline 的单项数字与历史基线一致，但端到端任务链路明显
变慢：

| 场景 | W81 前（`95c1557`） | W81 后（`8b60071`） | 变化 |
| --- | ---: | ---: | ---: |
| `task-direct` 中位 / p95 | 0.118 / 0.144ms | 0.419 / 2.772ms | 3.5× 中位 |
| `task-pm` 中位 / p95 | 0.296 / 0.331ms | 0.591 / 1.778ms | 2.0× 中位 |
| `task-throughput` 单任务中位 | 0.179ms（约 5596 tasks/s） | 1.741ms（约 575 tasks/s） | 9.7× |
| `stage-submit-to-dispatch`（直接交付） | 0.051ms | 0.291ms | 5.7× |
| `launch` 1 / 8 角色 | 1.69 / 3.33ms | 1.81 / 3.38ms | 噪声内 |

根因：W81 让 `Org.submit` / `cancel` / `takeover` / `publish` 都调用
`MemberRegistry.record()` 写审计；`_transaction()` 在每次动作后把成员、邀请和不断增长的
审计日志**全量重写**到 `record_dir/members.json`。吞吐场景在同一个组织里连续提交 500 条任务，
每次都要序列化并原子替换越来越大的 JSON，整体退化为约 O(N²)。微基准不经过组织审计，所以
没有变化；任务链路的“submit → 派发”一段增长最明显，正好对应这次同步写。

影响与建议：

- 单任务 0.4ms 仍远低于真实模型延迟，但长会话、批量脚本和 500 条以上的顺序任务会明显变慢；
  当时吞吐比 W81 前低约一个数量级。
- P39 已按建议把审计改成追加式 `record_dir/members.audit.jsonl`，成员与邀请变更保留
  `members.json` 快照；纯审计动作不再重写快照。同一台机器、同一命令复验：

  | 场景 | P39 修复前（`1c73ee6`） | P39 修复后 | 变化 |
  | --- | ---: | ---: | ---: |
  | `task-direct` 中位 / p95 | 0.336 / 0.411ms | 0.205 / 0.330ms | -39% / -20% |
  | `task-pm` 中位 / p95 | 0.489 / 0.603ms | 0.372 / 0.527ms | -24% / -13% |
  | `task-throughput` 单任务中位 | 1.756ms（约 390 tasks/s） | 0.270ms（约 3688 tasks/s） | 9.5× |
  | `launch` 1 / 8 角色 | 1.80 / 3.29ms | 1.77 / 3.29ms | 噪声内 |

  顺序吞吐已达到 `≥ 3000 tasks/s` 的目标；`task-direct` 仍高于 W81 前的 0.10–0.12ms，
  剩余成本主要是追加式审计的文件锁/写入与调度线程通信，不再随历史任务数增长。
- P29 分支只记录已知问题；修复与验收证据见
  [`docs/acceptance/p39-audit-perf.md`](acceptance/p39-audit-perf.md)。

## 7. P41 性能回归复跑（P39 之后）

P41 在 P39 合入后的 `origin/main`（`a5225ea`）上复跑任务吞吐、CLI 响应与安装耗时，并在同一
时段用同一提交的独立 worktree 作为基线交替对照。结论：**未发现超过 10% 的回归**；
`p41-perf-bench` 未修改 `src/`，只刷新本节数字与验收记录。

### 7.1 环境与方法

| 项 | 值 |
| --- | --- |
| 机器 | Linux 5.15 x86_64，12th Gen Intel i7-12700，20 逻辑核（共享容器） |
| Python | 3.12.11（uv；上一轮记录为 3.12.16） |
| 依赖 | `pyyaml 6.0.4`、`pytest 9.2.0`、scripted 模型 |
| 基线提交 | `a5225ea`（`origin/main`，含 P39） |
| 分支 | `p41-perf-bench`（同一提交，不修改 `src/`） |
| 测量时间 | 2026-12-13 |
| 采样 | 基线与分支交替；端到端 10 轮、CLI 5 轮、安装 5 轮，表中取各轮中位数的中位数 |

复现命令：

```bash
# 任务链路与启动：每轮 repeat=50，吞吐 500 任务 × 5 轮
python -m tests.bench --suite e2e --repeat 50 --throughput-tasks 500 --throughput-rounds 5

# CLI 冷启动：每轮 50 个样本
python tools/bench.py --cli --repeat 50

# 安装：干净 venv + wheel + 安装后 smoke
python scripts/journey_e2e.py --python <python>
```

端到端场景走 `tests.bench` 的公开 API；CLI 使用真实子进程；安装使用
`scripts/journey_e2e.py` 的 install 阶段。容器与宿主机上的并行构建、语言服务器等负载会让单次
结果抖动，因此这里报告的是交替多轮的中位数，并用 p95 观察尾部。

### 7.2 结果

| 场景 | 指标 | 上一轮记录 | P41 基线 | P41 分支 | 分支 vs 基线 |
| --- | --- | ---: | ---: | ---: | ---: |
| task-direct | 中位 / p95 ms | 0.2046 / 0.3303 | 0.2032 / 0.3499 | 0.1973 / 0.3456 | -2.9% / -1.2% |
| task-pm | 中位 / p95 ms | 0.3724 / 0.5265 | 0.3800 / 0.4640 | 0.3884 / 0.5040 | +2.2% / +8.6% |
| task-throughput | 单任务中位 ms | 0.2699（3688/s） | 0.2681（3729/s） | 0.2707（3694/s） | +1.0% |
| launch | roles=1 中位 ms | 1.7665 | 1.7706 | 1.7853 | +0.8% |
| launch | roles=8 中位 ms | 3.2897 | 3.2466 | 3.2532 | +0.2% |
| cli-cold-start | `--version` 中位 / p95 ms | 26.354 / 28.477¹ | 21.766 / 23.521 | 21.556 / 23.237 | -1.0% / -1.2% |
| install | 干净 venv + smoke 秒 | 8.66² | 3.84 | 3.78 | -1.6% |

¹ CLI 的 P39 记录来自第 3 节 P4 基线（Python 3.13.7），与本次 3.12.11 不是严格同环境。
² 安装的 8.66s 来自 P27 验收，采集于更早的安装器与 pip 缓存状态；绝对耗时受缓存和网络影响。

### 7.3 对比与结论

- 任务吞吐：P41 分支约 3694 tasks/s，基线 3729 tasks/s，P39 记录 3688 tasks/s；三者差异在
  1% 内，明显高于 6.4 的 3000 tasks/s 观察线。
- 单任务延迟：`task-direct` 约 0.20ms、`task-pm` 约 0.39ms，与 P39 记录同一量级；分支与
  基线的差异全部小于 10%（`task-pm` 中位 +2.2%，p95 +8.6%），属于共享容器抖动。
- CLI：`--version` 冷启动约 21.6ms，与基线 21.8ms 基本一致；比第 3 节 P4 的 26.4ms 更低，
  未引入新的顶层依赖。
- 安装：干净 venv + wheel + smoke 约 3.8s，与基线 3.84s 基本一致；P27 的 8.66s 不能直接
  当作本次回归。
- 启动：1 / 8 角色分别约 1.79 / 3.25ms，与基线差异小于 1%，与 P39 记录一致。

### 7.4 回归处理

本轮未发现超过 10% 的回归，`p41-perf-bench` 不需要修改 `src/`。初筛时，`--suite all` 在同一
进程内依次跑 spec、decision、pipeline、e2e，且每轮固定“基线先、分支后”，端到端场景排在最后，
曾出现 `task-direct` / `task-pm` / `task-throughput` 15%–89% 的表观“回归”。把任务场景拆成独立
进程、让基线与分支交替执行后，差异回落到噪声范围。后续回归判断应继续使用交替采样，并优先看
中位数与 p95，不要用单次全量套件结果直接下结论。完整验收证据见
[`docs/acceptance/p41-perf-bench.md`](acceptance/p41-perf-bench.md)。

## 8. P55 基准复跑：P52 稳定性扩展之后（3×5）

P55 在 P52 稳定性扩展合入后的 `origin/main`（`4520b65`，含 P54 CLI 拆分）上复跑性能基准，
并在同一台机器、同一时段用 P52 合入前的 `a2cc8df` 独立 worktree 交替对照。

**结论：未发现 P52 引入的可复现性能回归。** 启动、任务延迟、顺序吞吐、快照发布与
spec/decision/pipeline 微基准都在同机基线噪声范围内；`task-throughput`、快照热缓存与
`scheduler-call` 还略快于基线。与第 6–7 节记录的历史绝对值相比，本轮启动与 CLI 数字偏高，
但同机基线同样偏高，属于共享容器当前负载，不是 P52 的代码变化。

### 8.1 环境与方法

| 项 | 值 |
| --- | --- |
| 机器 | Linux 5.15 x86_64，12th Gen Intel i7-12700，20 逻辑核（共享容器） |
| Python | 3.12.16（`/tmp/p50-venv`，CPython） |
| P52 前基线 | `a2cc8df`（`origin/main`，P52 合入前，独立 worktree） |
| 当前候选 | `4520b65`（`origin/main`，含 P52 + P54） |
| 测量时间 | 2026-12-13T17:45+0800 |
| 采样 | 3 轮 × 每场景 5 个样本；基线与候选逐轮交替 |
| 汇总 | 每场景先取单轮中位数，再取 3 轮中位数的中位数；p95 同理 |
| 进程隔离 | spec / decision / pipeline / e2e 各自独立进程，避免 7.4 记录的全量套件串扰 |

复现命令（候选与基线各执行 3 次，交替进行）：

```bash
for suite in spec decision pipeline e2e; do
  python -m tests.bench --suite "$suite" --repeat 5 \
    --throughput-tasks 500 --throughput-rounds 5
done
python tools/bench.py --cli --repeat 10   # 取 5 个冷启动样本
```

`tools/bench.py` 的 CLI 场景使用 `max(3, repeat // 2)` 个样本，因此 `--repeat 10` 得到与
其它场景一致的 5 个样本。

### 8.2 结果

端到端与 CLI（中位数 / p95，毫秒）：

| 场景 | 指标 | P52 前基线 | P55 当前 | 变化 |
| --- | --- | ---: | ---: | ---: |
| launch roles=1 | 中位 / p95 | 2.008 / 2.390 | 1.994 / 2.445 | -0.7% / +2.3% |
| launch roles=8 | 中位 / p95 | 3.571 / 4.092 | 3.591 / 3.705 | +0.6% / -9.5% |
| task-direct | 中位 / p95 | 0.239 / 0.380 | 0.245 / 0.411 | +2.3% / +8.1% |
| task-pm | 中位 / p95 | 0.403 / 0.485 | 0.417 / 0.501 | +3.5% / +3.3% |
| task-throughput | 单任务中位 | 0.389ms（2571/s） | 0.324ms（3086/s） | -16.7%（+20.0%） |
| cli-cold-start | 中位 / p95 | 33.492 / 109.698 | 32.248 / 47.475 | -3.7% / 噪声 |

分层微基准（中位数，毫秒）：

| 场景 | 参数 | P52 前基线 | P55 当前 | 变化 |
| --- | --- | ---: | ---: | ---: |
| spec/load | roles=50 | 7.683 | 8.071 | +5.1% |
| decision/build-messages | 大上下文 4296 字符 | 0.0185 | 0.0187 | +1.1% |
| decision/decide | valid 79 字符 | 0.0017 | 0.0017 | 0.0% |
| pipeline/action-delegate | delegate | 0.0099 | 0.0096 | -3.0% |
| pipeline/action-deliver | deliver | 0.0062 | 0.0060 | -3.2% |
| pipeline/scheduler-call | call | 0.0179 | 0.0155 | -13.4% |
| pipeline/snapshot-publish | warm, 1000 任务 | 0.1471 | 0.1441 | -2.0% |
| pipeline/snapshot-publish | cold, 1000 任务 | 5.180 | 5.024 | -3.0% |

说明：

- 共享容器当前负载明显高于第 6–7 节采集时：同一时段 P52 前基线的 `launch`、CLI 冷启动也
  比历史记录高（例如 CLI 基线中位数 33.5ms，而第 7 节记录为 21.6ms）。因此本轮以**同机
  交替基线**为准，不把历史绝对值当作回归判据。
- e2e 的 stage 拆分在 3×5 下抖动较大，单轮中位数可相差 ±50%，且与 `task-direct` 的
  +2.3% 不一致；本轮不单独用 stage 数字下结论。端到端总耗时与微基准均未显示回归。
- `task-throughput` 的 3 轮单任务中位数分别为 0.285 / 0.324 / 0.425ms，基线为
  0.301 / 0.460 / 0.389ms，区间重叠但本轮候选整体更快；结论只取“没有变慢”。
- P52 的改动集中在回放超时守卫与临时目录清理，不在上述启动/任务/快照热路径上；测量结果与
  这一预期一致。P54 只拆分了 CLI 模块并保留原有导入，CLI 冷启动变化在噪声内。

### 8.3 结论与建议

- 启动：1 / 8 角色分别约 1.99 / 3.59ms，与 P52 前基线差异在 1% 内。
- 任务链路：`task-direct` 约 0.245ms、`task-pm` 约 0.417ms，较基线 +2%～+4%，属于采样抖动；
  `task-throughput` 约 3086 tasks/s，高于基线 2571 tasks/s，仍高于 6.4 的 3000 tasks/s 观察线。
- 微基准：spec/decision/pipeline 与基线同一量级；快照热缓存 1000 任务约 0.144ms，
  `scheduler-call` 约 15.5µs，均未退化。
- 后续回归仍建议按 7.4 / 6.4 的方法：同一时段交替运行 P52 前基线与候选，优先看中位数与
  p95；当前共享容器的绝对数字不适合直接与第 6–7 节的历史表格逐格比较。

完整验收记录见 [`docs/acceptance/p55-bench-refresh.md`](acceptance/p55-bench-refresh.md)。

## 9. P32 常态化基准与回归门禁

P32 不重新定义一套绝对性能目标，而是把第 5、8 节反复使用的判断方法固化成可重复流程：
**同一台机器（或同一类 CI runner）上建立基线，之后按场景中位数比较，超过阈值就报告并
阻断。** 绝对值仍只用于同机前后对比，跨机器只适合观察数量级异常。

### 9.1 本地流程

```bash
# 1. 采样本轮结果（分层套件；也可换成 tools/bench.py --all）
python -m tests.bench --suite all --repeat 10 \
  --roles 1 8 --launch-roles 1 8 \
  --throughput-tasks 200 --throughput-rounds 3 \
  --json --output /tmp/bench.json

# 2. 第一次运行：把这台机器的结果保存为基线
python tools/bench_gate.py --current /tmp/bench.json --write-baseline /tmp/bench-baseline.json

# 3. 之后每次改动：与基线比较；中位数慢超过 1.25 倍即返回 1
python tools/bench_gate.py --current /tmp/bench.json \
  --baseline /tmp/bench-baseline.json --max-ratio 1.25 --report /tmp/bench-gate.md

# 观察期只报告、不阻断
python tools/bench_gate.py --current /tmp/bench.json \
  --baseline /tmp/bench-baseline.json --max-ratio 1.25 --warn-only --json
```

`tools/bench_gate.py` 同时接受两种 JSON：

- `python -m tests.bench --json`：按 `suite/scenario` 加 `params`（如 `roles=8`）区分场景；
- `python tools/bench.py --json`：按 `scenario` 加 `agents` / `sessions` / `rounds` 区分场景。

只比较两边都存在的场景；只有当前结果的新场景标为“新增”，只有基线的标为“基线独有”，
都不会被误判为回归。选 `--max-ratio 1.25` 表示允许 25% 的同机抖动；共享容器或首次接入
可以先用 `--warn-only` 观察几轮，再把阈值收紧。

### 9.2 每周 CI

`.github/workflows/bench.yml` 每周一 19:10 UTC（北京时间周二 03:10）运行，也支持手动
触发。流程是：

1. 跑 `tests/bench` 自检，确认门禁与基准基础设施本身没有坏；
2. 复跑分层套件（spec / decision / pipeline / e2e）与 `tools/bench.py --all`；
3. 从 `actions/cache` 恢复上一次成功运行的分层结果，作为滚动基线；
4. 用 `tools/bench_gate.py --max-ratio 2.5` 比较；首次运行只建立基线；
5. 把结果写进 Job Summary，并上传 `bench-layered.json`、`bench-e2e.json` 与
   `bench-gate.md` 三个 artifact。

CI 阈值取 2.5×，明显宽于本地的 1.25×：GitHub 共享 runner 的调度噪声比固定开发机大，
这一步主要拦“数量级退化”（例如误引入同步 I/O 或重复全量扫描），精确的 10%～25% 回归
仍应在同机用 9.1 的流程判断。需要更严格的门禁时，把工作流里的 `--max-ratio` 调小即可。

### 9.3 本轮冒烟

P32 在开发机上用 spec 套件（roles=1/8，每场景 3 个样本，共 10 个场景）验证了
“写基线 → 再比较”的闭环：

| 步骤 | 命令 | 结果 |
| --- | --- | --- |
| 写基线 | `tests.bench --suite spec ... --write-baseline` | 10 个场景写入 |
| 再比较 | `bench_gate --baseline ... --max-ratio 1.25` | 10 个场景全部“持平”，回归 0 |
| 门禁单测 | `pytest tests/bench/test_bench_gate.py -q` | 5 passed |

同一轮 spec 场景的中位数（毫秒）示例：`yaml-parse roles=1` 0.756、`load roles=1` 0.837、
`load roles=8` 1.813、`validate roles=8` 0.010。它们只用于确认流程可执行，不作为新的
性能承诺；正式回归仍以同机交替基线与 9.1 的阈值比较为准。

### 9.4 默认阈值断言（P62）

9.1 / 9.2 的门禁需要先采集基线再按比例比较；为了让每次 `pytest` 都能拦住“数量级退化”，
P62 新增了 `tests/bench/test_bench_thresholds.py` 与 `tests/bench/thresholds.json`。

- 覆盖 spec / decision / pipeline / e2e / CLI 共 19 个场景，包括 YAML 加载、决策解析、任务创建、
  委派动作、调度调用、快照冷热缓存、录制导出、启动、直接交付、PM 链路、顺序吞吐、阶段拆解
  与 CLI `--version` 冷启动。
- 阈值取当前同机中位数的约 8–120 倍，只按“数量级退化”设线；正常抖动与 10%～25% 的回归
  仍由 9.1 的同机交替基线判断。
- 断言失败会打印 `suite/scenario`、实际中位数、阈值倍数与排查方向；首样本冷启动若明显高于
  其余样本会被忽略，避免把一次性预热判成回归。
- P63 把第 10 节 P61 的 9 条关键路径观察值接入校验：阈值不得低于已发布基线，且至少保留
  2× 余量，防止阈值被误降或在场景改名后失效。
- 配置本身也有测试：每个 budget 必须匹配且只匹配一个真实场景；重复场景、非有限阈值和
  错误的断言都必须被拒绝。

复现：

```bash
pytest tests/bench/test_bench_thresholds.py -q
```

当前结果：`26 passed`（18 个场景 + 8 条配置/边界自检）。这些阈值只承诺拦截数量级退化，
不替代第 10 节那种带环境说明的完整刷新。

## 10. P61 基准刷新：v1.2.0 发布后（3×5）

P61 在 v1.2.0 正式发布后的 `origin/main`（`4911658`，含 P58 / P59 / P60）上做一次基准刷新，
用与 P55 相同的 3 轮 × 每场景 5 样本，对比第 8 节记录的 P55 结果（`4520b65`）。本轮没有
修改启动、任务、快照或 CLI 热路径，P58–P60 主要是验收脚本、发布定稿与文档改动。

**结论：未发现可复现性能回归。** 任务链路与分层微基准持平或略快，`task-throughput` 约
3667 tasks/s；`launch` 中位数较 P55 高 9%～10%，但绝对值仍在 4ms 内，且 p95 与 P55 的
共享容器噪声区间重叠。本轮只作为 v1.2.0 发布后的刷新快照，不构成新的绝对性能承诺。

### 10.1 环境与方法

| 项 | 值 |
| --- | --- |
| 机器 | Linux 5.15 x86_64，12th Gen Intel i7-12700，20 逻辑核（共享容器） |
| Python | 3.12.16（`/tmp/p50-venv`，CPython） |
| P55 对照 | `4520b65`（第 8 节，P52 + P54） |
| P61 当前 | `4911658`（v1.2.0 正式发布 + P58 / P59 / P60） |
| 测量时间 | 2026-12-13T21:30–21:31 +0800 |
| 采样 | 3 轮 × 每场景 5 个样本 |
| 汇总 | 每场景先取单轮中位数，再取 3 轮中位数的中位数；p95 同理 |
| 进程隔离 | spec / decision / pipeline / e2e / CLI 各自独立进程 |

复现命令（3 轮重复执行）：

```bash
for round in 1 2 3; do
  for suite in spec decision pipeline e2e; do
    python -m tests.bench --suite "$suite" --repeat 5 \
      --throughput-tasks 500 --throughput-rounds 5 \
      --json --output "/tmp/p61-$suite-r$round.json"
  done
  python tools/bench.py --cli --repeat 10 --json > "/tmp/p61-cli-r$round.json"
done
```

`tools/bench.py` 的 CLI 场景使用 `max(3, repeat // 2)` 个样本，`--repeat 10` 同样得到
5 个冷启动样本，与其它场景一致。

### 10.2 结果

端到端与 CLI（中位数 / p95，毫秒）：

| 场景 | 指标 | P55（`4520b65`） | P61（`4911658`） | 变化 |
| --- | --- | ---: | ---: | ---: |
| launch roles=1 | 中位 / p95 | 1.994 / 2.445 | 2.203 / 2.979 | +10.5% / +21.8% |
| launch roles=8 | 中位 / p95 | 3.591 / 3.705 | 3.923 / 4.264 | +9.2% / +15.1% |
| task-direct | 中位 / p95 | 0.245 / 0.411 | 0.227 / 0.347 | -7.4% / -15.5% |
| task-pm | 中位 / p95 | 0.417 / 0.501 | 0.383 / 0.487 | -8.1% / -2.9% |
| task-throughput | 单任务中位 | 0.324ms（3086/s） | 0.273ms（3667/s） | -15.8%（+18.8%） |
| cli-cold-start | 中位 / p95 | 32.248 / 47.475 | 31.435 / 33.092 | -2.5% / -30.3% |

分层微基准（中位数，毫秒）：

| 场景 | 参数 | P55（`4520b65`） | P61（`4911658`） | 变化 |
| --- | --- | ---: | ---: | ---: |
| spec/load | roles=50 | 8.071 | 7.574 | -6.2% |
| decision/build-messages | 大上下文 4296 字符 | 0.0187 | 0.0181 | -3.2% |
| decision/decide | valid 79 字符 | 0.0017 | 0.0016 | -5.9% |
| pipeline/action-delegate | delegate | 0.0096 | 0.0093 | -3.1% |
| pipeline/action-deliver | deliver | 0.0060 | 0.0058 | -3.3% |
| pipeline/scheduler-call | call | 0.0155 | 0.0153 | -1.3% |
| pipeline/snapshot-publish | warm, 1000 任务 | 0.1441 | 0.1437 | -0.3% |
| pipeline/snapshot-publish | cold, 1000 任务 | 5.024 | 5.019 | -0.1% |

说明：

- `task-throughput` 的 3 轮单任务中位数分别为 0.279 / 0.273 / 0.227ms，均对应 3582～4408
  tasks/s；本轮汇总取 0.273ms，高于 P55 的 3086 tasks/s，但共享容器的轮间抖动仍然明显。
- `launch` 的 p95 在 5 个样本下波动较大；P55 自身的 CLI p95 也曾达到 47.5ms，而本轮为
  33.1ms。因此本轮不以 p95 的百分比变化判断回归，只把它作为分布尾部观察。
- e2e stage 拆分在 3×5 下抖动较大，本轮不单独用 stage 数字下结论；端到端总耗时、任务链路
  与微基准没有显示一致的变慢趋势。

### 10.3 结论与建议

- 启动：1 / 8 角色中位数约 2.20 / 3.92ms，较 P55 高约 0.21～0.33ms（+9%～+10%），
  仍低于 4ms；与 P55 记录的同机负载漂移一致，暂不判定为代码回归。
- 任务链路：`task-direct` 约 0.227ms、`task-pm` 约 0.383ms，较 P55 快 7%～8%；
  `task-throughput` 约 3667 tasks/s，高于 P55 的 3086 tasks/s。
- CLI：冷启动中位数约 31.4ms，较 P55 低 2.5%，与 P54 拆分后的历史水平一致。
- 微基准：spec / decision / pipeline 均与 P55 同一量级或略快；快照热缓存 1000 任务约
  0.144ms、冷缓存约 5.02ms，`scheduler-call` 约 15.3µs，未出现退化。
- 后续回归仍按第 9 节的同机交替基线与阈值门禁执行；本轮 3×5 结果可作为 v1.2.0 发布后的
  观察基线，不应直接与跨机器/跨时段的历史绝对值逐格比较。

## 11. P64 基准刷新：监控工作包后（3×5）

P64 在 P62 / P63 合入后的 `origin/main`（`d9e126d`）上刷新 3×5 基准。本轮改动集中在审批
HTTP 错误语义与测试、`docs/OPS.md` 与文档，没有触碰调度、任务、快照或 CLI 热路径；刷新目的
是把 P61 之后的合并结果固化为同机观察线，并确认没有因合并产生性能回归。

**结论：未发现可复现回归。** 任务链路、CLI 与微基准均与 P61 同一量级；`task-throughput`
约 3626 tasks/s（较 P61 的 3667 tasks/s 低约 1%），属于共享容器轮间抖动范围。

### 11.1 环境与方法

| 项 | 值 |
| --- | --- |
| 机器 | Linux 5.15 x86_64，12th Gen Intel i7-12700，20 逻辑核（共享容器） |
| Python | 3.13.5（CPython，`/home/appen/repos/platoon/.venv`） |
| P61 对照 | `4911658`（第 10 节，v1.2.0 正式发布后） |
| P64 当前 | `d9e126d`（P62 / P63 已合入，工作树含 P64 HTTP 回归用例与文档） |
| 测量时间 | 2026-12-13T23:45–23:49 +0800 |
| 采样 | 3 轮 × 每场景 5 个样本 |
| 汇总 | 每场景先取单轮中位数 / p95，再取 3 轮的中位数 / p95 |
| 进程隔离 | spec / decision / pipeline / e2e / CLI 各自独立进程 |

复现命令：

```bash
for round in 1 2 3; do
  for suite in spec decision pipeline e2e; do
    python -m tests.bench --suite "$suite" --repeat 5 \
      --throughput-tasks 500 --throughput-rounds 5 \
      --json --output "/tmp/p64-$suite-r$round.json"
  done
  python tools/bench.py --cli --repeat 10 --json > "/tmp/p64-cli-r$round.json"
done
```

`tools/bench.py --cli --repeat 10` 取 `max(3, 10 // 2) = 5` 个冷启动样本，与其它场景一致。

### 11.2 端到端与 CLI

| 场景 | 指标 | P61（`4911658`） | P64（`d9e126d`） | 变化 |
| --- | --- | ---: | ---: | ---: |
| launch roles=1 | 中位 / p95 | 2.203 / 2.979 | 1.899 / 2.403 | -13.8% / -19.3% |
| launch roles=8 | 中位 / p95 | 3.923 / 4.264 | 3.441 / 3.663 | -12.3% / -14.1% |
| task-direct | 中位 / p95 | 0.227 / 0.347 | 0.190 / 0.300 | -16.3% / -13.5% |
| task-pm | 中位 / p95 | 0.383 / 0.487 | 0.364 / 0.447 | -4.9% / -8.2% |
| task-throughput | 单任务中位 | 0.273ms（约 3667/s） | 0.276ms（约 3626/s） | +1.0%（-1.1%） |
| cli-cold-start | 中位 / p95 | 31.435 / 33.092 | 30.585 / 31.316 | -2.7% / -5.4% |

阶段拆解（P64 中位数，毫秒）：

| 阶段 | 直接交付 | PM 委派链 |
| --- | ---: | ---: |
| submit → 第一次派发 | 0.122 | 0.217 |
| 委派 → 下级开始处理 | — | 0.080 |
| 下级交付 → PM 开始验收 | — | 0.057 |
| 验收 → PM 回交人类 | — | 0.017 |
| 最后一次动作 → 人类观察到终态 | 0.071 | 0.074 |
| 合计 | 0.193 | 0.445 |

### 11.3 分层微基准

| 场景 | 参数 | P61 | P64 | 变化 |
| --- | --- | ---: | ---: | ---: |
| spec/load | roles=50 | 7.574 | 7.610 | +0.5% |
| decision/build-messages | 大上下文 4296 字符 | 0.0181 | 0.0188 | +3.9% |
| decision/decide | valid 79 字符 | 0.0016 | 0.0016 | 0.0% |
| pipeline/action-delegate | delegate | 0.0093 | 0.0097 | +4.3% |
| pipeline/action-deliver | deliver | 0.0060 | 0.0061 | +1.7% |
| pipeline/scheduler-call | call | 0.0153 | 0.0145 | -5.2% |
| pipeline/snapshot-publish | warm, 1000 任务 | 0.1437 | 0.1469 | +2.2% |
| pipeline/snapshot-publish | cold, 1000 任务 | 5.019 | 5.286 | +5.3% |
| pipeline/recorder-export | 200 条消息 | — | 1.770 | 新增观察 |

### 11.4 结论与建议

- 启动与任务链路较 P61 快 5%～16%，绝对值仍远低于阈值；这不是 P64 的代码收益，主要反映
  共享容器在本次时段的负载漂移，因此不更新绝对性能承诺。
- `task-throughput` 约 3626 tasks/s，与 P61 的 3667 tasks/s 基本持平；3 轮单任务中位数
  0.276ms，未出现数量级变化。
- 微基准全部落在 P61 的 ±6% 内，`scheduler-call` 与快照冷缓存的小幅变化属于噪声。
- 后续仍按第 9 节的同机比例门禁与 `tests/bench/test_bench_thresholds.py` 的数量级阈值执行。
  本轮数字作为 P64 的观察基线，跨机器/跨时段只比较数量级。

## 12. P64 并行基准复跑：`p64-par-bench`（3×5）

P64 并行线在 P65 / P66 合入后的 `origin/main`（`46817c9`）上独立复跑 3×5 基准，用来交叉
验证第 11 节监控工作包的刷新结果。本轮不修改调度、任务、快照或 CLI 热路径，只新增测量与
文档；分支为 `p64-par-bench`，测量环境与第 11 节是同一台共享容器。

**结论：未发现可复现回归。** 启动、任务链路、分层微基准与 CLI 均与第 11 节同一量级或
略快；`task-throughput` 约 4612 tasks/s、CLI 冷启动约 28.9ms。分项普遍偏快主要反映测量
时段的机器负载差异，不作为代码收益，也不更新绝对性能承诺。

### 12.1 环境与方法

| 项 | 值 |
| --- | --- |
| 机器 | Linux 5.15 x86_64，12th Gen Intel i7-12700，20 逻辑核（共享容器） |
| Python | 3.13.5（CPython，`/home/appen/repos/platoon/.venv`） |
| 对照 | 第 11 节 P64（`d9e126d`，P62 / P63 + 监控工作包） |
| 当前 | `46817c9`（P65 / P66 已合入） |
| 分支 | `p64-par-bench` |
| 测量时间 | 2026-12-14T01:59 +0800 |
| 采样 | 3 轮 × 每场景 5 个样本 |
| 汇总 | 每场景先取单轮中位数 / p95，再取 3 轮的中位数 / p95 |
| 预热 | 每个套件与 CLI 先跑 1 轮不计入样本；进程隔离方式与第 10 / 11 节一致 |

复现命令：

```bash
export PYTHONPATH="$PWD/src"
for round in 1 2 3; do
  for suite in spec decision pipeline e2e; do
    python -m tests.bench --suite "$suite" --repeat 5 \
      --throughput-tasks 500 --throughput-rounds 5 \
      --json --output "/tmp/p64-par-$suite-r$round.json"
  done
  python tools/bench.py --cli --repeat 10 --json > "/tmp/p64-par-cli-r$round.json"
done
```

`tools/bench.py --cli --repeat 10` 取 `max(3, 10 // 2) = 5` 个冷启动样本；每个样本都是新的
`python -m platoon --version` 子进程，包含解释器启动与模块导入。原始 JSON 保存在
`/tmp/opencode/platoon-p64/`，不随仓库提交。

### 12.2 端到端与 CLI

| 场景 | 指标 | 第 11 节 P64（`d9e126d`） | 并行线 P64（`46817c9`） | 变化 |
| --- | --- | ---: | ---: | ---: |
| launch roles=1 | 中位 / p95 | 1.899 / 2.403 | 1.876 / 2.138 | -1.2% / -11.0% |
| launch roles=8 | 中位 / p95 | 3.441 / 3.663 | 3.202 / 3.416 | -6.9% / -6.8% |
| task-direct | 中位 / p95 | 0.190 / 0.300 | 0.174 / 0.269 | -8.4% / -10.3% |
| task-pm | 中位 / p95 | 0.364 / 0.447 | 0.431 / 0.445 | +18.5% / -0.5% |
| task-throughput | 单任务中位 | 0.276ms（约 3626/s） | 0.217ms（约 4612/s） | -21.5%（+27.2%） |
| cli-cold-start | 中位 / p95 | 30.585 / 31.316 | 28.908 / 30.282 | -5.5% / -3.3% |

阶段拆解（中位数，毫秒）：

| 阶段 | §11 直接交付 | 并行线直接交付 | §11 PM 委派链 | 并行线 PM 委派链 |
| --- | ---: | ---: | ---: | ---: |
| submit → 第一次派发 | 0.122 | 0.213 | 0.217 | 0.097 |
| 委派 → 下级开始处理 | — | — | 0.080 | 0.064 |
| 下级交付 → PM 开始验收 | — | — | 0.057 | 0.051 |
| 验收 → PM 回交人类 | — | — | 0.017 | 0.015 |
| 最后一次动作 → 人类观察到终态 | 0.071 | 0.075 | 0.074 | 0.065 |
| 合计 | 0.193 | 0.288 | 0.445 | 0.291 |

`task-pm` 与阶段拆解在 3 轮之间的抖动较大：本轮 `task-pm` 的单轮中位数为
0.436 / 0.432 / 0.303ms，PM 阶段合计为 0.291 / 0.435 / 0.286ms。表中 +18.5% 来自
“3 轮中位数的中位数”落点，p95 实际与第 11 节持平（-0.5%），因此不单独用 PM 链的
中位数百分比判断回归。

### 12.3 分层微基准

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

本轮完整覆盖 spec / decision / pipeline / e2e / CLI 的分层场景；上表只列与第 11 节可直接
对比的代表项，其余场景记录在原始 JSON 中。

### 12.4 结论与建议

- 启动：1 / 8 角色中位数约 1.88 / 3.20ms，较第 11 节低 1%～7%，绝对值仍远低于 4ms。
- 任务链路：`task-direct` 约 0.174ms，较第 11 节低 8.4%；`task-pm` 的 p95 持平，中位数
  的 +18.5% 与 3 轮抖动重叠，不判定为可复现回归。
- 吞吐：`task-throughput` 约 4612 tasks/s（单任务 0.217ms），高于第 11 节的 3626 tasks/s；
  同一时段所有微基准也偏快 0%～11%，因此把差异归因于共享容器负载漂移，而非 P65 / P66
  的代码收益。
- CLI：冷启动中位数约 28.9ms、p95 约 30.3ms，较第 11 节低 3%～6%，与历史同机水平一致。
- 微基准：全部落在第 11 节的 0%～-11% 区间，没有出现变慢；`scheduler-call` 与快照缓存
  的小幅变化属于噪声。
- 后续回归仍按第 9 节的同机交替基线与 `tests/bench/test_bench_thresholds.py` 的数量级
  阈值执行。本轮数字只作为 P64 并行线的同机观察记录，不升级为目标机或跨机器承诺。

## 13. P69 API 套件基准复跑：关键端点 p50 / p95（3×5 + 同负载 A/B）

P69 在 P64 并行线基准（第 12 节，`46817c9`）之后的最新 `origin/main`（`1f765b3`）上，
对由 `platoon.api` 驱动的端到端 API 套件（`python -m tests.bench --suite e2e`）与 CLI
冷启动做 3 轮 × 每场景 5 样本复跑，并用 spec / decision / pipeline 分层微基准做对照。
本轮不修改调度、任务、快照、录制或 CLI 热路径，目标是把 P64 之后的合并结果固化为新的
同机观察线，并筛查相对第 12 节超过 10% 的回归。

**结论：未发现可复现的代码回归，不需要修复。** 测量窗口内宿主机被其它并行任务占满
（load average 约 60–80，20 个逻辑核持续 80% 以上用户态 CPU，另有实时优先级基准进程），
3×5 中多数关键路径比第 12 节高 1.3–2.9 倍，个别微基准（如 `recorder-export`）高约 5 倍，
不能直接当作代码退化。为把环境与代码分开，本轮额外
做了 5 对交替的同负载 A/B（同一台机器、同一时段，分别运行第 12 节提交 `46817c9` 与当前
`1f765b3`）：API / CLI 关键路径的“当前 / 第 12 节”p50 比值为 0.68–0.94，p95 比值为
0.76–1.02；全部低于 1.10 的回归线，即当前代码在同等负载下与上轮持平或更快。

### 13.1 环境与方法

| 项 | 值 |
| --- | --- |
| 机器 | Linux 5.15 x86_64，12th Gen Intel i7-12700，20 逻辑核（共享容器） |
| Python | 3.13.5（CPython，`/home/appen/repos/platoon/.venv`） |
| 对照 | 第 12 节 P64 并行线（`46817c9`） |
| 当前 | `1f765b3`（P64 监控、P67 远程审批与文档迭代已合入）；合入前 rebase 到 `72bfc77`，该提交只改平台看板文档与契约测试，不含 `src/` 变更 |
| 分支 / 工作树 | `p69-perf-bench`（独立 worktree，避免与其它节点共用工作区） |
| 测量时间 | 2026-12-14T04:09:58 +0800（3×5）；同负载 A/B 紧随其后 |
| 采样 | 3 轮 × 每场景 5 个样本 |
| 汇总 | 每场景先取单轮中位数 / p95，再取 3 轮的中位数 / p95 |
| 宿主机负载 | load average 约 60–80；`top` 显示约 80% user / 17% sys / 1% idle |
| 进程隔离 | spec / decision / pipeline / e2e / CLI 各自独立进程 |

3×5 复现命令：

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

同负载 A/B 复现命令（两个工作树分别在 `46817c9` 与 `1f765b3`）：

```bash
for pair in 1 2 3 4 5; do
  # 交替顺序，避免总让一侧先跑
  (cd ../platoon-p69-baseline && PYTHONPATH="$PWD/src" python -m tests.bench --suite e2e --repeat 5 \
     --throughput-tasks 500 --throughput-rounds 5 --json --output "/tmp/ab-base-e2e-$pair.json")
  (cd . && PYTHONPATH="$PWD/src" python -m tests.bench --suite e2e --repeat 5 \
     --throughput-tasks 500 --throughput-rounds 5 --json --output "/tmp/ab-cur-e2e-$pair.json")
done
```

A/B 只使用 `e2e` 与 CLI 作为回归判定；spec / decision / pipeline 做 3 对辅助观察。两个工作树
使用同一份 `.venv`、同一组参数和交替顺序，因此比值受宿主机负载漂移的影响小于分开两轮测量。

### 13.2 3×5 绝对观测（高负载窗口）

端到端与 CLI（中位数 / p95，毫秒）：

| 场景 | 第 12 节 P64（`46817c9`） | P69（`1f765b3`） | 变化 |
| --- | ---: | ---: | ---: |
| launch roles=1 | 1.876 / 2.138 | 5.361 / 5.482 | +185.7% / +156.4% |
| launch roles=8 | 3.202 / 3.416 | 6.979 / 15.533 | +118.0% / +354.7% |
| task-direct | 0.174 / 0.269 | 0.371 / 0.615 | +113.2% / +128.6% |
| task-pm | 0.431 / 0.445 | 0.374 / 0.527 | -13.2% / +18.5% |
| task-throughput | 0.217ms（约 4612/s） | 0.438ms（约 2283/s） | +101.8%（-50.5%） |
| cli-cold-start | 28.908 / 30.282 | 39.018 / 50.358 | +35.0% / +66.3% |

分层微基准（中位数，毫秒）：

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

上表的绝对数字包含明显的宿主机争用：同一轮内 `launch` 的 3 轮中位数分别为
3.655 / 15.651 / 5.361ms，CLI 为 97.134 / 39.018 / 38.966ms，微基准在某一轮整体放慢
2–4 倍。它们只用于保留原始观测，不作为“代码回归 >10%”的判定依据；判定见 13.3。

### 13.3 同负载配对 A/B（回归判定）

5 对交替测量。表中 p50 / p95 分别为 5 对测量结果的非加权中位数，比值 = 当前 `1f765b3` /
对照 `46817c9`。单对之间的比值受瞬时负载尖峰影响很大（例如 `launch roles=1` 的 p50 单对比值
为 0.26–0.97），因此以 5 对中位数作为判定口径：

| 场景 | 对照 p50（ms） | 当前 p50（ms） | p50 比值 | 对照 p95（ms） | 当前 p95（ms） | p95 比值 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| launch roles=1 | 2.449 | 2.078 | 0.848 | 2.803 | 2.613 | 0.932 |
| launch roles=8 | 4.493 | 3.672 | 0.817 | 4.696 | 4.070 | 0.867 |
| task-direct | 0.274 | 0.187 | 0.683 | 0.423 | 0.320 | 0.756 |
| task-pm | 0.368 | 0.334 | 0.908 | 0.420 | 0.428 | 1.018 |
| task-throughput | 0.357（约 2799/s） | 0.336（约 2974/s） | 0.941 | 0.531 | 0.486 | 0.915 |
| cli-cold-start | 40.868 | 35.438 | 0.867 | 54.244 | 53.775 | 0.991 |

6 个 API / CLI 关键路径的 p50 比值为 0.68–0.94，p95 比值为 0.76–1.02；p95 唯一超过 1.0 的
`task-pm` 为 +1.8%，远低于 10% 的判定线，且同场景 p50 为 0.908，属于负载噪声而不是退化。
A/B 的绝对值同样受负载影响（例如 CLI 两侧都在 35–41ms，而第 12 节为 28.9ms），因此只比较
5 对内的相对比值，不与第 12 节的绝对值逐格相减。

3 对分层微基准的 A/B 单对比值大多跨过 1.0，且区间很宽：`action-deliver` 0.83–1.96、
`snapshot-publish(warm)` 0.95–1.84、`recorder-export` 0.53–2.25、`scheduler-call`
0.85–1.99；`spec/load roles=50` 追加 5 对复测的比值中位数为 0.78、范围 0.67–1.16。该负载下
微基准的单次抖动足以覆盖 10% 的判定线，不能用单轮数字下结论。

### 13.4 回归筛查与结论

- 代码面：`git diff 46817c9..1f765b3 -- src/platoon` 只涉及 `cli.py`、`cli_commands.py`、
  `cli_parser.py`、`httpapi.py`、`org.py`（新增 `Org.metrics()`）与 `remote.py`；调度器、
  任务状态机、快照、录制、spec 与决策链路均未改动。微基准的波动没有对应的源码变化。
- API 套件：启动、直接交付、PM 委派链、顺序吞吐与 CLI 冷启动的 5 对 A/B 中位比值 p50 为
  0.68–0.94、p95 为 0.76–1.02，均低于 1.10，未发现可复现回归；`task-direct` 与 `launch`
  在当前负载下反而更快，`task-pm` 的 p95 +1.8% 属于单对尖峰带出的噪声。
- CLI：`--version` 冷启动 p50 / p95 比值为 0.867 / 0.991，P67 新增的远程审批命令没有把
  顶层导入成本带回 `--version` 路径。
- 修复结论：**没有需要在本分支修复的性能回归。** 本轮不修改产品代码，只更新基准与文档。
- 后续建议：绝对基线仍应在空闲窗口或固定 runner 上复测；在有并行负载时，优先使用本节
  的同负载 A/B 或第 9 节的 `tools/bench_gate.py`，不要跨时段直接比较绝对毫秒数。

## 14. P70 API 套件基准复跑：P69 重构合入后的 p50 / p95（3×5 + 双基线 A/B）

P70 在 P69 基准（第 13 节，`1f765b3`）合入后的最新 `origin/main`（`e59a77f`）上重跑同一套
`platoon.api` 端到端基准与 CLI 冷启动，用于确认 P69 的三组测试基础设施 / 内部工具重构
（`_io.py`、`_jsonio.py`、`compare.py`、`httpapi.py`、`membership.py`、`org.py`、
`recorder.py`、`replay.py`）没有把启动、任务与 CLI 冷启动拖慢。

**结论：相对第 13 节的同负载 A/B 全部持平（p50 比值 0.99–1.05）；相对第 12 节 5 对
e2e A/B 为 0.97–1.01、12 对 CLI A/B 为 1.064，均低于 1.10 的回归线，不需要修复。**

### 14.1 环境与方法

| 项 | 值 |
| --- | --- |
| 机器 | Linux 5.15 x86_64，12th Gen Intel i7-12700，20 逻辑核（共享容器） |
| Python | 3.13.5（CPython，`/home/appen/repos/platoon/.venv`） |
| 对照 1 | 第 13 节 P69（`1f765b3`），用于判断本轮 `src/` 重构是否引入回归 |
| 对照 2 | 第 12 节 P64 并行线（`46817c9`），用于保持与上一轮相同的跨版本口径 |
| 当前 | `e59a77f`（P69 基准、P69 三组重构与平台看板已合入） |
| 分支 / 工作树 | `p70-perf`（独立 worktree，不占用共享主仓库） |
| 测量时间 | 2026-12-14（3×5 与同负载 A/B 在同一时段连续完成） |
| 采样 | 3 轮 × 每场景 5 个样本；每轮前先跑一次完整预热不计入样本 |
| 汇总 | 每场景先取单轮中位数 / p95，再取 3 轮的中位数 / p95 |
| 宿主机负载 | 3×5 窗口 load average 6–9；A/B 窗口 5–13（`/proc/loadavg` 1 分钟值） |
| 进程隔离 | spec / decision / pipeline / e2e / CLI 各自独立进程 |

3×5 复现命令（预热一轮后跑 3 轮）：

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

同负载 A/B 复现命令（两个工作树分别为 `46817c9` 与当前分支，交替顺序）：

```bash
for pair in 1 2 3 4 5; do
  # 交替顺序，避免总让一侧先跑
  (cd ../platoon-p69-baseline && PYTHONPATH="$PWD/src" python -m tests.bench --suite e2e \
     --repeat 5 --throughput-tasks 500 --throughput-rounds 5 --json --output "/tmp/ab12-base-e2e-$pair.json")
  (cd . && PYTHONPATH="$PWD/src" python -m tests.bench --suite e2e \
     --repeat 5 --throughput-tasks 500 --throughput-rounds 5 --json --output "/tmp/ab12-cur-e2e-$pair.json")
done
for pair in $(seq 1 12); do
  (cd ../platoon-p69-baseline && PYTHONPATH="$PWD/src" python tools/bench.py --cli --repeat 10 --json > "/tmp/ab12-base-cli-$pair.json")
  (cd . && PYTHONPATH="$PWD/src" python tools/bench.py --cli --repeat 10 --json > "/tmp/ab12-cur-cli-$pair.json")
done
```

`tools/bench.py --cli --repeat 10` 取 `max(3, 10 // 2) = 5` 个冷启动样本；每个样本都是新的
`python -m platoon --version` 子进程，包含解释器启动与模块导入。原始 JSON 保存在
`/tmp/opencode/p70-perf/`，不随仓库提交。

### 14.2 3×5 绝对观测

端到端与 CLI（中位数 / p95，毫秒）：

| 场景 | 第 12 节 P64（`46817c9`） | 第 13 节 P69（`1f765b3`） | P70（`e59a77f`） | 相对第 13 节 |
| --- | ---: | ---: | ---: | ---: |
| launch roles=1 | 1.876 / 2.138 | 5.361 / 5.482 | 2.199 / 2.601 | -59.0% / -52.5% |
| launch roles=8 | 3.202 / 3.416 | 6.979 / 15.533 | 3.736 / 3.937 | -46.5% / -74.7% |
| task-direct | 0.174 / 0.269 | 0.371 / 0.615 | 0.221 / 0.328 | -40.6% / -46.7% |
| task-pm | 0.431 / 0.445 | 0.374 / 0.527 | 0.335 / 0.420 | -10.3% / -20.3% |
| task-throughput | 0.217ms（约 4612/s） | 0.438ms（约 2283/s） | 0.238ms（约 4195/s） | -45.6%（+83.7%） |
| cli-cold-start | 28.908 / 30.282 | 39.018 / 50.358 | 33.732 / 33.968 | -13.5% / -32.5% |

分层微基准（中位数，毫秒）：

| 场景 | 参数 | 第 12 节 | 第 13 节 | P70 | 相对第 13 节 |
| --- | --- | ---: | ---: | ---: | ---: |
| spec/load | roles=1 | 0.8089 | 1.4883 | 0.8430 | -43.4% |
| spec/load | roles=8 | 1.7141 | 2.4530 | 1.8394 | -25.0% |
| spec/load | roles=50 | 7.1047 | 8.4913 | 7.6798 | -9.6% |
| decision/build-messages | 大上下文 4296 字符 | 0.0183 | 0.0202 | 0.0194 | -4.0% |
| decision/decide | valid 79 字符 | 0.0016 | 0.0017 | 0.0017 | 0.0% |
| pipeline/action-delegate | delegate | 0.0090 | 0.0097 | 0.0097 | 0.0% |
| pipeline/action-deliver | deliver | 0.0056 | 0.0059 | 0.0061 | +3.4% |
| pipeline/scheduler-call | call | 0.0144 | 0.0183 | 0.0176 | -3.8% |
| pipeline/snapshot-publish | warm, 1000 任务 | 0.1310 | 0.2339 | 0.1474 | -37.0% |
| pipeline/snapshot-publish | cold, 1000 任务 | 4.7196 | 9.2856 | 5.2004 | -44.0% |
| pipeline/recorder-export | 200 条消息 | 1.5784 | 8.3383 | 1.9324 | -76.8% |

绝对数字相对第 12 节普遍高 8–27%、相对第 13 节普遍低 10–75%，两者都主要由测量窗口的
宿主机负载决定（第 12 节在接近空闲的窗口测得，第 13 节在 load 60–80 的窗口测得，本轮
介于两者之间）。因此 14.2 只保留原始观测，回归判定见 14.3 / 14.4。

单轮离散度（p50，毫秒）：

| 场景 | 第 1 轮 | 第 2 轮 | 第 3 轮 |
| --- | ---: | ---: | ---: |
| launch roles=1 | 2.199 | 2.265 | 2.128 |
| launch roles=8 | 6.311 | 3.736 | 3.454 |
| task-direct | 0.342 | 0.221 | 0.185 |
| task-pm | 0.384 | 0.335 | 0.320 |
| task-throughput | 0.294 | 0.238 | 0.238 |
| cli-cold-start | 34.786 | 31.280 | 33.732 |

第 1 轮仍有残余负载（`launch roles=8` 6.311ms），第 2 / 3 轮趋于稳定。

### 14.3 同负载 A/B：当前 vs 第 13 节（`1f765b3`）

5 对交替测量，p50 / p95 为 5 对的非加权中位数，比值 = 当前 / 对照：

| 场景 | 对照 p50 | 当前 p50 | p50 比值 | 对照 p95 | 当前 p95 | p95 比值 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| launch roles=1 | 1.962 | 2.051 | 1.045 | 2.261 | 2.337 | 1.034 |
| launch roles=8 | 3.376 | 3.400 | 1.007 | 3.648 | 3.685 | 1.010 |
| task-direct | 0.188 | 0.191 | 1.015 | 0.313 | 0.304 | 0.973 |
| task-pm | 0.326 | 0.336 | 1.033 | 0.401 | 0.396 | 0.989 |
| task-throughput | 0.229（约 4367/s） | 0.231（约 4329/s） | 1.011 | 0.248 | 0.304 | 1.224 |
| cli-cold-start | 33.066 | 32.804 | 0.992 | 33.246 | 33.993 | 1.022 |

p50 比值为 0.99–1.05，p95 比值为 0.97–1.22。唯一超过 1.10 的是 `task-throughput` 的 p95
（1.224，0.248ms → 0.304ms，绝对差 0.056ms），同场景 p50 为 1.011、12 对 CLI A/B 与
e2e 其它路径均持平；对照侧 5 对 p95 单值为 0.233–0.321ms、当前侧为 0.237–0.412ms，属于亚毫秒场景的抖动，
不作为代码回归。

### 14.4 同负载 A/B：当前 vs 第 12 节（`46817c9`）

沿用第 13 节的跨版本口径，直接与第 12 节提交同负载交替测量：

| 场景 | 对照 p50 | 当前 p50 | p50 比值 | 对照 p95 | 当前 p95 | p95 比值 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| launch roles=1 | 1.918 | 1.945 | 1.014 | 2.270 | 2.364 | 1.041 |
| launch roles=8 | 3.339 | 3.345 | 1.002 | 3.646 | 3.571 | 0.980 |
| task-direct | 0.188 | 0.181 | 0.966 | 0.310 | 0.283 | 0.913 |
| task-pm | 0.331 | 0.323 | 0.977 | 0.412 | 0.371 | 0.902 |
| task-throughput | 0.226 | 0.226 | 1.002 | 0.240 | 0.234 | 0.975 |
| cli-cold-start（12 对） | 29.983 | 31.899 | 1.064 | 30.777 | 32.567 | 1.058 |

e2e 关键路径 5 对中位比值为 0.97–1.01，与第 13 节 A/B 的结论一致：P65–P69 的改动
没有改变启动、任务链与吞吐的每步开销。

CLI 冷启动是本轮唯一稳定为正的项：12 对 p50 单对比值为 1.037–1.095，中位数 1.064。
把区间拆开可以看到这 6% 全部来自第 12 节到第 13 节之间的 CLI 变更（P65–P67 的
`approvals` / `takeover` 路由与提示表），14.3 中“当前 vs `1f765b3`”的 CLI 比值是 0.992，
即本轮 `src/` 重构没有额外增加冷启动成本。`python -X importtime -m platoon --version`
显示冷启动仍以解释器启动与 `argparse` / `dataclasses` / `re` 等标准库导入为主，
`platoon.cli_commands` 的累计导入约 20ms（含 `platoon.errors` 与 `platoon.error_hints`）。
6.4% 低于 10% 的回归线，本轮不做产品代码优化；如需继续压缩，应作为独立优化项处理。

### 14.5 回归筛查与结论

- 代码面：`git diff 1f765b3..e59a77f -- src/platoon` 只涉及 `_io.py`（新增）、
  `_jsonio.py`（新增）、`compare.py`、`httpapi.py`、`membership.py`、`org.py`、
  `recorder.py`、`replay.py`，全部是重复代码抽取与 `Org` 入口状态校验，没有改调度器、
  任务状态机、快照、spec 与决策链路。
- API 套件：启动、直接交付、PM 委派链、顺序吞吐在 14.3 / 14.4 两组 A/B 中的 p50 比值
  分别为 0.99–1.05 与 0.97–1.01，均低于 1.10；没有需要修复的性能回归。
- CLI：相对第 13 节 0.992、相对第 12 节 1.064，均低于 1.10 的回归线。第 12 节以来的
  6% 增量集中在 P65–P67 新增的远程审批与提示表，不在本轮重构范围内。
- 环境注记：本轮 3×5 与 A/B 的绝对毫秒数仍受共享容器负载影响，跨节对比只作为趋势参考；
  判定以同负载配对 A/B 为准（另见第 9 节 `tools/bench_gate.py`）。

## 15. P71 小规模并发/异常边界压测（`p71-load-iter`）

P71 在最新 `origin/main`（`d7618fa`）上新增一组并发与异常注入边界用例，并跑一轮小规模
压测，确认新增保护没有改变启动、任务与并发吞吐的数量级。本文只记录同一台机器上的单轮
小样本观测，样本量小于第 10–14 节的 3×5 矩阵，不作为跨机器或跨版本的绝对承诺。

### 15.1 环境与方法

| 项 | 值 |
| --- | --- |
| 机器 | Linux 5.15 x86_64，12th Gen Intel i7-12700，20 逻辑核（共享容器） |
| Python | 3.13.5（CPython，`/home/appen/repos/platoon/.venv`） |
| 基线 | `origin/main@d7618fa`（P75 与主线回归修复已合入） |
| 分支 / 工作树 | `p71-load-iter`（独立 worktree，不占用共享主仓库） |
| 测量时间 | 2026-12-14 07:23 +0800 |
| 宿主机负载 | 启动时 `/proc/loadavg` 1 分钟值 9.37（随后约 5.8） |
| 启动/任务采样 | `tools/bench.py` 每个场景 10 个样本；CLI 冷启动 5 个样本 |
| 并发会话 | 8 个独立组织 × 3 轮，共 24 条单轮任务 |
| API 小样本 | `python -m tests.bench` 每场景 5 个样本；吞吐 100 条 × 3 轮 |
| 进程隔离 | `tools/bench.py` 与 `python -m tests.bench` 各自独立进程 |

复现命令：

```bash
export PYTHONPATH="$PWD/src"
python tools/bench.py --repeat 10 --agents 1 3 --tasks --cli \
  --throughput --sessions 8 --rounds 3 --json > /tmp/opencode/p71-bench.json
python -m tests.bench --suite all --repeat 5 --roles 1 8 \
  --launch-roles 1 3 --snapshot-sizes 10 100 \
  --throughput-tasks 100 --throughput-rounds 3 --json \
  > /tmp/opencode/p71-api-bench.json
```

原始 JSON 保存在 `/tmp/opencode/`，不随仓库提交。

### 15.2 `tools/bench.py` 单轮观测

| 场景 | 样本 | 中位数 / p95（ms） | 备注 |
| --- | ---: | ---: | --- |
| launch roles=1 | 10 | 0.514 / 0.998 | min 0.487，max 0.998 |
| launch roles=3 | 10 | 0.746 / 1.146 | min 0.679，max 1.146 |
| task-direct-deliver | 10 | 0.222 / 0.411 | 人类直接下发，交付即成功 |
| task-pm-acceptance | 10 | 0.370 / 0.468 | 人类 → PM → 验收 → 交回人类 |
| cli-cold-start | 5 | 35.707 / 38.589 | 新解释器子进程，含模块导入 |
| session-concurrent | 3 轮 × 8 会话 | 2.621 / 2.802 | 24 条任务，2992.71 tasks/s |

`session-concurrent` 的中位数是“8 个组织同时完成各自一条任务”的轮次墙钟时间，
不是单条任务延迟；吞吐按 24 条任务 / 总轮次时间计算。

### 15.3 API 套件小样本

| 套件 / 场景 | 参数 | 中位数 / p95（ms） |
| --- | --- | ---: |
| spec/load | roles=1 | 0.8856 / 1.0076 |
| spec/load | roles=8 | 2.0848 / 2.5564 |
| decision/build-messages | 大上下文 4296 字符 | 0.0196 / 0.0212 |
| decision/decide | valid 79 字符 | 0.0017 / 0.0018 |
| pipeline/action-delegate | delegate | 0.0107 / 0.0132 |
| pipeline/action-deliver | deliver | 0.0096 / 0.0132 |
| pipeline/scheduler-call | call | 0.0141 / 0.0170 |
| pipeline/snapshot-publish | 100 任务，cold | 0.5203 / 1.3951 |
| pipeline/snapshot-publish | 100 任务，warm | 0.0381 / 0.0422 |
| pipeline/recorder-export | 200 条消息 | 1.9614 / 18.6323 |
| e2e/launch | roles=1 | 2.3833 / 9.2960 |
| e2e/launch | roles=3 | 2.2848 / 2.7489 |
| e2e/task-direct | human → w1 | 0.2084 / 0.5130 |
| e2e/task-pm | human → pm → w1 → pm | 0.5247 / 0.6269 |
| e2e/task-throughput | 100 条 × 3 轮 | 0.2132 / 0.2142（4859.92 tasks/s） |

两处长尾需要按原始样本理解：`e2e/launch roles=1` 的 p95 由单个 11.02ms 样本抬高，
其余 4 个样本为 2.19–2.40ms；`pipeline/recorder-export` 的 5 个样本为 1.80、1.95、1.96、
10.33、20.71ms，中位数 1.96ms，长尾来自共享容器的调度抖动而不是稳定的每步成本。
`snapshot-publish cold 100` 同样有一个 1.612ms 样本，其余为 0.49–0.53ms。

### 15.4 新增并发/异常边界用例

本轮新增 9 条边界用例：`tests/unit/test_load_boundaries.py` 8 条，
`tests/cli/test_http_api.py` 1 条并发 HTTP 用例。

| 关注点 | 用例 |
| --- | --- |
| 限流并发窗口 | 16 个并发请求争 5 个配额，恰好 5 个成功、11 个 `rate_limited` |
| 限流窗口边界 | 恰好落在 cutoff 上的记录被淘汰，窗口内记录仍会拒绝 |
| 原子落盘并发 | 8 个写入者各自替换同一目标，读者只能看到完整 JSON |
| 原子落盘异常 | 序列化失败时旧快照保持完整，不留下临时文件 |
| 调度事件异常 | 单个事件崩溃被记录，后续事件与命令继续处理 |
| 异常处理器崩溃 | 嵌套崩溃停止调度线程并通过 `error` 暴露 |
| 停止后命令 | 停止后拒绝新命令，重复停止幂等 |
| 邀请并发接受 | 8 个注册表并发接受同一 token，只加入一次成员 |
| HTTP 并发限流 | 8 个并发 POST 只有一个 202，其余稳定返回 429 |

`tests/unit/test_load_boundaries.py` 连续复跑 5 轮均为 `8 passed`；新增 HTTP 用例与全量
套件一起通过。

### 15.5 观察与结论

- 本轮只新增测试与文档，没有修改 `src/` 产品代码；绝对数字与第 14 节处于同一数量级：
  `task-direct` 0.222ms（第 14 节 0.221ms）、`task-pm` 0.370ms（0.335ms），
  8 会话吞吐 2992.71 tasks/s（第 14 节 50 会话为约 4195 tasks/s，规模更小，符合预期）。
- 启动与导出路径的 p95 在本轮共享容器负载下有明显长尾，中位数保持稳定；本节不做跨节
  回归判定，回归门禁仍以第 9 节的同负载基准与第 14 节的配对 A/B 为准。
- 全量测试 `770 passed, 4 skipped`；新增 9 条边界用例全部通过。

## 16. P76 API 套件基准复跑：P70 / P71 合入后的 p50 / p95（3×5 + 同负载 A/B）

P76 在最新 `origin/main`（`c906eb6`，P70 告警、P75 成员拆分、P70-alerts 与 P71 边界用例
均已合入）上重跑第 14 节的 API 套件矩阵与 CLI 冷启动，确认这些改动没有把启动、任务链、
吞吐或冷启动拖慢。判定口径与第 13 / 14 节一致：跨时段绝对值只作趋势，回归判定以同负载
交替 A/B 为准，比值超过 1.10 才视为需要修复的代码回归。

**结论：相对第 14 节 `e59a77f` 的 5 对 e2e A/B，p50 比值 0.97–1.05、p95 比值 0.94–1.05；
12 对 CLI 冷启动 A/B 为 0.997 / 0.988。全部低于 1.10，未发现需要修复的性能回归，本轮
不修改热路径产品代码。**

### 16.1 环境与方法

| 项 | 值 |
| --- | --- |
| 机器 | Linux 5.15 x86_64，12th Gen Intel i7-12700，20 逻辑核（共享容器） |
| Python | 3.13.5（CPython，`/home/appen/repos/platoon/.venv`） |
| 当前 | `c906eb6`（P70 告警、P75 成员拆分、P71 边界用例已合入），另清理一个重复渲染模块 |
| 对照 | 第 14 节 P70（`e59a77f`），独立 worktree |
| 分支 / 工作树 | `p76-perf`（独立 worktree，不占用共享主仓库） |
| 测量时间 | 2026-12-14 07:30–07:41 +0800 |
| 采样 | 3 轮 × 每场景 5 个样本；每轮前先跑一次完整预热不计入样本 |
| 汇总 | 每场景先取单轮中位数 / p95，再取 3 轮的中位数 / p95 |
| 宿主机负载 | 3×5 窗口约 2–7；A/B 主窗口约 2–9（`/proc/loadavg` 1 分钟值） |
| 进程隔离 | spec / decision / pipeline / e2e / CLI 各自独立进程 |

3×5 复现命令（预热一轮后跑 3 轮）：

```bash
export PYTHONPATH="$PWD/src"
for suite in spec decision pipeline e2e; do
  python -m tests.bench --suite "$suite" --repeat 5 \
    --throughput-tasks 500 --throughput-rounds 5 \
    --json --output "/tmp/p76-warmup-$suite.json"
done
python tools/bench.py --cli --repeat 10 --json > /tmp/p76-warmup-cli.json
for round in 1 2 3; do
  for suite in spec decision pipeline e2e; do
    python -m tests.bench --suite "$suite" --repeat 5 \
      --throughput-tasks 500 --throughput-rounds 5 \
      --json --output "/tmp/p76-$suite-r$round.json"
  done
  python tools/bench.py --cli --repeat 10 --json > "/tmp/p76-cli-r$round.json"
done
```

同负载 A/B 复现命令（对照组为 `e59a77f` 的独立 worktree，奇数对先跑对照、偶数对先跑当前）：

```bash
for pair in 1 2 3 4 5; do
  # 交替顺序，避免总让一侧先跑
  (cd ../platoon-e59-base && PYTHONPATH="$PWD/src" python -m tests.bench --suite e2e \
     --repeat 5 --throughput-tasks 500 --throughput-rounds 5 --json --output "/tmp/base-e2e-$pair.json")
  (cd . && PYTHONPATH="$PWD/src" python -m tests.bench --suite e2e \
     --repeat 5 --throughput-tasks 500 --throughput-rounds 5 --json --output "/tmp/cur-e2e-$pair.json")
done
for pair in $(seq 1 12); do
  (cd ../platoon-e59-base && PYTHONPATH="$PWD/src" python tools/bench.py --cli --repeat 10 --json > "/tmp/base-cli-$pair.json")
  (cd . && PYTHONPATH="$PWD/src" python tools/bench.py --cli --repeat 10 --json > "/tmp/cur-cli-$pair.json")
done
```

`tools/bench.py --cli --repeat 10` 仍取 5 个冷启动样本；每个样本都是新的
`python -m platoon --version` 子进程，包含解释器启动与模块导入。原始 JSON 保存在
`/tmp/opencode/p76-perf/`，不随仓库提交。A/B 主窗口之后又跑过一次复核，但宿主机
load average 升到 16 以上，单对比值出现 0.15–15 的极端离散，已整体丢弃，不参与判定。

### 16.2 3×5 绝对观测

端到端与 CLI（中位数 / p95，毫秒）：

| 场景 | 第 14 节 P70（`e59a77f`） | P76（`c906eb6`） | 相对第 14 节 |
| --- | ---: | ---: | ---: |
| launch roles=1 | 2.199 / 2.601 | 1.973 / 2.337 | -10.3% / -10.1% |
| launch roles=8 | 3.736 / 3.937 | 3.418 / 3.672 | -8.5% / -6.7% |
| task-direct | 0.221 / 0.328 | 0.189 / 0.304 | -14.5% / -7.3% |
| task-pm | 0.335 / 0.420 | 0.351 / 0.432 | +4.8% / +2.9% |
| task-throughput | 0.238ms（约 4195/s） | 0.234ms（约 4274/s） | -1.7%（+1.9%） |
| cli-cold-start | 33.732 / 33.968 | 32.777 / 33.494 | -2.8% / -1.4% |

分层微基准（中位数，毫秒）：

| 场景 | 参数 | 第 14 节 P70 | P76 | 相对第 14 节 |
| --- | --- | ---: | ---: | ---: |
| spec/load | roles=1 | 0.8430 | 0.8697 | +3.2% |
| spec/load | roles=8 | 1.8394 | 1.8520 | +0.7% |
| spec/load | roles=50 | 7.6798 | 7.6369 | -0.6% |
| decision/build-messages | 大上下文 4296 字符 | 0.0194 | 0.0191 | -1.5% |
| decision/decide | valid 79 字符 | 0.0017 | 0.0017 | 0.0% |
| pipeline/action-delegate | delegate | 0.0097 | 0.0098 | +1.0% |
| pipeline/action-deliver | deliver | 0.0061 | 0.0061 | 0.0% |
| pipeline/scheduler-call | call | 0.0176 | 0.0142 | -19.3% |
| pipeline/snapshot-publish | warm, 1000 任务 | 0.1474 | 0.1483 | +0.6% |
| pipeline/snapshot-publish | cold, 1000 任务 | 5.2004 | 4.9335 | -5.1% |
| pipeline/recorder-export | 200 条消息 | 1.9324 | 1.9329 | 0.0% |

绝对数字与第 14 节处于同一数量级：启动、直接交付与 CLI 冷启动更低，PM 委派链与 spec
加载在 ±5% 内，微基准的单项差异主要由共享容器调度决定。16.2 只保留原始观测，回归判定
见 16.3。

单轮离散度（p50，毫秒）：

| 场景 | 第 1 轮 | 第 2 轮 | 第 3 轮 |
| --- | ---: | ---: | ---: |
| launch roles=1 | 1.994 | 1.973 | 1.933 |
| launch roles=8 | 3.522 | 3.414 | 3.418 |
| task-direct | 0.189 | 0.261 | 0.183 |
| task-pm | 0.351 | 0.364 | 0.312 |
| task-throughput | 0.234 | 0.253 | 0.234 |
| cli-cold-start | 31.618 | 34.480 | 32.777 |

三发起伏都在共享容器的正常抖动范围内，没有出现第 13 节那样的持续高负载段。

### 16.3 同负载 A/B：当前 vs 第 14 节（`e59a77f`）

5 对交替测量，p50 / p95 为 5 对的非加权中位数，比值 = 当前 / 对照：

| 场景 | 对照 p50 | 当前 p50 | p50 比值 | 对照 p95 | 当前 p95 | p95 比值 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| launch roles=1 | 1.954 | 1.894 | 0.970 | 2.365 | 2.233 | 0.944 |
| launch roles=8 | 3.348 | 3.337 | 0.997 | 3.576 | 3.495 | 0.968 |
| task-direct | 0.192 | 0.187 | 1.000 | 0.296 | 0.289 | 0.936 |
| task-pm | 0.326 | 0.340 | 1.050 | 0.382 | 0.458 | 1.054 |
| task-throughput | 0.230（约 4355/s） | 0.234（约 4270/s） | 1.009 | 0.243 | 0.241 | 0.994 |
| cli-cold-start（12 对） | 32.169 | 32.186 | 0.997 | 34.367 | 33.098 | 0.988 |

e2e 关键路径 p50 比值为 0.97–1.05，p95 为 0.94–1.05；12 对 CLI 冷启动 p50 单对比值为
0.91–1.30、中位数 0.997，p95 中位数 0.988。没有一项超过 1.10 的回归线，CLI 冷启动不存在
可复现回归。

### 16.4 代码面核对与重复模块清理

`git diff e59a77f..c906eb6 -- src/platoon` 的改动集中在：

- P70 告警：新增 `alerts.py`，`Org.metrics()` 增加告警字段；
- P75 拆分：`membership.py` 的模型 / 策略 / 审计 / 存储拆到 `_membership_*`；
- 监控渲染：`httpapi.py` 的 Prometheus / dashboard 渲染抽到 `metrics_render.py`；
- CLI 远程审批：`cli_commands.py` / `cli_parser.py` / `remote.py` 的少量参数与提示；
- 调度器、任务状态机、快照、录制、spec 与决策链路未改动。

合并 P70 告警与 P-next-accept 时同时留下了 `metrics_render.py` 与 `_http_views.py` 两份
等价渲染模块，`httpapi.py` 同时导入两者，触发 `ruff F401`。本轮删除未被引用的
`_http_views.py`，保留 `metrics_render.py`，行为不变。`python -X importtime -m platoon
--version` 显示 CLI 冷启动不导入 `platoon.httpapi`，因此该清理不影响基准路径；3×5 在
清理后的最终树上复跑，A/B 在同一实现路径上完成。

### 16.5 回归筛查与结论

- API 套件：启动、直接交付、PM 委派链与顺序吞吐在 16.3 的 p50 比值为 0.97–1.05，
  p95 为 0.94–1.05，均低于 1.10；没有需要修复的性能回归。
- CLI：12 对 A/B 的 p50 / p95 中位比值为 0.997 / 0.988，绝对 3×5 也从 33.732ms 降到
  32.777ms；不存在冷启动回归，本轮不修改 CLI 路由、提示表或导入路径。
- 代码卫生：删除重复渲染模块后 `ruff`、`check_health` 与全量测试恢复通过；最大模块仍为
  `org.py`（855 行）。
- 环境注记：本轮 3×5 与 A/B 的绝对毫秒数仍受共享容器影响，跨节对比只作为趋势参考；
  判定以同负载配对 A/B 为准（另见第 9 节 `tools/bench_gate.py`）。
