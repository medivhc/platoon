# 跨平台支持（Windows / Android / Linux / macOS）

Platoon 核心是纯 Python，跨平台差异集中在解释器位置、shell 引号规则、路径分隔符、信号与
文件权限。本页说明各平台能做什么、怎么安装、和 Linux 有什么差异，以及 CI 如何验证。

> 最近一次基于 `main@b396c6a` 的平台验收看板见
> [跨平台验收看板（2026-12）](cross-platform.md)：Linux 全量、Termux arm64 实测，
> Windows/macOS 的覆盖边界、平台 smoke 清单与复现命令。

> 相关：[安装教程](tutorial/01-install.md)、[发布工程](RELEASE.md)、[HTTP / webhook 渠道](USER-GUIDE.md)、
> [CI 工作流](../.github/workflows/ci.yml)。

## 1. 支持矩阵

| 平台 | 架构 | 定位 | 测试状态 |
| --- | --- | --- | --- |
<|message|> Linux | x86_64 / arm64 | 完整节点：组织、工作区、录制回放、HTTP、滚动升级 | 全量 CI；本地 `826 passed, 6 skipped` |
| macOS | x86_64 / arm64 | 完整节点（除滚动升级的系统级部署脚本） | 与 Linux 同一套 POSIX 路径；CI `macos-latest`；本地无 macOS runner |
| Windows 10/11 | amd64 | 完整 worker 节点；单命令脚本使用 PowerShell | CI `windows-latest`；本地仅脚本解析与分支单测 |
| Android / Termux | arm64 (aarch64) | 轻量 worker：验收、文档、回放类任务 | CI Termux aarch64 容器；本地 QEMU 复跑通过 |

“完整 worker 节点”指可以运行 `platoon run` / `serve`、读写工作区、导出与回放录制。Windows
没有 POSIX 的符号链接与 `/bin/sh`，因此 `scripts/rolling_upgrade.py` 只用于 Linux/macOS 部署；
Windows 节点升级请重新执行 `install.ps1`。Android/Termux 不承诺 systemd、服务常驻或原地升级。

## 2. 安装

### 2.1 Linux / macOS

```bash
./install.sh
source .venv/bin/activate
./scripts/demo.sh
```

也可以只安装不跑 smoke：`./install.sh --no-smoke`，或从 wheel 安装：
`./install.sh --wheel dist/platoon-1.0.0-py3-none-any.whl`。

### 2.2 Windows 10/11（PowerShell）

在仓库根目录打开 PowerShell：

```powershell
.\install.ps1
. .\.venv\Scripts\Activate.ps1
.\scripts\demo.ps1
```

如果系统禁止执行本地脚本，可只对当前进程放开：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1
```

`install.ps1` 与 `install.sh` 等价，支持 `-Venv`、`-Python`、`-Dev`、`-Wheel`、`-NoSmoke`、
`-Report` 与 `-Json`。Git Bash 下也可以继续使用 `./install.sh`；它会自动识别
`.venv/Scripts/python.exe`。

CI 的 `windows-latest` 会执行 pytest（包含 `scripts/demo.ps1` 的真实运行用例），但
`install.ps1` 在本仓库 CI 中只做语法解析；真实 Windows 安装与首次抓包请按
[P70 截图清单](acceptance/p70-docs-screenshots.md) 人工走查并回填证据。

### 2.3 Android / Termux（arm64）

Termux 里先安装 Python、git 与编译 PyYAML 需要的基础工具。若使用一键安装，再补一个 `bash`：

```bash
pkg update
pkg install python git bash
PLATOON_PYTHON=python bash install.sh
source .venv/bin/activate
platoon --version
```

`install.sh` 会自动识别 Termux 并使用 POSIX 入口；安装后 smoke 会覆盖
`init → turn → task → replay`。手动安装与从源码运行：

```bash
pkg update
pkg install python git
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

然后从源码运行：

```bash
PYTHONPATH=src python -m platoon --version
PYTHONPATH=src python -m platoon run examples/demo/org.yaml \
  --script examples/demo/turns.yaml --record-dir "$TMPDIR/recordings" \
  --submit "交付登录功能" --acceptance "可以登录" --to pm --wait 10 --export "$TMPDIR/run.json"
PYTHONPATH=src python -m platoon replay "$TMPDIR/run.json"
```

Termux 的临时目录是 `$TMPDIR`（通常是 `$PREFIX/tmp`），不要假设 `/tmp` 存在。端口请使用
1024 以上；Termux 普通用户不能绑定特权端口。

## 3. 与 Linux 的差异

| 关注点 | Linux / macOS | Windows | Android / Termux |
| --- | --- | --- | --- |
| 虚拟环境入口 | `.venv/bin/python` | `.venv\Scripts\python.exe` | `$PREFIX/bin/python` 或 venv `bin/python` |
| 单命令脚本 | `./scripts/*.sh` | `.\scripts\*.ps1` | `scripts/*.sh`（bash） |
| 默认 shell | POSIX `sh` | PowerShell / `cmd.exe`，默认不经过 shell | Termux `sh` / bash |
| 路径 | `/` 分隔 | `\` 分隔，盘符如 `C:\work` | `/` 分隔，家目录在 `/data/data/com.termux/files/home` |
| 引号与反斜杠 | `shlex` 规则，反斜杠是转义符 | 保留反斜杠；`"C:\Program Files\..."` 需整体加引号 | 同 POSIX |
| Ctrl+C / 终止 | SIGINT / SIGTERM | Ctrl+C / Ctrl+Break；`SIGTERM` 不可捕获 | SIGINT / SIGTERM |
| 文件权限 | `chmod +x` | 无执行位；按扩展名与执行策略判断 | 同 POSIX |
| 符号链接 | 普通用户可用 | 需要开发者模式或管理员权限 | 通常可用，但不用于发布部署 |
| 临时目录 | `/tmp` 或 `$TMPDIR` | `%TEMP%` | `$TMPDIR`（`$PREFIX/tmp`） |
| 换行 | LF | Git 默认可能转 CRLF；交付 diff 用 `git apply` 合并 | LF |

`platoon` 的 CLI 会根据当前平台选择命令拆词规则：Windows 上不会再把
`C:\work\recordings` 里的反斜杠当成转义符。进程内临时文件统一使用 `tempfile`，不硬编码
`/tmp`。

## 4. 工作区测试命令的平台分支

组织声明的 `workspace.test` 是一个命令字符串。默认 `workspace.shell: auto` 直接按平台拆参数，
不经过 shell；需要管道、`&&` 或 PowerShell 语法时显式声明：

```yaml
workspace:
  repo: C:\work\my-repo
  test: python -m pytest -q
  shell: auto          # Linux/macOS/Windows 通用
```

```yaml
# Windows PowerShell 7
workspace:
  repo: C:\work\my-repo
  test: python -m pytest -q
  shell: powershell    # 自动优先 pwsh，其次 Windows PowerShell
```

```yaml
# 需要 cmd 内置语法时
workspace:
  repo: C:\work\my-repo
  test: python -m pytest -q && echo ok
  shell: cmd
```

```yaml
# POSIX：需要 shell 管道时
workspace:
  repo: /srv/my-repo
  test: python -m pytest -q | tee pytest.log
  shell: bash
```

可选值：`auto`（默认）、`direct`（同 auto）、`sh`、`bash`、`powershell`、`pwsh`、`cmd`。
非法值在 `platoon validate` 阶段以 `invalid_org_spec`、`location: workspace.shell` 拒绝。
`auto` 在 Windows 上保留反斜杠并剥掉成对引号；PowerShell 分支会加
`-NoLogo -NoProfile -NonInteractive`，避免用户 profile 影响验收结果。

## 5. HTTP / webhook 与 `.internal` 服务协同

`platoon serve` 在所有平台使用同一套标准库 HTTP 服务。默认只监听 `127.0.0.1`；要让
Windows 或手机节点被 nexus 的 `.internal` 网络访问，需要显式绑定并对齐令牌：

```bash
# Linux / Termux
PLATOON_API_TOKEN=change-me platoon serve org.yaml --script turns.yaml \
  --host 0.0.0.0 --port 8080

# Windows PowerShell
$env:PLATOON_API_TOKEN = "change-me"
platoon serve org.yaml --script turns.yaml --host 0.0.0.0 --port 8080
```

- 健康检查：`GET http://<节点>.internal:8080/health`，不需要令牌；
- 提交任务：`POST /tasks` 或 `/webhook`，请求头
  `Authorization: Bearer $PLATOON_API_TOKEN`；
- 查询任务：`GET /tasks/<id>`；用量：`GET /usage`。
- Windows 首次监听非回环地址时，可能需要在管理员 PowerShell 中放行入站端口：
  `New-NetFirewallRule -DisplayName "Platoon" -Direction Inbound -LocalPort 8080 -Protocol TCP -Action Allow`。
- Android/Termux 使用 1024 以上端口（例如 8080），并通过同一 Wi-Fi / VPN 的 `.internal`
  域名访问；不要在手机上使用默认令牌或把端口暴露到公网。

## 6. 纯 Python 与“交叉编译”

Platoon 不包含 cgo、C 扩展或平台相关二进制：

```bash
python -m build
# dist/platoon-1.0.0-py3-none-any.whl   ← 一个 wheel 覆盖全部平台
```

CI 在 Linux 上验证 wheel 名称是 `py3-none-any`，检查 `src/platoon` 下没有
`.so` / `.pyd` / `.dll` / `.dylib`；Windows 与 Termux 任务直接安装/运行同一份源码。
因此 Windows/amd64 与 Android/arm64 不需要单独“编译”，只需要在目标解释器上完成字节码
编译与测试：

```bash
python -m compileall -q src
python -m pytest -q
```

## 7. CI 矩阵

[`.github/workflows/ci.yml`](../.github/workflows/ci.yml) 包含：

| 任务 | Runner | 覆盖 |
| --- | --- | --- |
| `test` | `ubuntu-latest` + `windows-latest` + `macos-latest`，Python 3.11/3.12/3.13 | 跨平台测试；Windows 跳过仅 POSIX 的发布脚本用例 |
| `android-arm64` | `ubuntu-latest` + QEMU + `termux/termux-docker:aarch64` | Android/Termux/arm64 上的核心 pytest 与回放 |
| `lint` / `release` | `ubuntu-latest` | ruff、mypy、版本、构建与干净安装 |

本地等价命令：

```bash
# Linux/macOS
./scripts/check.sh

# Windows
.\scripts\check.ps1

# 只跑跨平台兼容层与文档守护
pytest tests/platform -q

# 有 pwsh/powershell 时额外解析 6 个 Windows 入口脚本（无则跳过）
pytest tests/platform/test_powershell_syntax.py -q
```

各平台的真实执行证据、`PASS` / `PARTIAL` / `BLOCKED` / `NOT RUN` 状态与 smoke 清单
见[跨平台验收看板](cross-platform.md)。`tests/contract/test_platform_smoke_contract.py`
把清单 ID、状态词与“无 runner 不得标 PASS”的边界固定为契约。

## 8. 已知限制

- 滚动升级/回滚脚本依赖符号链接与 `/bin/sh`，只在 Linux/macOS 提供；Windows 与
  Termux 节点通过重新安装新版本升级。
- Windows 的 `SIGTERM` 不可捕获，优雅退出使用 Ctrl+C / Ctrl+Break；正在运行的任务仍会按
  `org.stop()` 的清理路径停止并导出请求的录制。
- Android/Termux 是轻量 worker 定位，不保证后台常驻、开机自启或系统级服务管理；长任务请用
  `tmux` 等用户态工具保持会话。
- Windows 文件名大小写不敏感且保留设备名（`CON`、`NUL` 等）；工作区路径约束仍会拒绝越界
  路径，但不要把角色名或文件路径设计成只靠大小写区分。
- 真实模型、Zenoh 通信与 systemd 服务管理不在跨平台 MVP 范围内。
