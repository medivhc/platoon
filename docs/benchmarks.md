# 性能基准

本文给出 Platoon 启动路径、任务延迟与并发会话吞吐的可复现基准，并记录 P4 的性能优化结果。
数字只用于同一台机器上的前后对比和回归观察，不作为跨机器的绝对承诺。

> 本文包含两组基准：
>
> - 第 1–5 节是 P4 启动/任务优化基准，入口为 `tools/bench.py`，重点对比优化前后；
> - 第 6 节是 p4-bench 并行线新增的 spec 加载、决策链路与 pipeline 阶段基准，入口为
>   `python -m tests.bench`，重点是分层定位与回归观察。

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
- `test_bench_smoke.py`：基准脚本自身的冒烟测试，默认随 `pytest` 运行，只跑极小样本。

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
| Python | 3.12.11 (CPython) |
| 平台 | Linux-5.15.0-139-generic-x86_64-with-glibc2.31 |
| CPU | 12th Gen Intel(R) Core(TM) i7-12700（20 逻辑核） |
| 测量提交 | `a2ec974`（`p4-bench`） |
| 测量时间 | 2026-12-12T08:57:33+0800 |
| 计时方式 | `time.perf_counter_ns()`，单进程墙钟时间 |

### 6.3 结果

#### 6.3.1 spec 加载

| 场景 | 参数 | n | 中位 ms | p95 ms | min ms | max ms | ops/s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| yaml-parse | roles=1, yaml_bytes=831 | 50 | 0.7301 | 0.7654 | 0.7149 | 0.7942 | 1361.36 |
| validate | roles=1, yaml_bytes=831 | 50 | 0.0021 | 0.0022 | 0.0021 | 0.0023 | 465208.89 |
| parse | roles=1, yaml_bytes=831 | 50 | 0.0100 | 0.0108 | 0.0098 | 0.0112 | 98538.55 |
| load | roles=1, yaml_bytes=831 | 50 | 0.7687 | 0.8012 | 0.7427 | 0.8484 | 1297.37 |
| to-dict | roles=1, yaml_bytes=831 | 50 | 0.0039 | 0.0040 | 0.0038 | 0.0042 | 256842.54 |
| yaml-parse | roles=8, yaml_bytes=1573 | 50 | 1.6212 | 1.6844 | 1.5955 | 1.7377 | 612.49 |
| validate | roles=8, yaml_bytes=1573 | 50 | 0.0093 | 0.0096 | 0.0090 | 0.0098 | 107545.55 |
| parse | roles=8, yaml_bytes=1573 | 50 | 0.0217 | 0.0235 | 0.0214 | 0.0248 | 45424.78 |
| load | roles=8, yaml_bytes=1573 | 50 | 1.7263 | 1.7790 | 1.6687 | 1.8039 | 579.80 |
| to-dict | roles=8, yaml_bytes=1573 | 50 | 0.0053 | 0.0054 | 0.0052 | 0.0057 | 189221.20 |
| yaml-parse | roles=50, yaml_bytes=6066 | 50 | 7.1338 | 7.3909 | 6.8954 | 7.4587 | 140.18 |
| validate | roles=50, yaml_bytes=6066 | 50 | 0.0499 | 0.0510 | 0.0477 | 0.0514 | 20056.00 |
| parse | roles=50, yaml_bytes=6066 | 50 | 0.0912 | 0.0957 | 0.0880 | 0.1169 | 10923.58 |
| load | roles=50, yaml_bytes=6066 | 50 | 7.1405 | 7.2945 | 6.9769 | 9.1819 | 139.04 |
| to-dict | roles=50, yaml_bytes=6066 | 50 | 0.0120 | 0.0135 | 0.0116 | 0.0154 | 81880.57 |

YAML 解析占绝对主导：50 个角色的声明只有 6.1KB，但 `yaml.safe_load` 中位数约 7.13ms，占
`load` 总耗时 7.14ms 的绝大部分；业务校验、规格转换和 `to_dict` 都不到 0.1ms。也就是说，
spec 加载的优化空间主要在 YAML 解析器（例如是否启用 C loader）和“是否需要在每次启动时重新
解析”，而不在校验代码。当前 50 角色单线程约 139 次/秒，启动路径上可以接受。

#### 6.3.2 决策链路

| 场景 | 参数 | n | 中位 ms | p95 ms | min ms | max ms | ops/s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| build-messages | context=small, chars=957 | 50 | 0.0066 | 0.0071 | 0.0065 | 0.0073 | 149241.32 |
| build-messages | context=large, chars=4296 | 50 | 0.0194 | 0.0197 | 0.0186 | 0.0217 | 51593.74 |
| parse | input=valid-deliver, chars=79 | 50 | 0.0010 | 0.0016 | 0.0010 | 0.0018 | 926137.57 |
| parse | input=valid-deliver-4k, chars=4073 | 50 | 0.0033 | 0.0035 | 0.0033 | 0.0042 | 295907.29 |
| parse | input=invalid-json, chars=41 | 50 | 0.0016 | 0.0017 | 0.0016 | 0.0019 | 615773.86 |
| parse | input=unknown-action, chars=40 | 50 | 0.0007 | 0.0007 | 0.0007 | 0.0008 | 1371188.37 |
| parse | input=missing-field, chars=49 | 50 | 0.0010 | 0.0010 | 0.0010 | 0.0010 | 1004230.62 |
| decide | outcome=valid, chars=79 | 50 | 0.0017 | 0.0017 | 0.0017 | 0.0022 | 585947.69 |
| decide | outcome=invalid, chars=40 | 50 | 0.0014 | 0.0014 | 0.0014 | 0.0017 | 716331.87 |

`build_messages` 从 957 字符的小上下文到 4296 字符的大上下文，中位数从 6.6µs 增长到 19.4µs；
`parse` 对 79 字节合法交付约 1.0µs，对 4KB 交付约 3.3µs；完整 `decide` 在固定 provider 下约
1.4–1.7µs。也就是说，Platoon 自身每回合的上下文拼装与协议校验只有几十微秒，相对真实大模型
的百毫秒级调用可以忽略。若这里出现数量级回归，优先检查是否在 `build_messages` 中重复深拷贝
任务快照或共享知识历史。

#### 6.3.3 pipeline 各阶段

| 场景 | 参数 | n | 中位 ms | p95 ms | min ms | max ms | ops/s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| task-create | unit=task | 50 | 0.0005 | 0.0005 | 0.0005 | 0.0006 | 1847262.43 |
| task-lifecycle | unit=task | 50 | 0.0011 | 0.0011 | 0.0011 | 0.0013 | 900813.25 |
| task-transition | unit=transition | 50 | 0.0001 | 0.0001 | 0.0001 | 0.0003 | 7019652.22 |
| task-progress | unit=report | 50 | 0.0001 | 0.0001 | 0.0001 | 0.0001 | 8580980.43 |
| task-result | unit=result | 50 | 0.0011 | 0.0012 | 0.0011 | 0.0012 | 877425.73 |
| task-snapshot | unit=snapshot | 50 | 0.0042 | 0.0044 | 0.0041 | 0.0045 | 236965.43 |
| task-cancel | unit=tree | 50 | 0.0004 | 0.0005 | 0.0004 | 0.0007 | 2317892.46 |
| action-delegate | unit=delegate | 50 | 0.0093 | 0.0134 | 0.0090 | 0.0167 | 99387.18 |
| action-report | unit=report | 50 | 0.0005 | 0.0005 | 0.0005 | 0.0008 | 2147050.64 |
| action-deliver | unit=deliver | 50 | 0.0057 | 0.0059 | 0.0055 | 0.0060 | 174383.56 |
| action-accept | unit=accept | 50 | 0.0042 | 0.0044 | 0.0040 | 0.0046 | 238398.84 |
| action-publish | unit=publish | 50 | 0.0158 | 0.0215 | 0.0149 | 0.0286 | 61350.46 |
| scheduler-call | unit=call | 50 | 0.0142 | 0.0288 | 0.0134 | 0.0443 | 62087.87 |
| snapshot-publish | tasks=10, cache=cold | 50 | 0.0745 | 0.1144 | 0.0665 | 0.1225 | 12490.62 |
| snapshot-publish | tasks=10, cache=warm | 50 | 0.0188 | 0.0602 | 0.0163 | 0.0652 | 42318.19 |
| snapshot-publish | tasks=100, cache=cold | 50 | 0.5094 | 0.9032 | 0.4673 | 1.0576 | 1805.06 |
| snapshot-publish | tasks=100, cache=warm | 50 | 0.0294 | 0.0413 | 0.0266 | 0.0572 | 32318.62 |
| snapshot-publish | tasks=1000, cache=cold | 50 | 4.8187 | 9.9374 | 4.5708 | 18.3453 | 181.96 |
| snapshot-publish | tasks=1000, cache=warm | 50 | 0.1289 | 0.1549 | 0.1181 | 0.1960 | 7570.14 |
| recorder-export | messages=200 | 50 | 3.0575 | 3.3737 | 2.9322 | 12.8119 | 304.47 |

任务状态机本身是亚微秒到微秒级：创建 0.5µs、一次状态转换 0.14µs、追加进度 0.12µs、生成任务
快照 4.2µs。动作层里委派约 9.3µs、交付约 5.7µs、验收约 4.2µs、频道发布约 15.8µs；调度线程
一次空命令往返约 14.2µs，这是每条人类操作都要付的固定成本。

最值得关注的是快照发布随任务数的变化：

- 冷缓存：10 / 100 / 1000 条任务分别约 0.075 / 0.509 / 4.82ms，基本线性，每 1000 条约
  4.8ms；
- 热缓存：同样规模约 0.019 / 0.029 / 0.129ms，1000 条任务下快约 37 倍。

这正是 P4 “按 revision 缓存任务快照”的收益。冷缓存发生在启动后第一次发布或大量历史任务
同时变化时；长会话的常态是热缓存，单条事件只需为真正变化的任务重新深拷贝。若热缓存 1000 条
任务的中位数回到毫秒级，应优先检查 revision 是否被误增或缓存是否失效。

录制导出 200 条消息约 3.06ms（约 65 条/毫秒），主要成本是 JSON 序列化与落盘；它发生在导出
或验收节点，不在每回合热路径上。

#### 6.3.4 端到端与吞吐

| 场景 | 参数 | n | 中位 ms | p95 ms | min ms | max ms | ops/s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| launch | roles=1 | 50 | 1.5574 | 1.6819 | 1.4965 | 1.7541 | 636.27 |
| launch | roles=8 | 50 | 3.0512 | 3.1916 | 2.9211 | 3.2766 | 328.07 |
| task-direct | path=human->w1 | 50 | 0.1047 | 0.2213 | 0.0943 | 0.3037 | 7675.46 |
| task-pm | path=human->pm->w1->pm | 50 | 0.2513 | 0.2855 | 0.2239 | 0.5143 | 3886.70 |
| task-throughput | tasks_per_round=500, rounds=5 | 5 | 0.1608 | 0.1674 | 0.1568 | 0.1681 | 6179.04 |
| stage-total | pipeline=human->w1 | 50 | 0.0980 | 0.1252 | 0.0890 | 0.1576 | 9936.46 |
| stage-submit-to-dispatch | pipeline=human->w1 | 50 | 0.0420 | 0.0629 | 0.0383 | 0.0706 | 22845.39 |
| stage-deliver-to-terminal | pipeline=human->w1 | 50 | 0.0558 | 0.0677 | 0.0500 | 0.0873 | 17584.92 |
| stage-total | pipeline=human->pm->w1->pm | 50 | 0.2553 | 0.3439 | 0.2259 | 0.5523 | 3746.44 |
| stage-submit-to-dispatch | pipeline=human->pm->w1->pm | 50 | 0.0471 | 0.1270 | 0.0416 | 0.1305 | 17721.93 |
| stage-delegate-to-worker | pipeline=human->pm->w1->pm | 50 | 0.0670 | 0.0814 | 0.0598 | 0.3476 | 13699.46 |
| stage-deliver-to-accept | pipeline=human->pm->w1->pm | 50 | 0.0536 | 0.0649 | 0.0470 | 0.0854 | 18132.57 |
| stage-accept-to-deliver | pipeline=human->pm->w1->pm | 50 | 0.0141 | 0.0159 | 0.0129 | 0.0168 | 70340.60 |
| stage-deliver-to-terminal | pipeline=human->pm->w1->pm | 50 | 0.0681 | 0.0750 | 0.0604 | 0.0778 | 14677.51 |

- 启动：1 角色约 1.56ms，8 角色约 3.05ms。8 角色里 spec 加载约 1.73ms，其余是组织构造与
  调度线程启动。
- 直接交付（human → w1）：中位数约 0.105ms，p95 约 0.221ms。
- PM 委派链（human → pm → w1 → pm）：中位数约 0.251ms，p95 约 0.286ms。
- 顺序吞吐：每个样本启动一个全新组织，连续完成 500 条直接交付任务；5 轮的中位单任务耗时
  0.161ms，约 6179 tasks/s。这里测的是单组织串行吞吐，不含多组织并发与 GIL 竞争。

阶段拆解（中位数）：

| 阶段 | 直接交付 | PM 委派链 |
| --- | ---: | ---: |
| submit → 第一次模型调用（派发） | 0.042ms | 0.047ms |
| 委派 → 下级开始处理 | — | 0.067ms |
| 下级交付 → PM 开始验收 | — | 0.054ms |
| 验收 → PM 回交人类 | — | 0.014ms |
| 最后一次动作 → 人类观察到终态 | 0.056ms | 0.068ms |
| 合计 | 0.098ms | 0.255ms |

直接交付的主要成本是“派发”和“终态可见”两段；PM 委派链在每个交接点还要付一次事件入队、
agent 轮次和快照发布成本，因此约为直接交付的 2.4 倍。两条链路的阶段耗时相加与总耗时一致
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
- `e2e/task-direct` 不应超过约 0.5ms，`e2e/task-pm` 不应超过约 1ms；回到 5ms 量级通常意味着
  调度器又变成固定轮询。
- `e2e/task-throughput` 在同一时段应保持约 3000 tasks/s 以上；低于该值先检查环境负载，再用
  基线与候选交替运行确认。

这些阈值是观察线而不是硬门禁：当前机器是共享容器，外部构建、语言服务器和并行基准都会影响
单次结果。若要进 CI，建议先在固定 runner 上采集一段时间的分布，再按 p95 设定阈值。
