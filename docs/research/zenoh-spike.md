# Zenoh 技术验证报告（W-72）

- 工作项：W-72 Zenoh 技术验证，为 W-52（通信层替换为 Zenoh）铺路。
- 日期：2026-12-10
- 结论只基于本仓库 `spikes/zenoh/` 下的可复现实验；没有修改 `src/`、测试契约、用例预期或产品文档。
- 所有示例代码在 [`spikes/zenoh/`](../../spikes/zenoh/)，运行方法见该目录的 `README.md`。

## 0. 结论摘要

1. **可以安装**：官方 PyPI 的 `eclipse-zenoh==1.10.2` 在本机 Python 3.9.5 和项目要求的 Python 3.11.18 上都能安装和运行；wheel 为 `cp39-abi3-manylinux2014_x86_64`，同一个 wheel 覆盖 3.9–3.13。网络、安装均未被限制。
2. **key 表达式语义与 DESIGN 第 9 节一致**：18 个用例中 `*` 恰好匹配一段、`**` 匹配零到多段（包括零段和中段），本地 API 判断、真实订阅投递、DESIGN 三者完全一致。Zenoh 1.10.2 还要求 `*`/`**` 必须独占一个 chunk。
3. **回调不在调度线程**：默认 handler 为每个 subscriber 起一个专用 Python 回调线程（`Thread-N`），不是主线程、不是 Zenoh 网络线程、也不是调度线程。回调抛异常不会中断订阅。推荐且已验证的做法是：回调里只把消息放进 `queue.Queue`，由单线程调度器读取并修改状态；实测回调用 60 µs 左右即可把消息交给调度线程。
4. **同机跨进程延迟足够低**：两个进程走 TCP 回环、显式端点连接，低频（20 ms 间隔）下 publish → 回调进入 p50 ≈ 0.57 ms、p99 ≈ 0.77 ms；再经过“回调 → 调度器”一跳后 p50 ≈ 0.73 ms、p99 ≈ 0.98 ms。2000 条瞬时突发不丢、不乱序，但回调会排队，p99 约 25–36 ms。MVP 的事件频率远低于该量级。
5. **W-52 建议**：固定 `eclipse-zenoh==1.10.2`；只用默认回调 handler；回调只做反序列化和入队；调度器独占状态；显式配置端点以便 CI 可复现；不要在回调里阻塞或直接改状态；不要依赖 `indirect=False` 的单线程性。
6. **需要协调者/负责人拍板的问题**列出在第 7 节（key 字符集、过载队列策略、W-52 是否要求真正的多进程部署等），本验证不替产品做选择。

## 1. 安装、版本与可复现环境

### 1.1 环境

| 项 | 值 |
| --- | --- |
| OS | Ubuntu 20.04.6 LTS，Linux 5.15.0-139-generic |
| 架构 | x86_64，20 vCPU，31 GiB 内存（容器） |
| 系统默认 Python | 3.8.10（低于项目要求的 3.11，不能用于产品） |
| 验证用 Python | 3.9.5（系统自带，venv）+ 3.11.18（uv 安装，venv 位于 `/tmp`） |
| Zenoh Python 绑定 | `eclipse-zenoh==1.10.2` |
| wheel | `eclipse_zenoh-1.10.2-cp39-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl`，10.3 MB |
| PyPI 访问 | 正常，无代理、无私有源、无令牌 |

安装过程中遇到的唯一环境报错（如实记录）：

```text
$ python3.9 -m venv .venv
The virtual environment was not created successfully because ensurepip is not
available.  On Debian/Ubuntu systems, you need to install the python3-venv
package using the following command:

    apt install python3.9-venv
```

这不是网络或安装限制：执行 `apt-get install -y python3.9-venv` 后重建 venv，
再从官方 PyPI 安装成功。仓库 `.gitignore` 已忽略 `.venv/`，112 MB 的虚拟环境
没有进入提交。

### 1.2 版本证据

```text
$ spikes/zenoh/.venv/bin/python spikes/zenoh/version_info.py
python.sys_version        = 3.9.5 (default, Nov 23 2021, 15:27:38)
python.implementation     = CPython
python.abi_tag            = cpython-39
platform                  = Linux-5.15.0-139-generic-x86_64-with-glibc2.31
machine                   = x86_64
eclipse-zenoh.distribution= 1.10.2
zenoh.module_file         = .../zenoh/__init__.py
zenoh.has_KeyExpr         = True
zenoh.has_Callback        = True
```

项目要求 Python 3.11+，因此又用 `uv 0.13.14` 安装 CPython 3.11.18 到临时 venv，
安装同一个 `eclipse-zenoh==1.10.2`，四个脚本全部通过，语义结果一致：

```text
$ /tmp/w72-zenoh-py311/bin/python -V
Python 3.11.18
python.abi_tag = cpython-311
eclipse-zenoh.distribution = 1.10.2
```

说明：`zenoh` 模块本身不暴露 `__version__`，版本以发行包元数据
（`importlib.metadata.version("eclipse-zenoh")`）为准。

## 2. key 表达式：`*` 与 `**`

DESIGN（`docs/coordinator/02-design.md` 第 9 节）写的是：

> key 表达式：`/` 分段；`*` 匹配恰好一段；`**` 匹配零到多段。语义与 Zenoh 一致。

每个用例同时检查三件事：

- `design`：从上面这句话直接推出的预期；
- `includes`：`zenoh.KeyExpr(pattern).includes(zenoh.KeyExpr(key))`；
- `delivery`：真实声明 subscriber 再用 `session.put` 发一条，确认收到。

全部 18 个用例三者一致（`spikes/zenoh/.venv/bin/python spikes/zenoh/keyexpr_semantics.py`）：

| subscriber | published | DESIGN | includes | delivery | 说明 |
| --- | --- | --- | --- | --- | --- |
| `demo/*` | `demo/a` | true | true | true | `*` 匹配一段 |
| `demo/*` | `demo/a/b` | false | false | false | `*` 不能跨 `/` |
| `demo/*` | `demo` | false | false | false | `*` 不能匹配零段 |
| `demo/*/x` | `demo/a/x` | true | true | true | 中间 `*` |
| `demo/*/x` | `demo/x` | false | false | false | 中间 `*` 不能消失 |
| `*` | `a` | true | true | true | 裸 `*` |
| `*` | `a/b` | false | false | false | 裸 `*` 只一段 |
| `demo/**` | `demo/a` | true | true | true | `**` 多段 |
| `demo/**` | `demo/a/b/c` | true | true | true | `**` 跨多段 |
| `demo/**` | `demo` | true | true | true | **`**` 匹配零段** |
| `a/**/b` | `a/b` | true | true | true | **中段 `**` 匹配零段** |
| `a/**/b` | `a/x/b` | true | true | true | 中段一段 |
| `a/**/b` | `a/x/y/b` | true | true | true | 中段多段 |
| `a/**/b` | `a/x/c` | false | false | false | 尾部 chunk 仍须匹配 |
| `a/**` | `a` | true | true | true | 尾部 `**` 匹配零段 |
| `**` | `a` | true | true | true | 裸 `**` |
| `**` | `a/b` | true | true | true | 裸 `**` 多段 |
| `demo/**/x` | `demo/x` | true | true | true | 中段 `**` 匹配零段 |

### 2.1 语法边界（Zenoh 1.10.2）

| 表达式 | 合法 | 说明 |
| --- | --- | --- |
| `demo/**/x` | 是 | `**` 可作为独立 chunk |
| `demo/x**` | 否 | `*` 必须独占 chunk，或以 `$` 转义 |
| `demo/**x` | 否 | 同上 |
| `demo/a*b` | 否 | 同上；不能把 `*` 当通配片段用 |
| `demo//x`、`demo/` | 否 | 空 chunk、首尾 `/` 非法 |
| `demo/$*/x` | 否 | 1.10.2 里“整个 chunk 就是 `$*`”的形式被拒（见下） |
| `demo/a$*b`、`demo/a$*`、`demo/$*a` | 是 | `$*` 只有前后带普通字符时才通过 |

`$*` 是 Zenoh 文档中的“字面量 `*`”转义，但 1.10.2 对“独占 chunk 的 `$*`”
会报 `empty chunks are forbidden...`，行为不一致。好消息是：**具体发布的 key
本身不允许包含 `*`**（`zenoh.KeyExpr("demo/*")` 是通配符，不能作为具体 key 发布），
所以 MVP 只要保证 key 由普通字符和 `/` 组成，`$*` 不会成为问题。
如果将来把用户可控的名字直接拼进 key，需要统一制定校验/转义规则（见第 7 节）。

**结论**：DESIGN 第 9 节与 Zenoh 1.10.2 的实际语义一致，W-52 不需要为
`*` / `**` 改频道语义。

## 3. 回调线程模型与安全投递

实验代码：`spikes/zenoh/thread_model.py`。

### 3.1 默认回调线程

- 默认 handler（直接传 Python 函数）会给**每个 subscriber 一个专用 Python
  线程**：3.11 下线程名为 `Thread-1 (pyo3-closure)`，3.9 下为 `Thread-1`。
- 回调不在 `MainThread`，也不在调度线程上。
- 同一 subscriber 的 5 条消息全部在同一回调线程上、串行执行。
- 不同 subscriber 有各自的回调线程：A 的回调每次阻塞 200 ms 时，B 的 5 条
  消息仍在 0.22–0.28 ms 内全部到达回调（A 的相邻回调间隔约 200.3 ms）。
  即一个慢订阅者不会拖住另一个订阅者，但会拖慢它自己的队列。

### 3.2 `zenoh.handlers.Callback(indirect=False)`

- 回调直接在接收数据的线程上执行，不再有专用 Python 线程。
- 同一个 session 内本地 publish 时，回调运行在做 `put` 的线程上（实测是
  `MainThread`）。
- 跨进程时，回调运行在 Zenoh 网络 worker 线程上，线程名形如 `Dummy-1` /
  `Dummy-2`；不同消息/不同运行中可能落在不同 worker 线程。
- 因此：**不要用 `indirect=False` 来改状态**，它既不保证是调度线程，也不保证
  始终是同一个线程。

### 3.3 回调抛异常

回调中 `raise RuntimeError(...)` 后，Zenoh 打印一条 `callback error` 和
traceback，但订阅继续工作：后续消息照常送达。即异常不会杀死回调线程。
但依赖“异常后仍继续”不如在回调内部把所有异常捕获并上报。

### 3.4 推荐的安全投递模式（已验证）

```python
from queue import Queue
import threading, zenoh

inbox: Queue = Queue()
scheduler_tid = None


def scheduler_loop() -> None:
    global scheduler_tid
    scheduler_tid = threading.get_ident()
    while True:
        item = inbox.get()
        if item is None:
            return
        handle_message(item)  # 只有这个线程改 bus / 调度器状态


def on_sample(sample: zenoh.Sample) -> None:
    # 回调只做最小工作：取 key、payload，然后入队
    inbox.put((str(sample.key_expr), sample.payload.to_bytes()))


session.declare_subscriber("org/**", on_sample)  # 默认 handler
threading.Thread(target=scheduler_loop, name="scheduler").start()
```

实测（3.11，200 条、1 ms 间隔）：

```text
scheduler thread: tid=... name='platoon-scheduler'
callback threads: [<另一个 tid>]
callback thread never mutated state: True
all state mutated on scheduler thread: True
state.received on scheduler = 200 (expected 200)
callback entry -> scheduler handle: n=200 p50=62.1us p99=167.4us max=177.5us
```

3.9 上同一实验为 p50 ≈ 37 µs、p99 ≈ 143 µs、max ≈ 229 µs。也就是说，
“回调只入队 + 调度线程处理”的额外延迟在百微秒量级，远低于同机跨进程延迟。

注意事项（W-52 需要明确策略）：

- `queue.Queue()` 默认无界。慢回调会堆积内存；事件循环被阻塞时更是如此。
- 有界队列满时是阻塞回调、丢最旧、丢最新，还是让调度器降速？这会改变
  “过载时消息是否丢失”的外部行为，属于需要确认的语义（见第 7 节）。
- 回调里不要做序列化以外的重活；本实验的默认回调线程是每个 subscriber
  独立线程，不是调度器线程。

## 4. 同机跨进程延迟

### 4.1 方法

`spikes/zenoh/latency.py` 启动两个真实 OS 进程：

```text
subscriber 进程：listen tcp/127.0.0.1:<随机空闲端口>
publisher  进程：connect tcp/127.0.0.1:<同一端口>
key：w72/spike/latency
payload：struct !QQ = (seq, time.perf_counter_ns() 取的发送时刻)
```

- 明确设置 `mode=peer`、关闭 multicast/gossip scouting，使用显式端点建链，
  避免容器/CI 里组播不可用导致的不确定性。
- 每个场景先发 100 条 warmup，不计入统计。
- `perf_counter_ns` 在 Linux 上是系统级 `CLOCK_MONOTONIC`，同机两个进程可以
  相减；**不能**用于跨机器。
- 记录的“callback entry”是发送时刻到 subscriber 回调进入的时间；
  “after scheduler”是发送时刻到单线程调度器处理该消息的时间。
- 以下数字是本机量级，不作为验收阈值。

### 4.2 结果（Python 3.11.18 / eclipse-zenoh 1.10.2）

默认命令（burst 2000 条不限速；paced 300 条每 5 ms 一条；direct 2000 条不限速）：

| 场景 | 发送/收到/丢失 | 回调线程 | callback entry p50 / p99 / max | after scheduler p50 / p99 / max |
| --- | --- | --- | --- | --- |
| burst 2000 @ 0 ms | 2000 / 2000 / 0 | `Thread-1 (pyo3-closure)` | 16.79 / 24.58 / 24.65 ms | 21.42 / 25.74 / 25.77 ms |
| paced 300 @ 5 ms | 300 / 300 / 0 | `Thread-1 (pyo3-closure)` | 0.486 / 0.604 / 1.267 ms | 0.660 / 0.787 / 1.450 ms |
| direct 2000 @ 0 ms | 2000 / 2000 / 0 | `Dummy-1`（网络线程） | 28.09 / 35.74 / 35.81 ms | 34.55 / 36.46 / 36.49 ms |

表中 latency 数值单位均为毫秒；所有场景回调乱序数 = 0，重复数 = 0，
最大并发回调数 = 1。

低频更有代表性的跑法（20 ms 间隔，模拟低事件率控制面）：

| 场景 | 发送/收到/丢失 | callback entry p50 / p99 / max | after scheduler p50 / p99 / max |
| --- | --- | --- | --- |
| paced 200 @ 20 ms | 200 / 200 / 0 | 0.570 / 0.765 / 0.918 ms | 0.733 / 0.977 / 1.096 ms |
| direct 200 @ 20 ms | 200 / 200 / 0 | 0.508 / 0.686 / 3.452 ms | 0.658 / 0.878 / 3.620 ms |

Python 3.9.5 的结果在同一量级（paced 300 @ 5 ms：callback entry
p50 0.352 ms / p99 0.612 ms；after scheduler p50 0.476 ms / p99 0.804 ms），
说明 wheel 在两个 Python 版本上行为一致。

### 4.3 如何解读

- **低频事件延迟**：约 **0.5–0.6 ms p50 / 0.8–1.0 ms p99**（含回调到调度器一跳）。
  相对 MVP 的心跳、任务事件频率（毫秒到秒级）完全够用。
- **调度器一跳**：约增加 **0.12–0.17 ms p50、0.18–0.20 ms p99**。
- **突发吞吐**：publisher 在 5–6 ms 内把 2100 条（含 warmup）交给 Zenoh，
  约 35–39 万条/秒的提交速率；subscriber 全部收到，但回调线程处理约
  6–8 万条/秒，因此 burst 下延迟反映的是**队列积压**，不是回环 RTT。
  MVP 的事件量远低于此；若真出现每秒数万事件，需要另行评估调度器吞吐。
- **不丢不重不乱序**：本实验所有场景均为 0 丢失、0 乱序、0 重复。
  注意这只是小规模、正常退出、无重连/无进程崩溃下的观察，不是可靠性证明。

### 4.4 未覆盖的情况

- 没有测试进程崩溃、重启、重连、网络中断后的行为。
- 没有测试组播 scouting、Zenoh router、跨机器、跨网段。
- 没有测试 CPU 争抢、调频、高负载下的尾延迟。
- 没有测试大 payload（本实验为 16 字节）和批量/分片传输。
- 没有测试长时间运行的资源泄漏。

这些不是 W-52 的前置阻塞项，但应在实现阶段补跑或至少在 CI 里做冒烟。

## 5. 对 W-52 的建议做法

1. **依赖与版本**
   - 固定 `eclipse-zenoh==1.10.2`，不要浮动到 `latest`。wheel 为 abi3，
     同一个包可在 3.9–3.13 上安装；CI 至少覆盖项目支持的 3.11。
   - 建议作为可选依赖（例如 `platoon[zenoh]`）或至少独立 requirements 文件，
     让不跑 Zenoh 的单元测试不必安装它；但 W-52 的 e2e CI 必须安装并真实跑。
2. **bus 适配器结构**
   - 保持 DESIGN 第 14 节的接口不变：`publish(key, payload)` /
     `subscribe(keyexpr, callback)`；替换只发生在 `bus.py`。
   - Zenoh session 在调度线程创建/关闭；订阅在开始接受事件前声明完。
   - `subscribe` 使用默认 handler（直接传 Python 函数），让 Zenoh 提供每订阅
     一个专用回调线程；不要用 `indirect=False`。
   - 回调内只做：读 `sample.key_expr` / `sample.payload.to_bytes()` / 入队。
     所有 bus 状态、调度器状态只在调度线程的 handler 中修改。
3. **入站队列**
   - 使用有界 `queue.Queue(maxsize=...)`，避免无界增长。
   - 队列满时的策略必须明确并写成场景（阻塞 / 丢旧 / 丢新 / 降速）。
     这是当前未定的语义，见第 7 节。
4. **key 与组织路径**
   - 直接复用 `*` / `**`，语义已确认与 DESIGN 一致。
   - 声明前校验：拒绝空 chunk、首尾 `/`、具体 key 中出现 `*`/`**`。
   - 如果 key 由用户可控的 agent/部门名字拼接而来，需要先定义字符集和转义
     规则；不要假设 Zenoh 会接受任意字符串（见第 7 节）。
5. **端点与部署**
   - CI/e2e 用显式 `listen/endpoints` + `connect/endpoints`（本报告的
     `peer_config()`），不要依赖组播发现。
   - 本地开发可以再开启 multicast scouting；是否支持 router/跨机器属于 W-52
     范围问题，见第 7 节。
6. **关闭与故障**
   - 先停止产生新事件，再 `session.close()`，最后停调度器线程并排空/丢弃
     入站队列；关闭顺序要有明确语义。
   - 回调层捕获并上报所有异常，不依赖 Zenoh 打印 traceback。
   - Zenoh 层面是否需要重连/消息补发，当前 FEATURES 没有要求，建议 MVP 先
     不做，把断线明确暴露成错误。
7. **序列化**
   - 同进程无需序列化；跨进程时 `payload` 是字节。事件体建议用 JSON（可读、
     已有 PyYAML 之外的轻量选择）或 msgpack，序列化放在 bus 适配器内，
     调度器与任务逻辑不感知通信层。

## 6. 证据清单

均在 `spikes/zenoh/` 下运行，退出码 0：

| 命令 | 结果 |
| --- | --- |
| `.venv/bin/pip install -r requirements.txt` | `Successfully installed eclipse-zenoh-1.10.2` |
| `.venv/bin/python version_info.py` | 3.9.5 / eclipse-zenoh 1.10.2 |
| /tmp 3.11 venv + `version_info.py` | 3.11.18 / eclipse-zenoh 1.10.2 |
| `keyexpr_semantics.py` | `All 18 cases match DESIGN.`（3.9 与 3.11 均通过） |
| `thread_model.py` | 5 个实验全部符合预期（3.9 与 3.11 均通过） |
| `latency.py` | 3 场景全部 `lost=0`、`ooo=0` |
| `ruff check spikes/zenoh` | `All checks passed!` |
| `ruff format --check spikes/zenoh` | `5 files already formatted` |

没有修改 `src/`、`tests/`、`FEATURES.md`、`docs/specs/` 或协调者契约。

## 7. 需要协调者/负责人确认的问题（不在本 spike 内自行决定）

1. **key 的字符集**：agent/部门名字是否会原样进入 key？如果用户可控名字可能含
   `/`、`*`、`**`、`$`、空字符串，进程内 bus 和 Zenoh 需要一个共同的校验/转义
   规则，否则“替换前后行为一致”无法保证。
   - 选项 A（推荐）：产品层限制名字为 `[A-Za-z0-9_.-]`，key 由名字安全拼接；
   - 选项 B：定义统一转义/编码（如 percent-encoding），两边都实现；
   - 选项 C：不限制名字，接受替换后某些 key 非法。
2. **入站队列过载策略**：有界队列满时阻塞回调、丢最旧还是丢最新？这会决定
   “系统过载时消息是否丢失、丢哪条”，属于外部可观察行为，未在 FEATURES 中
   定义。
   - 推荐：有界 + 丢最旧，并记录丢弃计数；需要确认这是否可接受。
3. **W-52 的部署范围**：MVP 是否要求多个 OS 进程/多台机器上的 agent 互通，
   还是只要求“单进程内把 bus 实现换成 Zenoh 库”？本 spike 证明跨进程可行，
   但 FEATURES 没有明确要求。范围不同，W-52 的配置、服务发现、重连测试和
   CI 成本不同。
4. **可靠性语义**：是否需要断线重连、发送失败重试、消息持久化？当前 FEATURES
   没有要求；Zenoh 默认可靠传输是否足够需要在场景层面确认。
5. **跨机器/组播发现是否要默认开启**：本验证为了 CI 确定性关闭了组播并使用
   显式端点；如果产品要求开箱发现，需要另行验证容器/CI 的组播可用性。

## 附：复现命令

```bash
cd spikes/zenoh
python3.9 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

.venv/bin/python version_info.py
.venv/bin/python keyexpr_semantics.py
.venv/bin/python thread_model.py
.venv/bin/python latency.py
.venv/bin/python latency.py --messages 500 --paced-messages 200 \
    --paced-interval-ms 20 --direct-messages 200 --direct-interval-ms 20
```

`latency.py` 也可以直接配合 `uv` 创建的 3.11 venv 运行，行为一致。
