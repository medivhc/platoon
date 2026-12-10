# Zenoh 技术验证（W-72）

本目录是**技术验证**，不是产品代码，也不位于 `src/`。结论和建议写在
[`docs/research/zenoh-spike.md`](../../docs/research/zenoh-spike.md)。

验证内容：

| 脚本 | 验证 |
| --- | --- |
| `version_info.py` | Python 绑定能装、装的是什么版本、wheel 的 ABI |
| `keyexpr_semantics.py` | `*` / `**` 的语义是否与 DESIGN 第 9 节一致 |
| `thread_model.py` | 回调在哪个线程、慢回调是否会阻塞其他订阅、如何安全投递回单线程调度器、回调抛异常会不会断流 |
| `latency.py` | 同机两个进程之间 publish → 回调进入 → 调度器处理的延迟 |

## 环境

本机默认 `python3` 是 3.8，项目要求 3.11+。验证时使用了系统自带的
Python 3.9 + 官方 PyPI 的 `eclipse-zenoh==1.10.2`（wheel 为 `cp39-abi3`，
同一份 wheel 可用于 3.9–3.13）。仓库已在 `.gitignore` 忽略 `.venv/`。

```bash
# 在 spikes/zenoh/ 下执行
python3.9 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

.venv/bin/python version_info.py
.venv/bin/python keyexpr_semantics.py
.venv/bin/python thread_model.py
.venv/bin/python latency.py
```

`latency.py` 会自己拉起两个子进程（subscriber / publisher），在回环地址上
用明确的 `listen/endpoints` + `connect/endpoints` 建链，不依赖组播发现。
默认跑 burst 2000 条和 paced 300 条（5 ms 间隔），可用参数调整：

```bash
.venv/bin/python latency.py --messages 5000 --paced-messages 500 --paced-interval-ms 10
```

## 说明

- 脚本只验证行为、记录事实，不实现产品逻辑。`latency.py` 复用
  `thread_model.py` 里的 `SingleThreadScheduler`，用来模拟 W-52 需要的
  “回调 → 调度线程”投递。
- 测量数字与机器、CPU 调频、容器网络栈有关，文档中给出的是本机多次运行的
  量级，不作为验收阈值。
- 脚本退出码只表示执行是否成功；与 DESIGN 不一致之处会打印在
  `DIFFERENCES FROM DESIGN` 中，按协议交给协调者/负责人裁决，不在 spike
  里自行选择语义。
