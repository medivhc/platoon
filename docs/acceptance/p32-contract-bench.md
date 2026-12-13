# P32 契约测试扩展与基准常态化

- 分支：`p32-contract-bench`
- 基线：`main@6542e1b`（P56 合入后的 `main`，回归基线 `559 passed, 4 skipped`）
- 日期：2026-12-13
- 范围：e2e harness 契约覆盖、性能基准常态化、文档与计数同步

## 1. 背景与目标

P31 批次合入后，本迭代从最新 `main` 重新开始，目标是：

1. 把 `tests/e2e/harness/harness.py` 中已经声明、但契约测试尚未覆盖的端点补齐，防止
   字段名、返回形状和稳定错误码在重构中悄悄漂移。
2. 把第 5、8 节反复使用的“同机基线 + 中位数比较”固化成脚本与每周 CI，而不是每次
   性能疑问都临时手工复跑。
3. 同步 README、USER-GUIDE、ROADMAP、CHANGELOG 和测试计数。

早先的 `p32-contract-iter`（`43755ad`，ORG / REC / AGENT 11 条）已随 `59da444` 合入
`main`。本轮沿用 P32 编号，但使用独立分支 `p32-contract-bench`，避免与已合入内容混淆。

## 2. 契约测试扩展

`tests/e2e/test_contract.py` 从 11 条增至 20 条，按 harness 声明分为 6 组：

| 组 | 新增覆盖 |
| --- | --- |
| ORG | 原有 agents / tree / task / 未知查询；本轮补 cancel 的 `task_already_ended` 与 `unknown_task` |
| SUP | `supervisor()` 顶层字段、`SUPERVISOR_STATES`、事件 `kind/agent/task`、降级后的 `task` 与 `reason`；`takeover()` 的 deliver 决策与结束/未知任务错误码；`violations()` 的整数返回 |
| COMM | `publish()` → `received()` 的 `{channel, body}` 形状；未订阅 agent 返回空列表 |
| STATE | `kb_get()` 的 `{value, version, owner}` 形状；缺失 key 的 `kb_not_found` |
| REC | 原有录制/回放/对比形状；本轮补 `human_actions` 条目的 `action/payload/after_seq(/actor)` 最小字段 |
| API | `launch()` 非法声明的 `invalid_org_spec` + `location/reason`；模型不可用的 `model_unavailable` + 模型名；`load_recording()` 对损坏 JSON / 缺 `version` 的 `invalid_recording` |

AGENT 组原有的工具结果、越界违规、预算与用量形状保留；本轮把 `usage()` 的组织总计
也纳入同一 `USAGE_FIELDS` 校验。

设计约束保持不变：契约用例只校验“接口长什么样”，不重复任务是否成功、预算是否耗尽等
业务断言；错误码断言优先引用 `tests/e2e/harness` 中的常量。

## 3. 性能基准常态化

新增 `tools/bench_gate.py`：

- 接受 `python -m tests.bench --json` 与 `tools/bench.py --json` 两种格式；
- 用 `suite/scenario` + 场景参数（roles / agents / sessions / rounds 等）作为键；
- 只比较两边都存在的场景，按中位数计算 `current / baseline`；
- `--write-baseline` 建立同机基线，`--max-ratio` 设阈值，`--warn-only` 只报告，
  `--json`/`--report` 输出机器摘要与 Markdown；
- 超过阈值时返回 1，可直接作为 CI 门禁。

新增 `tests/bench/test_bench_gate.py` 5 条用例，覆盖两种 JSON 归一化、重复场景拒绝、
回归/变快/持平/新增判定、写基线后阻断、`--warn-only` 保持退出码为 0。

新增 `.github/workflows/bench.yml`：

1. 每周一 19:10 UTC（北京时间周二 03:10）与手动触发；
2. 跑 `tests/bench` 自检；
3. 复跑分层基准与 `tools/bench.py --all`；
4. 从 `actions/cache` 恢复上次分层结果作为滚动基线，缺失时只建立基线；
5. 默认 `--max-ratio 2.5` 比较，写 Job Summary，并上传两个 JSON 与门禁 Markdown。

阈值说明：本地建议 1.25× 抓 25% 级回归；CI 的 2.5× 用于容忍共享 runner 调度噪声，
主要拦数量级退化。精确回归仍应在同机按 `docs/benchmarks.md` 9.1 的流程判断。

本轮冒烟：spec 套件 roles=1/8、每场景 3 个样本，共 10 个场景；写入基线后立即比较，
10 个场景全部“持平”，回归 0。示例中位数：`yaml-parse roles=1` 0.756ms、
`load roles=1` 0.837ms、`load roles=8` 1.813ms、`validate roles=8` 0.010ms。
这些数字只用于验证流程，不构成新的性能承诺。

## 4. 文档同步

- `README.md`：测试计数改为 `573 passed, 4 skipped`，新增 P32 验收链接。
- `docs/USER-GUIDE.md`：测试计数与开发命令区补充 `tests.bench` / `bench_gate` 用法。
- `docs/ROADMAP.md`：新增 P32 目标清单与执行结果。
- `CHANGELOG.md`：`[Unreleased]` 记录契约扩展、基准常态化与文档同步。
- `docs/benchmarks.md`：新增第 9 节，说明本地流程、每周 CI、阈值与判读方式。

## 5. 回归证据

在 `p32-contract-bench` 上执行：

```text
pytest -q                        → 573 passed, 4 skipped
PLATOON_PENDING=xfail pytest -q  → 573 passed, 4 skipped
ruff check .                     → All checks passed
ruff format --check .            → 239 files already formatted
mypy                             → Success: no issues found in 48 source files
python tools/check_trace.py      → 功能点 83 个，其中 MVP 49 个；覆盖 49/49
python tools/check_docs.py --verify-count
                                 → 文档一致性通过：14 个子命令，573 passed / 4 skipped
python tools/check_cli_examples.py
                                 → 通过：14 个子命令，24 条子命令示例，5 条顶层示例
python tools/check_version.py    → version: 1.1.0（三处一致）
```

跳过项仍为 3 条 Windows/PowerShell 专用用例与 1 条 `platoon.api` 已存在自检；本轮没有
新增跳过或 xfail。

## 6. 已知边界与后续

- 基准数字受机器与共享负载影响；门禁只比较同机/同类 runner 的相对变化，不提供跨机
  绝对承诺。
- CI 的 2.5× 阈值是观察期设置；若连续几周稳定，可逐步收紧到 1.5×～2.0×。
- 契约测试仍不覆盖成员/邀请/HTTP 渠道等超出 `OrgHandle` 协议的扩展接口；这些继续由
  `tests/e2e/test_members.py` 和验收脚本按业务路径覆盖。
- 本轮不改 `src/`，只增加测试、门禁脚本、CI 与文档，避免把契约扩展和实现变更混在
  同一次验收里。
