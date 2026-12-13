# P70 产品验收：Windows / Android 安装到首次抓包（`p70-docs`）

- 分支：`p70-docs`
- 基线：`origin/main@d51c99c`（任务开始时最新 `origin/main@e59a77f` 之后的 4 个合并引入了
  `tests/support` 收集回归，本分支按 `behind <= 5` 选择最近可全绿基线；推送时 behind = 4）
- 日期：2026-12-14
- 环境：Linux 5.15 x86_64（CPython 3.13.5）；Docker 26.1.3；
  Termux aarch64 镜像（QEMU binfmt，Termux CPython 3.14.10）；
  PowerShell 7.4（Linux 容器）
- 结论：**Android/Termux 全流程真实通过；Windows 仅完成脚本解析与静态流程核对，
  真实整机安装为 `NOT RUN`；Linux 门禁全绿。** 截图清单见
  [`p70-docs-screenshots.md`](p70-docs-screenshots.md)。

## 1. 验收口径

### 1.1 “首次抓包”在本报告中的定义

Platoon 没有网络层 pcap 功能。本报告把“首次抓包”定义为**第一次运行示例组织并抓取可回放
证据**：

1. `run` 在 `--record-dir` 下落盘组织事件与成员状态；
2. `--export` 导出 `run.json` 录制；
3. `PLATOON_TRACE=on` 在 `<record-dir>/trace/` 写出 NDJSON 事件；
4. `replay` 用同一份录制做确定性回放并输出 `verified: true`。

因此产物是 `run.json` + `recordings/` + `recordings/trace/*.ndjson`，不是 `.pcap`。若后续需要
网络层抓包，应在真机用 `tcpdump` / Wireshark 单独建立验收项，不能与本次产品闭环混为一谈。

### 1.2 全流程步骤

| 步骤 | 产品动作 | Windows | Android / Termux | 通过条件 |
| --- | --- | --- | --- | --- |
| S0 | 确认运行时 | `python --version` | `python --version`、`uname -m` | Python >= 3.11；Android 为 aarch64 |
| S1 | 一键安装 | `.\install.ps1` | `PLATOON_PYTHON=python bash install.sh` | 安装成功，入口可执行 |
| S2 | 确认版本 | `platoon --version` | `platoon --version` | `platoon 1.2.0` |
| S3 | 首次运行并录制 | `.\scripts\demo.ps1` | `platoon run ... --record-dir ... --export ...` | 根任务 `t1=succeeded` |
| S4 | 首次抓包（trace） | `PLATOON_TRACE=on` + 同一条 run | `PLATOON_TRACE=on` + 同一条 run | 生成 `trace/*.ndjson` |
| S5 | 确定性回放 | `.\scripts\demo.ps1` 的 replay 阶段 | `platoon replay ...` | `verified: true` |
| S6 | 检查抓包产物 | Explorer / `Get-ChildItem` | `ls -l recordings/trace` | `run.json`、trace NDJSON 存在且非空 |

## 2. Android / Termux 实测

### 2.1 执行方式

使用与 CI `android-arm64` 相同系列的 `termux/termux-docker:aarch64` 镜像，在 QEMU aarch64 下
真实执行。仓库只读挂载到 `/workspace`，复制到容器内 `$TMPDIR/platoon` 后安装，避免污染工作区。

```bash
pkg update -y
pkg install -y python git bash

PLATOON_PYTHON=python bash install.sh \
  --venv "$TMPDIR/venv" \
  --report "$TMPDIR/install-report.md" \
  --json

. "$TMPDIR/venv/bin/activate"
platoon --version

PLATOON_TRACE=on PLATOON_TRACE_LEVEL=info \
  platoon run examples/demo/org.yaml \
    --script examples/demo/turns.yaml \
    --record-dir "$TMPDIR/recordings" \
    --submit "交付登录功能" \
    --acceptance "可以登录" \
    --to pm \
    --wait 10 --wait-state succeeded \
    --export "$TMPDIR/run.json" \
    --json

platoon replay "$TMPDIR/run.json" --task t1
```

### 2.2 实测结果

| 检查 | 结果 |
| --- | --- |
| 架构 | `aarch64` |
| Python | `3.14.10`（Termux CPython） |
| 安装后 smoke | `init / turn / task / replay` 4/4 通过 |
| 入口版本 | `platoon 1.2.0` |
| 首次运行 | `recording: .../run.json`；`t1=succeeded`，`t2=succeeded`，`t3=succeeded` |
| 首次抓包 | `recordings/trace/tracekit-*.ndjson`，8,160 bytes |
| 录制导出 | `run.json`，12,358 bytes |
| 回放 | `verified: true`，`model_calls: 10` |
| 退出码 | 0 |

安装 smoke 摘要：

```text
init  通过  version=1.2.0；org=demo；roles=pm/dev/qa
turn  通过  scripted 回合=10；录制=run.json
task  通过  t1=succeeded；children=['t2', 't3']；result={'artifact': 'release-1'}
replay 通过 verified=true；model_calls=10；tasks=[t1]
```

trace 事件摘要（33 条，单文件）：

```text
pipeline.stage.start  10
pipeline.stage.end    10
task.dispatch          3
task.deliver           3
acceptance.result      2
lifecycle.start/stop   1 / 1
trace.start/stop       1 / 1
span.start             1
```

同一实现下的本地复核确认 33 条事件共享同一个 `trace` 值，且所有 `span` 非零；Android 容器
内的 NDJSON 结构与事件计数一致。

### 2.3 Android 结论

**PASS（Termux 容器）**。从 `install.sh` 到 `platoon --version`、首次 run、录制/trace 抓取、
replay 全流程均真实执行通过。该结果来自 QEMU aarch64 容器，不等同于 Android 真机或 CI 最终
结果；截图仍需在真机 Terminal 上按清单补齐。

## 3. Windows 证据与边界

### 3.1 已执行

```text
install.ps1            ok
scripts/_common.ps1    ok
scripts/launch.ps1     ok
scripts/demo.ps1       ok
scripts/clean.ps1      ok
scripts/check.ps1      ok
```

- 6/6 PowerShell 入口在 `mcr.microsoft.com/powershell:7.4-ubuntu-22.04` 下语法解析通过。
- `tests/platform` 20 passed，其中包含 Windows 参数拆词、PowerShell / cmd 分支、venv 路径与
  UTF-8 子进程等分支单测。
- 静态核对 `install.ps1`：创建 venv → 升级 pip → 安装 → 校验 `platoon.exe` 与
  `python -m platoon` 版本 → 跑 `init/turn/task/replay` smoke。
- 静态核对 `scripts/demo.ps1`：执行示例组织 run → 导出 `run.json` → 立即 replay。

### 3.2 CI 覆盖

- `.github/workflows/ci.yml` 的 `test` 矩阵包含 `windows-latest`（Python 3.11 / 3.12 / 3.13）。
- `tests/acceptance/test_windows_scripts.py` 在 Windows + PowerShell 下会：
  - 解析 6 个 `.ps1`；
  - 真实执行 `scripts/demo.ps1` 并断言 `verified: true`；
  - 通过 stdin 执行 `scripts/launch.ps1`。
- **`install.ps1` 在 CI 中只做语法解析，没有真实执行安装。** 真实 Windows 的
  `install.ps1 → platoon --version → demo.ps1 → replay` 仍未在本机或 CI 中走通。

### 3.3 Windows 结论

**PARTIAL / 真实整机 NOT RUN**。脚本语法与 Windows 分支逻辑有证据，但不能升级为“Windows
安装到首次抓包已通过”。真机走查按截图清单执行，完成后把 W-01 ～ W-08 状态改为 `DONE`。

## 4. 截图清单

独立清单见 [`p70-docs-screenshots.md`](p70-docs-screenshots.md)，包含：

- Windows W-01 ～ W-08：PowerShell 版本、`install.ps1`、版本确认、`demo.ps1`、replay、
  录制目录、trace NDJSON、错误/诊断入口；
- Android A-01 ～ A-08：Termux 信息、依赖安装、`install.sh`、smoke、版本、run/trace、
  replay、抓包产物列表；
- 命名规则、期望文本、状态图例与“何时算完成”的判定。

Android 的 A 系列命令已在容器内执行并有日志，但无 GUI，截图状态为“已执行 / 截图待补”；
Windows W 系列为 `TODO`，需要真实 Windows 10/11 环境。

## 5. 发现与处理

### P1 · 最新 `origin/main` 的测试收集回归（未在本轮修复）

任务开始时最新 `origin/main@e59a77f` 有 12 个 collection error，集中在 P69 并行重构的
`tests/support` 合并结果：

- `tests/support` 缺少 `run_python`、`dump_json`、`load_json`；
- `tests/support.cli` 缺少 `project_version`、`process_env`；
- 部分 CLI 用例使用未导入的 `assert_no_traceback` / `json_stdout`。

该问题会让 `pytest` 在收集阶段直接中断，属于仓库门禁阻塞，不是 Platoon 运行时产品缺陷。
本分支未越界修复测试基础设施，而是基于最近全绿基线 `d51c99c`（behind = 4），并在本轮
`behind <= 5` 的约束内推送。建议协调者在合并 P69 重构线时统一 `tests/support` 的公共 API。

### P2 · README 首次运行缺少 Windows 等价命令（已修）

README “2. 首次运行”只写 `./scripts/demo.sh`，Windows 用户需要到 PLATFORMS 才能找到
`.\scripts\demo.ps1`。已在 README 的首次运行段落补 Windows 等价命令与 `PLATFORMS` 指引。

### P2 · Termux 一键安装路径未文档化（已修）

PLATFORMS 的 Termux 小节只给手动 `pip install -e ".[dev]"`，但实测 `install.sh` 在
`pkg install python git bash` 后可直接完成安装、入口校验与 4 阶段 smoke。已在 Termux 小节
补“一键安装（可选）”路径，并保留手动安装作为离线/自定义方案。

### P2 · 文档测试计数漂移（已修）

基线 `d51c99c` 的实际收集为 743 个用例；修复两处文档断言后全量为 `739 passed, 4 skipped`。
README / USER-GUIDE / ROADMAP / CHANGELOG / PLATFORMS 的当前计数已统一为 739，
`check_docs.py --verify-count` 通过。

### P3 · Termux smoke 报告平台名尾随空白（未修）

安装 smoke 报告在 Termux 上显示 `环境：Python 3.14.10，Android `，平台名后有一个空值，
不影响结论。属于展示层小问题，留待后续清理。

### P3 · Windows 真实安装无自动化覆盖（已记录）

CI 覆盖了 `demo.ps1` 与 `launch.ps1` 的真实执行，但 `install.ps1` 只有语法解析。已把真实
安装列入截图清单 W-01 ～ W-03，并在 PLATFORMS 的覆盖边界中保持“本地仅脚本解析”的表述。

## 6. 验证

```bash
pytest -q                                  # 739 passed, 4 skipped
pytest tests/platform -q                   # 20 passed
python -m compileall -q src                # 退出码 0
ruff check . && ruff format --check .      # 由 scripts/check.sh 统一执行
mypy                                       # 由 scripts/check.sh 统一执行
python tools/check_docs.py --verify-count  # 739 passed / 4 skipped
python tools/check_trace.py                # MVP 51/51
```

- PowerShell 6/6 解析通过；
- Android/Termux 安装 smoke 4/4、run/replay 退出码 0；
- 完整门禁 `bash scripts/check.sh` 全绿（ruff、format、mypy、pytest、trace、docs、CLI 示例）。

## 7. 边界

- Android 结果来自 QEMU aarch64 的 Termux 容器，不是 Android 真机；真机截图与设备信息待补。
- Windows 没有本地运行时，真实 `install.ps1` / `demo.ps1` 整机流程未执行；CI 只覆盖
  `windows-latest` pytest（含 `demo.ps1`），不覆盖 `install.ps1` 的真实安装。
- “首次抓包”指产品侧录制 + trace NDJSON，不包含网络层 pcap。
- 截图清单是待执行清单，不代表截图已经提交；仓库不存放含 token、内网地址或个人路径的截图。
