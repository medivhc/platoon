# P70 截图清单：Windows / Android 安装到首次抓包

> 配套验收报告：[`p70-docs.md`](p70-docs.md)
> 版本：Platoon 1.2.0
> 目标：让没有参与实现的同学按清单在真实 Windows / Android 设备上复走一遍，并用截图留下
> “安装 → 版本 → 首次运行 → 首次抓包 → 确定性回放”的产品证据。

## 1. 使用规则

- 截图命名：`p70-<platform>-<id>-<slug>.png`，例如 `p70-win-w03-version.png`。
- 建议存放：`docs/acceptance/screenshots/p70/`；不要提交含 token、内网地址、个人目录或
  未脱敏环境变量的截图。
- 每张截图必须同时包含：命令、当前工作目录或设备信息、关键输出。只截结果不截命令不算完成。
- 状态图例：
  - `DONE`：已在真实目标环境执行并截图；
  - `LOG`：命令已执行且有日志，但尚未在真实设备截图；
  - `TODO`：尚未执行；
  - `N/A`：该平台不适用。
- 完成判定：P0 步骤（安装、版本、首次运行、首次抓包、回放）全部 `DONE`，且截图中的版本为
  `platoon 1.2.0`；失败步骤必须附错误截图与失败日志。

## 2. Windows 10/11（PowerShell）

> 当前状态：本机无 Windows 运行时，只有 6 个 `.ps1` 语法解析与 Windows 分支单测证据；
> 以下全部为 `TODO`。CI `windows-latest` 会执行 `demo.ps1` / `launch.ps1` 的 pytest 用例，
> 但不执行 `install.ps1` 的真实安装。

| ID | 优先级 | 步骤 | 命令 / 操作 | 期望可见证据 | 建议文件名 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| W-01 | P1 | 确认运行时与执行策略 | `$PSVersionTable.PSVersion`；`python --version`；`Get-ExecutionPolicy` | PowerShell 版本、Python >= 3.11、当前执行策略 | `p70-win-w01-runtime.png` | TODO |
| W-02 | P0 | 一键安装 | 仓库根目录执行 `.\install.ps1` | 创建 venv、pip 安装、入口版本校验、`init/turn/task/replay` smoke 全部成功 | `p70-win-w02-install.png` | TODO |
| W-03 | P0 | 确认入口版本 | `. .\.venv\Scripts\Activate.ps1`；`platoon --version` | `platoon 1.2.0`，提示符显示已激活 venv | `p70-win-w03-version.png` | TODO |
| W-04 | P0 | 首次运行 + 录制 | `.\scripts\demo.ps1` | 示例组织运行完成，根任务 `t1=succeeded`，导出 `recordings\demo\run.json` | `p70-win-w04-demo-run.png` | TODO |
| W-05 | P0 | 首次抓包（trace） | `$env:PLATOON_TRACE="on"`；重新执行 `.\scripts\demo.ps1`；`$env:PLATOON_TRACE=$null` | `recordings\demo\trace\tracekit-*.ndjson` 出现且非空 | `p70-win-w05-trace.png` | TODO |
| W-06 | P0 | 确定性回放 | `platoon replay recordings\demo\run.json --task t1` | `verified: true`，`t1` 为 `succeeded` | `p70-win-w06-replay.png` | TODO |
| W-07 | P1 | 检查抓包产物 | `Get-ChildItem -Recurse recordings\demo`；`Get-Content <trace.ndjson> -TotalCount 1` | `run.json`、trace NDJSON 大小；首行含 `pipeline.stage.start` 或 `trace.start` | `p70-win-w07-artifacts.png` | TODO |
| W-08 | P2 | 诊断入口 | `platoon errors`；`platoon --help` | 命令可执行、错误码表与帮助分组正常 | `p70-win-w08-diagnostics.png` | TODO |

Windows 备注：

- 如果系统禁止执行本地脚本，用
  `powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1`，并在 W-02 截图中保留
  完整命令行。
- `install.ps1` 的 `-Report` 可生成安装 smoke 报告；如使用，额外截一张报告首屏。
- 不要把 `.venv`、`recordings` 目录整体提交到仓库。

## 3. Android / Termux（arm64）

> 当前状态：已在 `termux/termux-docker:aarch64`（QEMU）中真实执行 A-01 ～ A-08 的命令，
> 有日志但无 GUI，因此状态为 `LOG`；真机截图待补。

| ID | 优先级 | 步骤 | 命令 / 操作 | 期望可见证据 | 建议文件名 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| A-01 | P1 | 确认设备与运行时 | `uname -m`；`python --version`；`termux-info`（可选） | `aarch64`、Python >= 3.11、Termux 版本 | `p70-and-a01-runtime.png` | LOG |
| A-02 | P0 | 安装依赖 | `pkg update`；`pkg install python git bash` | 依赖安装成功，无未满足包 | `p70-and-a02-deps.png` | LOG |
| A-03 | P0 | 一键安装 | `PLATOON_PYTHON=python bash install.sh` | 创建 venv、pip 安装、入口版本校验、4 阶段 smoke 全部成功 | `p70-and-a03-install.png` | LOG |
| A-04 | P0 | 确认入口版本 | `. .venv/bin/activate`；`platoon --version` | `platoon 1.2.0` | `p70-and-a04-version.png` | LOG |
| A-05 | P0 | 首次运行 + 录制 | `PLATOON_TRACE=on platoon run examples/demo/org.yaml --script examples/demo/turns.yaml --record-dir "$TMPDIR/recordings" --submit "交付登录功能" --acceptance "可以登录" --to pm --wait 10 --wait-state succeeded --export "$TMPDIR/run.json" --json` | `recording: .../run.json`；`t1=succeeded` | `p70-and-a05-run.png` | LOG |
| A-06 | P0 | 首次抓包（trace） | `ls -l "$TMPDIR/recordings/trace"`；`wc -l "$TMPDIR"/recordings/trace/*.ndjson` | `tracekit-*.ndjson` 存在且行数 > 0（本次容器为 33 条） | `p70-and-a06-trace.png` | LOG |
| A-07 | P0 | 确定性回放 | `platoon replay "$TMPDIR/run.json" --task t1` | `verified: true`，`t1` 为 `succeeded` | `p70-and-a07-replay.png` | LOG |
| A-08 | P1 | 检查产物 | `ls -l "$TMPDIR/run.json"`；`head -1 "$TMPDIR"/recordings/trace/*.ndjson` | `run.json` 非空；NDJSON 首行可解析 | `p70-and-a08-artifacts.png` | LOG |

Android 备注：

- Termux 的临时目录是 `$TMPDIR`，不要假设 `/tmp` 存在。
- 端口使用 1024 以上；Termux 普通用户不能绑定特权端口。
- 若使用手动安装而不是 `install.sh`，把 A-03 换成
  `python -m pip install --upgrade pip && python -m pip install -e '.[dev]'`，并在截图中保留
  完整命令。
- 本次容器实测的安装 smoke 为 4/4，trace 为 33 条事件；真机若事件数不同，以事件类型齐全
  （`pipeline.stage.*`、`task.dispatch`、`task.deliver`、`acceptance.result`）为准。

## 4. 失败与异常截图

以下情况必须额外截一张失败现场，并在文件名后加 `-fail`：

| 场景 | 需要截取的内容 |
| --- | --- |
| 安装失败 | 完整错误信息、Python 版本、执行策略 / 网络状态 |
| 版本不符 | `platoon --version` 与 `pyproject.toml` / `setup` 期望版本 |
| run 超时 | 退出码 3、`--wait` 参数、已导出的 `run.json` |
| replay 分叉 | `replay_diverged` 错误码、录制路径、复现命令 |
| trace 为空 | `PLATOON_TRACE` 环境变量、`--record-dir` 路径、目录权限 |

## 5. 汇总检查

- [ ] Windows W-01 ～ W-08 全部 `DONE`（或明确记录失败原因）
- [ ] Android A-01 ～ A-08 全部 `DONE`（当前为 `LOG`）
- [ ] 每张截图都包含命令、工作目录 / 设备信息与关键输出
- [ ] 截图中的版本为 `platoon 1.2.0`
- [ ] 至少一张截图能看到 `verified: true`
- [ ] 至少一张截图能看到 `recordings/trace/*.ndjson` 且非空
- [ ] 截图已脱敏，不含 token、内网地址或个人目录
- [ ] 失败步骤有 `-fail` 截图与对应日志
