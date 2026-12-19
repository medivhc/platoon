# P86 · G-INT 故障注入闭环排练验收记录（`p86-gint-rehearsal`）

- 分支：`p86-gint-rehearsal`（基于 `origin/main@b4ca640`，独立 worktree）
- 日期：2026-12-19
- 对应 epic：issue #53 / `docs/INTEGRATION.md` 的 I1~I5（本次聚焦 G-INT 闭环排练）
- 关联报告：[`docs/acceptance/p86-gint-rehearsal.md`](p86-gint-rehearsal.md)

## 交付内容

- 新增 [`scripts/gint_rehearsal.py`](../../scripts/gint_rehearsal.py)：可重复执行 G-INT 闭环排练。
  脚本始终启动真实 `python -m platoon serve`（写入临时组织声明与脚本、开启 tracekit 并生成
  临时注册表），按以下链路完成 9 项检查：
  1. 准备：platoon、目标服务、巡检器与看板启动并完成健康基线；
  2. 探测发现：目标注入故障后，watchtower 连续失败达到阈值并触发重派；
  3. platoon 重派：调用 `POST /api/redispatch` 收到 `202`，工作包为 `watchtower:floweye`；
  4. trace 定位：`GET /api/trace/tail` 返回 `platoon.redispatch` 事件、trace id 与任务 ID；
  5. nexus-ui 故障可见：驾驶舱 JSON 与 HTML 显示目标异常，并展示重派 trace；
  6. 重派修复：重派任务进入终态 `succeeded` 并交付 `gint-repair`；
  7. platoon 收口：指标显示仅一条任务、无未终态任务、成功任务为 1；
  8. 修复与防重派：目标恢复后 watchtower 失败计数清零、状态移除重派记录、同一次故障不重复重派；
  9. nexus-ui 修复可见：看板恢复全健康且仍可看到 `platoon.redispatch` trace。
- 组件模式显式区分并写入报告：
  - platoon：真实子进程 HTTP 服务 + tracekit；
  - 目标服务（`floweye`）：可指定真实二进制（脚本停止/重启进程注入与修复故障），或使用
    `/healthz` 返回 503/200 的进程内合同替身；
  - `watchtower-go` / `nexus-ui`：可指定真实二进制，缺失或 `--contract-doubles` 时回退到
    覆盖探测/阈值/重派/聚合契约的进程内合同替身；
  - `--require-real` 要求目标、巡检器与看板三者均为真实二进制，缺失时返回 `1`、不落报告；
    显式传入不存在的二进制同样返回 `1` 且不出现 traceback。
- 脚本支持 `--json` 输出摘要，以及 Markdown 报告（默认
  `docs/acceptance/p86-gint-rehearsal.md`），报告包含组件模式表、检查明细与未宣称边界。
- 附带修复 P85 合并再次引入的 `tests/support/cli.py` 重复定义
  （`process_env` / `cli_env` / `run_cli`）及其导致的 `process_env ↔ src_env` 递归；
  恢复 `ruff check` 与 CLI 测试夹具，新增测试支撑自检。
- 新增验收用例 `tests/acceptance/test_gint_rehearsal.py`（3 条）与
  `tests/harness_selftest/test_harness.py` 环境辅助自检（1 条）。

## 证据

### 真实二进制排练（G-INT 局部闭环）

- 命令：
  `python scripts/gint_rehearsal.py --watchtower /tmp/opencode/p86-bin/watchtower --nexus-ui /tmp/opencode/p86-bin/nexus-ui --floweye /tmp/opencode/p86-bin/floweye --require-real --report docs/acceptance/p86-gint-rehearsal.md --json`
- 结果：`ok=true`，`9/9` 通过，报告见 [`p86-gint-rehearsal.md`](p86-gint-rehearsal.md)。
- 真实二进制来源（Go 1.23.1 linux/amd64 构建，未改三个兄弟仓库）：
  - `floweye@dced81b`，SHA-256 `37441961c52fb2d687ac8b45003f09c8051b2cbc4ef25297927ffa149c873a3c`；
  - `watchtower-go@05e401c`，SHA-256 `e1d81fd6d884a72479fd89bb5a59a70577d9468927143799b75209920d16afa8`；
  - `nexus-ui@66d1938`，SHA-256 `031b9d60cc8191d15c03fbcc226f5eff4423807e87b8e004df9df7fdac365ef6`。
- 实际观测：连续失败 `2` 次后重派 `1` 次并收到 `202`；trace id
  `0xe1be46c5c440ec72` 对应任务 `t1`；任务成功 artifact `gint-repair`；目标恢复后
  `consecutive_failures=0`、`redispatch_total=1`、`ok_probes=3`；nexus-ui 故障期目标状态
  `down`、`summary.unhealthy=1`，恢复后全健康且 trace 留存，HTML 均返回 `200`。

### 自动化与回归

- `PYTHONPATH=src .venv/bin/python -m pytest tests/acceptance/test_gint_rehearsal.py -q`：
  `3 passed`。
- `PYTHONPATH=src .venv/bin/python -m pytest tests/acceptance/test_gint_rehearsal.py tests/harness_selftest/test_harness.py -q`：
  `28 passed, 1 skipped`（跳过项为既有的“platoon.api 已存在”自检）。
- `PYTHONPATH=src .venv/bin/python -m pytest -q`：`825 passed, 5 skipped`（830 条收集）。
- `ruff check .`、`ruff format --check .`、`mypy`：通过。
- `tools/check_trace.py`：MVP 覆盖 `51/51`。
- `tools/check_docs.py --verify-count`：文档计数与 830 条收集一致。
- `tools/check_health.py`：46 个模块，最大 `httpapi.py`（954 行，上限 1000）。
- `tools/check_cli_examples.py`：17 个子命令、32 条子命令示例、8 条顶层示例通过。

## 边界与未宣称项

- 当前 `watchtower-go` 没有内置故障注入命令；本次由排练脚本在目标服务边界注入故障
  （合同替身返回 503；真实 floweye 停止并重启进程），目标恢复（修复动作）同样由脚本执行；
  重派任务以组织脚本交付 `gint-repair` 记录修复结果，不宣称 platoon 实际操控了 floweye。
  真实 `watchtower-go` 被演练的职责是探测发现、阈值判定与调用 `POST /api/redispatch`，
  不夸大为它主动注入或执行了故障修复。
- 临时注册表只包含 platoon 与 floweye 两个被 HTTP 聚合的服务；`watchtower-go` 与
  `nexus-ui` 是编排/展示组件，不写入临时注册表，也未作为被探测服务接入。
- 本次真实排练只覆盖 platoon + floweye + watchtower-go + nexus-ui 的 G-INT 局部闭环，不宣称
  15 个项目全部真实联调、I5 网络全家桶链路或真实集群故障注入已经完成；合同替身模式仅用于
  无 Go 工具链的 CI 回归与报告契约守护。
- 不修改 platoon 任务状态机、HTTP 契约、录制格式与版本号；不创建 tag、不直接修改或推送 `main`。
